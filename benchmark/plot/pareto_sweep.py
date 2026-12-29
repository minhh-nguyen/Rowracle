"""Run several configurations per query and draw cost-quality Pareto plots.

Sends real requests (empty cache per run). One row per run goes to
benchmark/csv/pareto.csv; runs that are already there are skipped, so an
interrupted sweep can simply be started again.

    uv run --env-file .env python -m benchmark.plot.pareto_sweep --reps 1
    uv run python -m benchmark.plot.pareto_sweep --plot-only

A configuration changes one knob of a benchmark's plan. The knobs that the
benchmark does not expose are patched in for the duration of that run only.
"""

import argparse
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial, partialmethod
from pathlib import Path
from typing import Any, cast

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter

from aidm_semantic_query.api.sem_frame import SemFrame
from aidm_semantic_query.benchmark import RUNS_DIR, append_run, benchmark_cache
from aidm_semantic_query.config import PROJECT_ROOT, Config, load_config
from aidm_semantic_query.llm.client import LLMClient
from aidm_semantic_query.plan.operators import SemMap
from aidm_semantic_query.sem_ops.sem_join import JoinStrategy, core, image_caption
from aidm_semantic_query.types import Model
from aidm_semantic_query.utils.how_to_use_api_proxy import CHAT_COMPLETIONS_MODELS
from benchmark import ecomm_q3, mmqa_q2a, mmqa_q7, movie_q3

RESULTS_CSV: Path = RUNS_DIR / "pareto.csv"
PLOT_DIR: Path = PROJECT_ROOT / "benchmark" / "plot"
#: E-commerce Q3 sample of the sweep: 40 brands x 5 rows = 200 products.
ECOMM_BRANDS: int = 40
ECOMM_ROWS_PER_BRAND: int = 5

#: An attribute to replace during one run: (owner, name, value).
Patch = tuple[object, str, object]


@dataclass(frozen=True)
class Setup:
    """One point of a Pareto plot."""

    label: str
    model: Model = Model.LUNA
    batch_size: int = 1
    patches: tuple[Patch, ...] = field(default=())


@dataclass(frozen=True)
class Query:
    """A query of the sweep; ``run`` returns its quality for one setup."""

    quality_name: str
    setups: tuple[Setup, ...]
    run: Callable[[Setup, LLMClient], float]


@contextmanager
def patched(patches: tuple[Patch, ...]) -> Iterator[None]:
    """Replace the attributes, and put the old values back afterwards."""
    old_values: list[Any] = [getattr(owner, name) for owner, name, _ in patches]
    try:
        for owner, name, value in patches:
            setattr(owner, name, value)
        yield
    finally:
        for (owner, name, _), old_value in zip(patches, old_values, strict=True):
            setattr(owner, name, old_value)


def f1_score(precision: float, recall: float) -> float:
    total: float = precision + recall
    return 2 * precision * recall / total if total else 0.0


def run_movie_q3(setup: Setup, client: LLMClient) -> float:
    reviews: pd.DataFrame = pd.read_csv(movie_q3.REVIEWS_CSV)
    with patched(((movie_q3, "BATCH_SIZE", setup.batch_size),)):
        kept: pd.DataFrame = movie_q3.run_q3(
            reviews, client, movie_q3.INSTRUCTIONS["clearly_positive"]
        )
    metrics: movie_q3.Q3Metrics = movie_q3.evaluate(kept, reviews)
    return f1_score(metrics.precision, metrics.recall)


def run_ecomm_q3(setup: Setup, client: LLMClient) -> float:
    sample: tuple[Patch, ...] = (
        (ecomm_q3, "NUM_BRANDS", ECOMM_BRANDS),
        (ecomm_q3, "ROWS_PER_BRAND", ECOMM_ROWS_PER_BRAND),
        (ecomm_q3, "SemMap", partial(SemMap, batch_size=setup.batch_size)),
    )
    benchmark: ecomm_q3.EcommQ3Benchmark = ecomm_q3.EcommQ3Benchmark()
    with patched(sample):
        products: pd.DataFrame = benchmark.load_data()
        result: pd.DataFrame = benchmark.run_plan(products, client)
    return benchmark.evaluate(result, products)


def run_mmqa_q2a(setup: Setup, client: LLMClient) -> float:
    races: pd.DataFrame = pd.read_csv(mmqa_q2a.AP_WARRIOR)
    precision, recall = mmqa_q2a.evaluate(mmqa_q2a.run_q2a(races, client))
    return f1_score(precision, recall)


def run_mmqa_q7(setup: Setup, client: LLMClient) -> float:
    airlines: pd.DataFrame = pd.read_csv(mmqa_q7.TAMPA_AIRPORT)
    precision, recall = mmqa_q7.evaluate(mmqa_q7.run_q7(airlines, client))
    return f1_score(precision, recall)


NO_SIGLIP: Patch = (core, "_load_prefilter", lambda: None)
NO_VERIFY: Patch = (
    SemFrame,
    "sem_join",
    partialmethod(SemFrame.sem_join, verify=False),
)
NESTED: Patch = (
    SemFrame,
    "sem_join",
    partialmethod(SemFrame.sem_join, strategy=JoinStrategy.NESTED),
)


def top_k(images_per_label: int) -> Patch:
    return (image_caption, "IMAGE_CAPTION_TOP_K", images_per_label)


QUERIES: dict[str, Query] = {
    "movie_q3": Query(
        "F1",
        (
            Setup("luna b1"),
            Setup("luna b5", batch_size=5),
            Setup("luna b10", batch_size=10),
            Setup("luna b20", batch_size=20),
            Setup("terra b1", Model.TERRA),
            Setup("terra b10", Model.TERRA, batch_size=10),
            Setup("sol b1", Model.SOL),
            Setup("sol b10", Model.SOL, batch_size=10),
        ),
        run_movie_q3,
    ),
    "ecomm_q3": Query(
        "ARI",
        (
            Setup("luna b1"),
            Setup("luna b10", batch_size=10),
            Setup("terra b10", Model.TERRA, batch_size=10),
            Setup("sol b10", Model.SOL, batch_size=10),
        ),
        run_ecomm_q3,
    ),
    "mmqa_q2a": Query(
        "F1",
        (
            Setup("default"),
            Setup("no SigLIP", patches=(NO_SIGLIP,)),
            Setup("top_k 5", patches=(top_k(5),)),
            Setup("top_k 20", patches=(top_k(20),)),
            Setup("no verify", patches=(NO_VERIFY,)),
            Setup("nested, no SigLIP", patches=(NESTED, NO_SIGLIP)),
            Setup("terra", Model.TERRA),
        ),
        run_mmqa_q2a,
    ),
    # No nested setup: 82 airlines x 100 images would be 8,200 requests per run.
    "mmqa_q7": Query(
        "F1",
        (
            Setup("default"),
            Setup("no SigLIP", patches=(NO_SIGLIP,)),
            Setup("top_k 5", patches=(top_k(5),)),
            Setup("top_k 20", patches=(top_k(20),)),
            Setup("no verify", patches=(NO_VERIFY,)),
            Setup("terra", Model.TERRA),
        ),
        run_mmqa_q7,
    ),
}


def done_runs() -> set[tuple[str, str, int]]:
    if not RESULTS_CSV.exists():
        return set()
    runs: pd.DataFrame = pd.read_csv(RESULTS_CSV)
    return set(zip(runs["query"], runs["setup"], runs["rep"], strict=True))


def run_once(query_name: str, setup: Setup, rep: int, config: Config) -> float:
    """Run one setup with an empty cache, record it and return its cost."""
    query: Query = QUERIES[query_name]
    client: LLMClient = LLMClient(replace(config, model=setup.model))
    with benchmark_cache(), patched(setup.patches):
        start: float = time.perf_counter()
        quality: float = query.run(setup, client)
        seconds: float = time.perf_counter() - start
    append_run(
        {
            "time": datetime.now().isoformat(timespec="seconds"),
            "query": query_name,
            "setup": setup.label,
            "rep": rep,
            "model": setup.model.value,
            "batch_size": setup.batch_size,
            "quality": round(quality, 4),
            "cost_usd": round(client.stats.cost_usd, 6),
            "calls": client.stats.calls,
            "prompt_tokens": client.stats.prompt_tokens,
            "completion_tokens": client.stats.completion_tokens,
            "seconds": round(seconds, 2),
        },
        RESULTS_CSV,
    )
    print(
        f"rep {rep} {query_name:9} {setup.label:18} quality={quality:.3f} "
        f"cost=${client.stats.cost_usd:.4f} calls={client.stats.calls} "
        f"time={seconds:.0f}s",
        flush=True,
    )
    return client.stats.cost_usd


def sweep(query_names: list[str], reps: int, max_usd: float) -> None:
    """Run every missing (query, setup, rep); repetitions are interleaved."""
    config: Config = load_config()
    finished: set[tuple[str, str, int]] = done_runs()
    spent_usd: float = 0.0
    for rep in range(1, reps + 1):
        for query_name in query_names:
            for setup in QUERIES[query_name].setups:
                if (query_name, setup.label, rep) in finished:
                    continue
                if spent_usd >= max_usd:
                    print(f"stopped: ${spent_usd:.2f} reached --max-usd {max_usd}")
                    return
                try:
                    spent_usd += run_once(query_name, setup, rep, config)
                except Exception as error:  # one broken setup must not end the sweep
                    print(f"FAILED {query_name} {setup.label}: {error}", flush=True)
    print(f"done, spent ${spent_usd:.4f} in this session")


def pareto_front(points: pd.DataFrame) -> pd.DataFrame:
    """Points that no other point beats on both cost and quality, cheapest first."""
    ordered: pd.DataFrame = points.sort_values(
        ["cost_usd", "quality"], ascending=[True, False]
    )
    # On the front: better than every point that costs no more.
    qualities: pd.Series = cast(pd.Series, ordered["quality"])
    is_front: pd.Series = qualities > qualities.cummax().shift(fill_value=float("-inf"))
    return cast(pd.DataFrame, ordered.loc[is_front])


def uncached_cost(runs: pd.DataFrame) -> pd.Series:
    """Cost of each run at list price, as if the provider cached no prompt.

    A later repetition reuses the provider's prompt cache and is billed less, so
    the recorded cost depends on what ran before. Tokens do not.
    """
    costs: list[float] = []
    for model, prompt_tokens, completion_tokens in zip(
        runs["model"], runs["prompt_tokens"], runs["completion_tokens"], strict=True
    ):
        price: dict[str, float] = CHAT_COMPLETIONS_MODELS[model]
        costs.append(
            (
                prompt_tokens * price["usd_per_1m_input_tokens"]
                + completion_tokens * price["usd_per_1m_output_tokens"]
            )
            / 1_000_000
        )
    return pd.Series(costs, index=runs.index)


def plot(query_name: str, runs: pd.DataFrame) -> Path:
    """One plot: mean per setup, min-max quality bars and the Pareto front."""
    grouped = runs.assign(cost_usd=uncached_cost(runs)).groupby("setup", sort=False)
    # cast: pandas' own annotations cannot tell a Series from a DataFrame here.
    points: pd.DataFrame = cast(pd.DataFrame, grouped[["cost_usd", "quality"]].mean())
    lowest: pd.Series = cast(pd.Series, grouped["quality"].min())
    highest: pd.Series = cast(pd.Series, grouped["quality"].max())
    front: pd.DataFrame = pareto_front(points)

    figure, axes = plt.subplots(figsize=(8, 5))
    axes.errorbar(
        points["cost_usd"],
        points["quality"],
        yerr=[points["quality"] - lowest, highest - points["quality"]],
        fmt="o",
        color="gray",
        capsize=3,
        label="dominated",
    )
    # Above the gray markers, so a front of a single point stays visible.
    axes.step(
        front["cost_usd"],
        front["quality"],
        where="post",
        color="tab:blue",
        marker="o",
        markersize=9,
        zorder=3,
        label="Pareto front",
    )
    costs: list[float] = points["cost_usd"].tolist()
    leftmost: float = min(costs)
    # Setups that landed on (almost) the same point share one label.
    labels: dict[tuple[float, float], list[str]] = {}
    for label, cost, quality in zip(
        points.index, points["cost_usd"], points["quality"], strict=True
    ):
        spot: tuple[float, float] = (float(f"{cost:.2g}"), round(float(quality), 3))
        labels.setdefault(spot, []).append(str(label))
    for spot, names in labels.items():
        # Left of the cheapest point: on its right the front line would cross it.
        is_leftmost: bool = spot[0] <= float(f"{leftmost:.2g}")
        axes.annotate(
            ", ".join(names),
            spot,
            textcoords="offset points",
            xytext=(-6, 5) if is_leftmost else (6, 5),
            ha="right" if is_leftmost else "left",
            fontsize=8,
        )
    axes.set_xscale("log")
    # Ticks at 1, 2 and 5 only: the default log labels run into each other.
    axes.xaxis.set_major_locator(LogLocator(subs=(1.0, 2.0, 5.0)))
    axes.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}"))
    axes.xaxis.set_minor_formatter(NullFormatter())
    axes.margins(x=0.22, y=0.08)
    # Paying more than the last front point buys no quality: extend it, dashed.
    right_edge: float = axes.get_xlim()[1]
    front_costs: list[float] = front["cost_usd"].tolist()
    front_qualities: list[float] = front["quality"].tolist()
    axes.hlines(
        front_qualities[-1],
        front_costs[-1],
        right_edge,
        colors="tab:blue",
        linestyles="dashed",
    )
    axes.set_xlim(right=right_edge)
    # Below the axes, where it can hide no point or error bar.
    axes.legend(loc="upper center", bbox_to_anchor=(0.5, -0.11), ncols=2, fontsize=8)
    axes.set_xlabel("cost per run at uncached list price (USD, log scale)")
    axes.set_ylabel(QUERIES[query_name].quality_name)
    runs_per_setup: list[int] = grouped.size().tolist()
    fewest, most = min(runs_per_setup), max(runs_per_setup)
    repeats: str = str(fewest) if fewest == most else f"{fewest}-{most}"
    axes.set_title(f"{query_name}: mean of {repeats} runs, bars = min-max")
    axes.grid(alpha=0.3)
    path: Path = PLOT_DIR / f"pareto_{query_name}.png"
    figure.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(figure)
    return path


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--queries", nargs="+", default=list(QUERIES), choices=list(QUERIES)
    )
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--max-usd", type=float, default=2.0)
    parser.add_argument("--plot-only", action="store_true")
    arguments: argparse.Namespace = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    if not arguments.plot_only:
        sweep(arguments.queries, arguments.reps, arguments.max_usd)
    if not RESULTS_CSV.exists():
        return
    runs: pd.DataFrame = pd.read_csv(RESULTS_CSV)
    for query_name in arguments.queries:
        of_query: pd.DataFrame = runs.loc[runs["query"] == query_name]
        if not of_query.empty:
            print(f"plot: {plot(query_name, of_query)}")


if __name__ == "__main__":
    main()
