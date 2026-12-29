"""Let an LLM choose the join settings, and score its choice by lookup.

For each join of ``join_grid.py`` or ``join_unseen.py`` one request shows the model the
condition, the table sizes and a small random sample of labels and images, never the true
pairs. The answer is a strategy, a SigLIP ``top_k`` and whether to verify. The quality and
cost of that setting are read from the measured CSV of these joins, so no join runs again.
Every repeat draws another sample. ``--prompt`` picks the prompt version; old versions stay
so that their results can be reproduced from the API cache.

Run (needs VPN, spends budget):
    uv run --env-file .env python -m benchmark.join_selector --prompt v2 --joins unseen
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pandas as pd

from benchmark import join_grid, join_unseen
from benchmark.join_grid import JoinCase, list_price
from rowracle.benchmark import RUNS_DIR, append_run
from rowracle.config import Config, load_config, setup_logging
from rowracle.llm.client import LLMClient, Message
from rowracle.llm.type import ReasoningEffort
from rowracle.sem_ops.common import (
    COLUMN_PATTERN,
    chat_messages,
    complete_with_retry,
    encode_image,
    strip_code_fence,
    text_part,
)
from rowracle.types import Model

SELECTOR_CSV: Path = RUNS_DIR / "join_selector.csv"
MODEL: Model = Model.LUNA
EFFORT: ReasoningEffort = ReasoningEffort.HIGH
REPEATS: int = 5
SAMPLE_SIZE: int = 5

STRATEGIES: tuple[str, ...] = ("image_caption", "classify")
TOP_KS: tuple[int | None, ...] = (5, 10, 20, None)

#: First trial. It describes how each setting works, without examples.
PROMPT_V1: str = """\
You are the optimizer of a semantic join between a table of text labels and a table of \
images. A pair (label, image) belongs to the result if the condition is true for it. \
Choose the settings with precision and recall of at least 0.9 at the lowest cost. If you \
doubt that this is possible, prefer quality over cost.

strategy:
- "image_caption": one request per image asks for the name of the entity shown, without \
showing the labels. Then the names are compared with the labels as text. Everything that \
the name does not say is lost, and an image without a recognisable entity matches nothing.
- "classify": one request per image shows the image and all labels, and the model marks \
every label as true or false. It can judge anything visible in the image, but it may \
accept a wrong label when an image fits none of them.

top_k: before any request, a small local model ranks the images by their similarity to \
the text of each label. An image that is not among the top_k of at least one label is \
dropped, and its matches are lost. A small top_k saves requests. It is only safe if every \
label has clearly fewer matching images than top_k and if matching images look like the \
label text. null switches this step off and keeps every image. Allowed: 5, 10, 20, null.

verify: true asks one more request for every pair found, and removes the pairs that fail. \
It can only remove pairs, so it raises precision, not recall. Its cost grows with the \
number of pairs found.

Return only a JSON object with these keys, in this order:
{"matches_per_label": <estimated number of matching images per label>, \
"reason": "<one or two sentences>", "strategy": "...", "top_k": ..., "verify": ...}"""

#: Written after v1 failed on logos, so its score on the grid joins is not independent
#: evidence. It asks for the kind of label first and names the strengths of both strategies.
PROMPT_V2: str = """\
You are the optimizer of a semantic join between a table of text labels and a table of \
images. A pair (label, image) belongs to the result if the condition is true for it. \
Choose the settings with precision and recall of at least 0.9 at the lowest cost.

Answer these questions in order.

1. label_kind: what does a label say about an image?
- "name": it identifies one specific entity, such as a person, place, organisation or work.
- "attribute": it describes a property or category that many different entities share.

2. matches_per_label: how many of the images match one label, on average? Many images may \
match no label at all. A negated condition usually matches most images.

3. strategy:
- "image_caption": one request per image asks for the name of the entity shown, without \
showing the labels. Then the names are compared with the labels as text. Strong for \
names: the model recognises an entity or reads its name in the image, and an image of \
another entity gets another name and matches nothing. Weak for attributes: the name of an \
entity does not state its properties.
- "classify": one request per image shows the image and all labels, and the model marks \
every label as true or false. Strong for attributes, which can be compared side by side. \
Weak for names when many images match no label: the model tends to pick a label anyway.

4. top_k: before any request, a small local model ranks the images by their similarity to \
the text of each label. An image that is not among the top_k of at least one label is \
dropped, and its matches are lost. null keeps every image. Allowed: 5, 10, 20, null.
- Names with few matches per label: use the smallest top_k that is at least twice \
matches_per_label. This saves most requests.
- Attributes with many matches per label, and every negated condition: use null.

5. verify: true asks one more request for every pair found, and removes the pairs that \
fail. It raises precision, never recall. Pairs found are about labels times \
matches_per_label. Use true if the strategy may accept wrong pairs. Use false if most \
pairs are true anyway, because then it only adds cost.

Return only a JSON object with these keys, in this order:
{"label_kind": "...", "matches_per_label": <number>, \
"reason": "<one or two sentences>", "strategy": "...", "top_k": ..., "verify": ...}"""

PROMPTS: dict[str, str] = {"v1": PROMPT_V1, "v2": PROMPT_V2}

FORMAT_REMINDER: str = (
    "Return only the JSON object with exactly the requested keys, using only the "
    "allowed values."
)


@dataclass(frozen=True)
class Choice:
    """The settings that the model chose for one join."""

    strategy: str
    top_k: int | None
    verify: bool
    label_kind: str = ""
    matches_per_label: str = ""
    reason: str = ""


#: Used when no answer is usable: the best single setting of the grid.
FALLBACK: Choice = Choice("classify", None, True, reason="fallback")


def parse_choice(answer: str) -> Choice | None:
    """Return the settings in a JSON answer, or None if one is missing or not allowed."""
    try:
        parsed: Any = json.loads(strip_code_fence(answer))
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict) or "top_k" not in parsed:
        return None
    strategy: Any = parsed.get("strategy")
    top_k: Any = parsed["top_k"]
    verify: Any = parsed.get("verify")
    if (
        strategy not in STRATEGIES
        or isinstance(top_k, bool)
        or top_k not in TOP_KS
        or not isinstance(verify, bool)
    ):
        return None
    return Choice(
        strategy=strategy,
        top_k=top_k,
        verify=verify,
        label_kind=str(parsed.get("label_kind", "")),
        matches_per_label=str(parsed.get("matches_per_label", "")),
        reason=str(parsed.get("reason", "")),
    )


def selector_messages(case: JoinCase, seed: int, prompt: str) -> list[Message]:
    """Describe one join to the model: condition, sizes and a random sample."""
    label_column: str = COLUMN_PATTERN.findall(case.condition)[0]
    image_column: str = case.images.columns[0]
    labels: pd.Series = pd.Series(case.left[label_column].dropna().unique())
    images: pd.Series = pd.Series(case.images[image_column].unique())
    sampled_labels: list[str] = [
        str(label)
        for label in labels.sample(min(SAMPLE_SIZE, len(labels)), random_state=seed)
    ]
    sampled_images: list[str] = images.sample(
        min(SAMPLE_SIZE, len(images)), random_state=seed
    ).tolist()
    description: str = (
        f"Condition: {case.condition}\n"
        f"Distinct labels: {len(labels)}\n"
        f"Distinct images: {len(images)}\n"
        f"Random labels: {json.dumps(sampled_labels, ensure_ascii=False)}\n"
        f"{len(sampled_images)} random images are attached."
    )
    return chat_messages(
        prompt,
        [
            text_part(description),
            *(encode_image(Path(path)) for path in sampled_images),
        ],
    )


def choose(case: JoinCase, seed: int, prompt: str, client: LLMClient) -> Choice:
    """Ask the model for the settings of one join."""
    choice: Choice | None = complete_with_retry(
        client,
        selector_messages(case, seed, prompt),
        parse_choice,
        FORMAT_REMINDER,
        "selector",
        reasoning_effort=EFFORT,
    )
    return FALLBACK if choice is None else choice


def look_up(grid: pd.DataFrame, join: str, choice: Choice) -> pd.Series:
    """Return the measured scores of a setting, as the mean of its runs."""
    rows: pd.DataFrame = grid.loc[
        (grid["join"] == join)
        & (grid["strategy"] == choice.strategy)
        & (grid["top_k"] == ("off" if choice.top_k is None else str(choice.top_k)))
        & (grid["verify"] == float(choice.verify))
    ]
    if rows.empty:
        raise LookupError(f"no grid row for {join} and {choice}")
    return rows[["precision", "recall", "f1", "cost_usd"]].mean()


def run_choice(
    case: JoinCase, seed: int, version: str, grid: pd.DataFrame, client: LLMClient
) -> dict[str, object]:
    """Ask once and return the CSV row; ``client`` must be new, its cost is recorded."""
    choice: Choice = choose(case, seed, PROMPTS[version], client)
    measured: pd.Series = look_up(grid, case.name, choice)
    return {
        "prompt": version,
        "join": case.name,
        "sample_seed": seed,
        "model": client.model,
        "effort": EFFORT.value,
        "strategy": choice.strategy,
        "top_k": "off" if choice.top_k is None else choice.top_k,
        "verify": choice.verify,
        "fallback": choice is FALLBACK,
        "label_kind": choice.label_kind,
        "matches_per_label": choice.matches_per_label,
        "precision": measured["precision"],
        "recall": measured["recall"],
        "f1": measured["f1"],
        "join_cost_usd": measured["cost_usd"],
        "selector_cost_usd": round(list_price(client.stats, client.model), 6),
        "selector_calls": client.stats.calls,
        "reason": choice.reason,
    }


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", choices=PROMPTS, required=True)
    parser.add_argument("--joins", choices=("grid", "unseen"), required=True)
    arguments: argparse.Namespace = parser.parse_args()
    version: str = arguments.prompt
    is_unseen: bool = arguments.joins == "unseen"
    cases: list[JoinCase] = (
        join_unseen.load_unseen_cases() if is_unseen else join_grid.load_cases()
    )
    grid_csv: Path = join_unseen.RESULTS_CSV if is_unseen else join_grid.RESULTS_CSV
    config: Config = replace(load_config(), model=MODEL)
    setup_logging(config)
    grid: pd.DataFrame = pd.read_csv(grid_csv, dtype={"top_k": str})
    tasks: list[tuple[JoinCase, int]] = [
        (case, seed) for case in cases for seed in range(REPEATS)
    ]
    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        rows: list[dict[str, object]] = list(
            pool.map(
                lambda task: run_choice(
                    task[0], task[1], version, grid, LLMClient(config)
                ),
                tasks,
            )
        )
    for row in rows:
        append_run(row, SELECTOR_CSV)
        print(row, flush=True)


if __name__ == "__main__":
    main()
