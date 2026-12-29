"""Grid of join settings on text x image joins, to see where AUTO is not the best.

Three joins are built from E-commerce products (color, product_type, not_color); two are
the handout queries mmqa_q2a and mmqa_q7. Each join runs image_caption and classify with
4 SigLIP settings each, and nested with top_k 10 (not on q7, where it costs too much). A
run with verify also gives the result without it (the pairs before the extra check).

The runs share the project's API cache: settings of one join repeat many requests, and
only the first one is paid. The reported cost is that of the setting run alone, from its
tokens at uncached list price. Times are not recorded, because cached answers are instant.

Run (needs VPN, spends budget), naming the joins:
    uv run --env-file .env python -m benchmark.join_grid mmqa_q2a mmqa_q7
"""

import argparse
import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from benchmark import mmqa_q2a, mmqa_q7
from rowracle.benchmark import RUNS_DIR, append_run, count_cached_responses
from rowracle.config import PROJECT_ROOT, Config, load_config, setup_logging
from rowracle.llm.client import LLMClient, LLMStats
from rowracle.sem_ops.common import (
    COLUMN_PATTERN,
    IMAGE_COLUMN_PATTERN,
    IMAGE_SUFFIXES,
)
from rowracle.sem_ops.sem_join import JoinStrategy, core, sem_join
from rowracle.sem_ops.siglip_prefilter import SiglipPrefilter
from rowracle.utils.how_to_use_api_proxy import CHAT_COMPLETIONS_MODELS

PRODUCTS: Path = PROJECT_ROOT / "SemBench/files/ecomm/data/fashion_product_images"
RESULTS_CSV: Path = RUNS_DIR / "join_grid.csv"
SEED: int = 0

# fmt: off
COLORS: tuple[str, ...] = (
    "Black", "Blue", "Brown", "White", "Grey", "Red", "Green", "Pink",
)
# fmt: on
NEGATED_COLORS: tuple[str, ...] = ("White", "Red", "Green", "Pink")
TYPE_COUNT: int = 20

#: SigLIP images kept per label; None joins without SigLIP.
TOP_KS: tuple[int | None, ...] = (5, 10, 20, None)


@dataclass(frozen=True)
class JoinCase:
    """One join of a text table with an image table, and its true pairs."""

    name: str
    left: pd.DataFrame
    images: pd.DataFrame  # one column: the image path
    condition: str
    key_column: str  # the column of ``left`` that the gold pairs use
    gold: frozenset[tuple[Any, str]]  # (key, image file name)
    run_nested: bool = True

    def keys_and_names(self, pairs: pd.DataFrame) -> set[tuple[Any, str]]:
        """Return joined (label, image) pairs in the form of ``gold``."""
        label_column: str = COLUMN_PATTERN.findall(self.condition)[0]
        image_column: str = IMAGE_COLUMN_PATTERN.findall(self.condition)[0]
        keys: pd.DataFrame = self.left.loc[
            :, list(dict.fromkeys([label_column, self.key_column]))
        ].drop_duplicates()
        rows: pd.DataFrame = pairs[[label_column, image_column]].merge(
            keys, on=label_column
        )
        return {
            (key, Path(path).name)
            for key, path in zip(rows[self.key_column], rows[image_column], strict=True)
        }


class FixedTopK:
    """SigLIP with one ``top_k`` for every strategy.

    Two strategies ask for the same images, so ``kept`` remembers earlier answers.
    """

    def __init__(
        self,
        prefilter: SiglipPrefilter,
        top_k: int,
        kept: dict[tuple[Any, ...], set[str]],
    ) -> None:
        self.prefilter: SiglipPrefilter = prefilter
        self.top_k: int = top_k
        self.kept: dict[tuple[Any, ...], set[str]] = kept

    def keep(
        self, labels: list[str], paths: list[str], top_k: int | None = None
    ) -> set[str]:
        key: tuple[Any, ...] = (tuple(labels), tuple(paths), self.top_k)
        if key not in self.kept:
            self.kept[key] = self.prefilter.keep(labels, paths, top_k=self.top_k)
        return self.kept[key]


def load_products() -> pd.DataFrame:
    """Return the single-colored products: image path, color and product type."""
    products: pd.DataFrame = (
        duckdb.connect()
        .execute(
            f"""
        SELECT id, baseColour AS color, articleType.typeName AS product_type
        FROM read_parquet('{PRODUCTS / "styles_details.parquet"}')
        WHERE colour1 = '' AND colour2 = ''
        ORDER BY id
        """
        )
        .df()
    )
    products["image"] = [
        str(PRODUCTS / "images" / f"{product_id}.jpg") for product_id in products["id"]
    ]
    return products.loc[[Path(path).is_file() for path in products["image"]]]


def make_case(
    products: pd.DataFrame,
    name: str,
    label_column: str,
    labels: tuple[str, ...],
    image_labels: tuple[str, ...],
    image_count: int,
    condition: str,
    is_match: Callable[[str, str], bool],
) -> JoinCase:
    """Draw the images at random; the draw never looks at which pairs match."""
    candidates: pd.DataFrame = products.loc[products[label_column].isin(image_labels)]
    sample: pd.DataFrame = candidates.sample(n=image_count, random_state=SEED)
    return JoinCase(
        name=name,
        left=pd.DataFrame({label_column: list(labels)}),
        # Only the image path: the true label must never reach the engine.
        images=pd.DataFrame({"image": sample["image"].tolist()}),
        condition=condition,
        key_column=label_column,
        gold=frozenset(
            (label, Path(path).name)
            for label in labels
            for path, true_label in zip(
                sample["image"], sample[label_column], strict=True
            )
            if is_match(label, true_label)
        ),
    )


def make_mmqa_case(
    name: str,
    table: Path,
    ground_truth: Path,
    condition: str,
    key_column: str,
    run_nested: bool,
) -> JoinCase:
    """Return a handout query with its full tables and the images of its scale factor."""
    gold_rows: list[list[Any]] = json.loads(ground_truth.read_text())["ground_truth"]
    paths: list[str] = [
        str(path)
        for path in sorted((table.parent / "images").iterdir())
        if path.suffix.lower() in IMAGE_SUFFIXES
    ]
    return JoinCase(
        name=name,
        left=pd.read_csv(table),
        images=pd.DataFrame({"uri": paths}),
        condition=condition,
        key_column=key_column,
        gold=frozenset((key, str(file_name)) for key, file_name in gold_rows),
        run_nested=run_nested,
    )


def load_cases() -> list[JoinCase]:
    products: pd.DataFrame = load_products()
    product_types: tuple[str, ...] = tuple(
        products["product_type"].value_counts().head(TYPE_COUNT).index
    )
    return [
        make_case(
            products,
            name="color",
            label_column="color",
            labels=COLORS,
            image_labels=COLORS,
            image_count=100,
            condition="Does the image show a product whose main color is {color}? {image:image}",
            is_match=lambda label, true_label: label == true_label,
        ),
        make_case(
            products,
            name="product_type",
            label_column="product_type",
            labels=product_types,
            image_labels=product_types,
            image_count=40,
            condition="Does the image show a product of the type {product_type}? {image:image}",
            is_match=lambda label, true_label: label == true_label,
        ),
        make_case(
            products,
            name="not_color",
            label_column="color",
            labels=NEGATED_COLORS,
            image_labels=COLORS,
            image_count=100,
            condition="Does the image show a product whose main color is not {color}? {image:image}",
            is_match=lambda label, true_label: label != true_label,
        ),
        # The same conditions as in benchmark/mmqa_q2a.py and benchmark/mmqa_q7.py.
        make_mmqa_case(
            name="mmqa_q2a",
            table=mmqa_q2a.AP_WARRIOR,
            ground_truth=mmqa_q2a.GROUND_TRUTH,
            condition="You will be provided with a horse racetrack name and an image. "
            "Determine if the image shows the logo of the racetrack. "
            "Racetrack: {Track}, Image: {uri:image}",
            key_column="ID",
            run_nested=True,
        ),
        make_mmqa_case(
            name="mmqa_q7",
            table=mmqa_q7.TAMPA_AIRPORT,
            ground_truth=mmqa_q7.GROUND_TRUTH,
            condition="Determine if the image shows the logo of the airline. "
            "Airline: {Airlines}, Image: {uri:image}",
            key_column="Airlines",
            run_nested=False,
        ),
    ]


@contextmanager
def join_hooks(
    prefilter: FixedTopK | None, before_verify: Callable[[pd.DataFrame], None]
) -> Iterator[None]:
    """Set the prefilter, and report the pairs that the verify step receives."""
    old_load_prefilter: Any = core._load_prefilter
    old_sem_filter: Any = core.sem_filter

    def recorded_filter(
        candidate_pairs: pd.DataFrame, condition: str, client: LLMClient
    ) -> pd.DataFrame:
        before_verify(candidate_pairs)
        return old_sem_filter(candidate_pairs, condition, client)

    core._load_prefilter = lambda: prefilter
    core.sem_filter = recorded_filter
    try:
        yield
    finally:
        core._load_prefilter = old_load_prefilter
        core.sem_filter = old_sem_filter


def list_price(stats: LLMStats, model: str) -> float:
    """Return the cost in USD of all tokens, as if the provider cached no prompt."""
    price: dict[str, float] = CHAT_COMPLETIONS_MODELS[model]
    return (
        stats.prompt_tokens * price["usd_per_1m_input_tokens"]
        + stats.completion_tokens * price["usd_per_1m_output_tokens"]
    ) / 1_000_000


def score_row(
    case: JoinCase,
    strategy: JoinStrategy,
    top_k: int | None,
    verify: bool | None,
    returned: set[tuple[Any, str]],
    stats: LLMStats,
    model: str,
) -> dict[str, object]:
    """Return one CSV row; a precision without returned pairs counts as 0."""
    correct: int = len(returned & case.gold)
    precision: float = correct / len(returned) if returned else 0.0
    recall: float = correct / len(case.gold)
    total: float = precision + recall
    return {
        "join": case.name,
        "strategy": strategy.value,
        "top_k": "off" if top_k is None else top_k,
        "verify": "" if verify is None else verify,
        "model": model,
        "gold_pairs": len(case.gold),
        "returned_pairs": len(returned),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(2 * precision * recall / total if total else 0.0, 4),
        "cost_usd": round(list_price(stats, model), 6),
        "calls": stats.calls,
        "prompt_tokens": stats.prompt_tokens,
        "completion_tokens": stats.completion_tokens,
    }


def run_setting(
    case: JoinCase,
    strategy: JoinStrategy,
    top_k: int | None,
    prefilter: SiglipPrefilter,
    kept: dict[tuple[Any, ...], set[str]],
    client: LLMClient,
) -> list[dict[str, object]]:
    """Run one join and return its rows: without and with verify, or one for nested."""
    before_verify: list[tuple[set[tuple[Any, str]], LLMStats]] = []

    client.reset_stats()
    with join_hooks(
        None if top_k is None else FixedTopK(prefilter, top_k, kept),
        lambda pairs: before_verify.append(
            (case.keys_and_names(pairs), replace(client.stats))
        ),
    ):
        joined: pd.DataFrame = sem_join(
            case.left, case.images, case.condition, client, strategy=strategy
        )
    results: list[tuple[bool | None, set[tuple[Any, str]], LLMStats]] = [
        (False, pairs, stats) for pairs, stats in before_verify
    ]
    results.append(
        (True if before_verify else None, case.keys_and_names(joined), client.stats)
    )
    return [
        score_row(case, strategy, top_k, verify, pairs, stats, client.model)
        for verify, pairs, stats in results
    ]


def settings(run_nested: bool) -> list[tuple[JoinStrategy, int | None]]:
    # Nested first: it already asks most of the questions that verify repeats.
    return [
        *([(JoinStrategy.NESTED, 10)] if run_nested else []),
        *((JoinStrategy.IMAGE_CAPTION, top_k) for top_k in TOP_KS),
        *((JoinStrategy.CLASSIFY, top_k) for top_k in TOP_KS),
    ]


def run_grid(
    cases: list[JoinCase], client: LLMClient, path: Path, run: int | None = None
) -> None:
    """Run every setting on every join and append the rows to ``path``."""
    prefilter: SiglipPrefilter = SiglipPrefilter()
    kept: dict[tuple[Any, ...], set[str]] = {}
    for case in cases:
        for strategy, top_k in settings(case.run_nested):
            cached_before: int = count_cached_responses()
            for row in run_setting(case, strategy, top_k, prefilter, kept, client):
                append_run(row if run is None else {"run": run, **row}, path)
                print(row, flush=True)
            sent: int = count_cached_responses() - cached_before
            print(f"  requests really sent: {sent}", flush=True)


def main() -> None:
    cases: dict[str, JoinCase] = {case.name: case for case in load_cases()}
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("joins", nargs="+", choices=list(cases))
    names: list[str] = parser.parse_args().joins
    config: Config = load_config()
    setup_logging(config)
    run_grid([cases[name] for name in names], LLMClient(config), RESULTS_CSV)


if __name__ == "__main__":
    main()
