"""The current engine next to the systems SemBench published results for.

    uv run python -m benchmark.plot.compare_prior

Reads benchmark/csv/ (our runs, see plot_runs.CURRENT_SINCE) and
SemBench/files/<scenario>/metrics/ (LOTUS, Palimpzest, ThalamusDB and BigQuery with
gemini-2.5-flash). Writes benchmark/plot/prior_work.png, prints the same numbers and
sends no API request. Models and prices differ, so read cost and time as orders of
magnitude, not as a ranking.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any

import matplotlib

matplotlib.use("Agg")  # write files; open no window

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes

from aidm_semantic_query.benchmark import RUNS_DIR
from benchmark.plot.plot_runs import (
    BASELINE_COLOUR,
    MUTED,
    PLAN_COLOUR,
    TEXT,
    column,
    current_runs,
    f1_per_run,
    rows_where,
)

PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]
TARGET: Path = Path(__file__).parent / "prior_work.png"
OURS: str = "this engine"
#: SemBench file name -> name in the chart, top to bottom.
SYSTEMS: dict[str, str] = {
    "lotus": "LOTUS",
    "palimpzest": "Palimpzest",
    "thalamusdb": "ThalamusDB",
    "bigquery": "BigQuery",
}


@dataclass(frozen=True)
class Query:
    title: str
    scenario: str
    key: str
    csv_name: str
    #: "f1", "relative_error" or None when the two sides use different metrics.
    metric: str | None
    #: The published repeats at the scale factor used here.
    folders: str
    #: Which of our plans to take, when the CSV holds several.
    variant: str | None = None
    #: What makes our run differ from the published one.
    note: str = ""


FIVE: str = r"across_system_2\.5flash_[1-5]"
MMQA: str = r"across_system_2\.5flash_sf100(_repeat\d)?"
ANIMALS: str = r"across_system_2\.5flash_sf200(_repeat\d)?"

QUERIES: list[Query] = [
    Query("Movie Q1", "movie", "Q1", "movie_q1", "f1", FIVE, note="ours: first 20 reviews"),
    Query(
        "Movie Q3",
        "movie",
        "Q3",
        "movie_q3",
        "relative_error",
        FIVE,
        "clearly_positive+batch10",
        note="ours: literal wording, batch 10",
    ),
    Query("E-Commerce Q1", "ecomm", "Q1", "ecomm_q1", "f1", FIVE, note="ours: 20-row sample"),
    Query("E-Commerce Q3", "ecomm", "Q3", "ecomm_q3", None, FIVE, note="ours: 20-row sample"),
    Query("MMQA Q1", "mmqa", "Q1", "mmqa_q1", "f1", MMQA, "default"),
    Query("MMQA Q2a", "mmqa", "Q2a", "mmqa_q2a", "f1", MMQA),
    Query("MMQA Q7", "mmqa", "Q7", "mmqa_q7", "f1", MMQA, note="ours: no Europe filter"),
    Query("Animals Q1", "animals", "Q1", "animals_q1", "relative_error", ANIMALS),
    Query("Animals Q10", "animals", "Q10", "animals_q10", "f1", ANIMALS),
]


@dataclass(frozen=True)
class Score:
    #: None when the system has no comparable or no successful run.
    quality: float | None
    cost: float | None
    seconds: float | None


def our_score(query: Query) -> Score:
    runs: pd.DataFrame = current_runs(RUNS_DIR / f"{query.csv_name}.csv")
    if query.variant is not None:
        runs = rows_where(runs, column(runs, "variant") == query.variant)
    quality: float | None = None
    if query.metric == "relative_error":
        quality = float(column(runs, "relative_error").mean())
    elif query.metric == "f1":
        # A one-row answer (Animals Q10) is right or wrong, which equals its F1.
        values: pd.Series = (
            column(runs, "correct") if "correct" in runs else f1_per_run(runs)
        )
        quality = float(values.mean())
    return Score(
        quality,
        float(column(runs, "cost_usd").mean()),
        float(column(runs, "seconds").mean()),
    )


def published_score(query: Query, system: str) -> Score:
    """Mean over the published repeats that succeeded."""
    root: Path = PROJECT_ROOT / "SemBench/files" / query.scenario / "metrics"
    entries: list[dict[str, Any]] = []
    for folder in sorted(root.iterdir()):
        file: Path = folder / f"{system}.json"
        if re.fullmatch(query.folders, folder.name) and file.exists():
            entry: dict[str, Any] = json.loads(file.read_text()).get(query.key, {})
            if entry.get("status") == "success":
                entries.append(entry)

    def average(name: str | None) -> float | None:
        values: list[float] = [float(e[name]) for e in entries if name in e]
        return mean(values) if values else None

    name: str | None = "f1_score" if query.metric == "f1" else query.metric
    return Score(average(name), average("money_cost"), average("execution_time"))


def draw_panel(
    axes: Axes, values: list[float | None], number_format: str, missing: str
) -> None:
    """One bar per system; ours is the coloured one."""
    largest: float = max((v for v in values if v is not None), default=0.0) or 1.0
    for row, value in enumerate(values):
        if value is not None:
            axes.barh(
                row,
                value,
                height=0.66,
                color=PLAN_COLOUR if row == 0 else BASELINE_COLOUR,
            )
        axes.annotate(
            missing if value is None else format(value, number_format),
            (value or 0.0, row),
            xytext=(4, 0),
            textcoords="offset points",
            va="center",
            fontsize=8.5,
            color=MUTED if value is None else TEXT,
            fontweight="bold" if row == 0 else "normal",
        )
    axes.set_xlim(0, largest * 1.3)
    axes.set_ylim(len(values) - 0.4, -0.6)
    axes.set_xticks([])
    axes.tick_params(length=0, labelsize=9, labelcolor=TEXT)
    for side in ("top", "right", "bottom"):
        axes.spines[side].set_visible(False)
    axes.spines["left"].set_color(MUTED)


def main() -> None:
    figure, grid = plt.subplots(
        len(QUERIES), 3, figsize=(13, 1.35 * len(QUERIES) + 1.0), layout="constrained"
    )
    names: list[str] = [OURS, *SYSTEMS.values()]
    for row, query in enumerate(QUERIES):
        scores: list[Score] = [our_score(query)]
        scores += [published_score(query, system) for system in SYSTEMS]
        quality, cost, seconds = grid[row]
        label: str = {"f1": "F1 ↑", "relative_error": "relative error ↓"}.get(
            query.metric or "", "not comparable"
        )
        draw_panel(
            quality,
            [s.quality for s in scores],
            ".2f",
            "no result" if query.metric else "other metric",
        )
        draw_panel(cost, [s.cost for s in scores], ".3g", "no result")
        draw_panel(seconds, [s.seconds for s in scores], ".0f", "no result")
        quality.set_yticks(range(len(names)), names)
        cost.set_yticks([])
        seconds.set_yticks([])
        heading: str = f"{query.title}: {label}"
        quality.set_title(heading, loc="left", fontsize=10, fontweight="bold")
        cost.set_title("cost, USD ↓", loc="left", fontsize=9, color=MUTED)
        note: str = f"   ({query.note})" if query.note else ""
        seconds.set_title(f"time, s ↓{note}", loc="left", fontsize=9, color=MUTED)
        print(query.title, dict(zip(names, scores)))
    figure.supxlabel(
        "Each panel has its own scale. Ours: gpt-6-luna, mean of the current runs. "
        "Others: gemini-2.5-flash, published by SemBench.\n"
        "Different models, prices and sessions: compare quality directly, cost and "
        "time only roughly.",
        fontsize=8.5,
        color=MUTED,
    )
    figure.savefig(TARGET, dpi=150)
    plt.close(figure)
    print(f"wrote {TARGET}")


if __name__ == "__main__":
    main()
