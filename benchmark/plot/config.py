"""What the plot scripts share: colours, how to read runs, published scores, drawing helpers."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any, cast

import matplotlib

matplotlib.use("Agg")  # write files; open no window

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from rowracle.benchmark import RUNS_DIR
from rowracle.config import PROJECT_ROOT

PLOT_DIR: Path = Path(__file__).parent

PLAN_COLOUR: str = "#257de0"
BASELINE_COLOUR: str = "#a8a8a8"
TEXT: str = "#191919"
MUTED: str = "#666666"
GRID: str = "#e6e6e6"

#: Runs from this time on were made with the current engine. Raise it when a change
#: moves the results, so that old and new code are not averaged together.
CURRENT_SINCE: str = "2026-12-29T09:50"


# --- Our runs, benchmark/csv/ ---


@dataclass(frozen=True)
class Spread:
    """The mean of one number over several runs, with its smallest and largest."""

    mean: float
    low: float
    high: float


def column(table: pd.DataFrame, name: str) -> pd.Series:
    """One column of a table; pandas' own hints do not say it is a Series."""
    return cast(pd.Series, table[name])


def rows_where(table: pd.DataFrame, keep: pd.Series) -> pd.DataFrame:
    """The rows marked True; pandas' own hints do not say it is a DataFrame."""
    return cast(pd.DataFrame, table[keep])


def spread(values: pd.Series) -> Spread:
    return Spread(float(values.mean()), float(values.min()), float(values.max()))


def f1_per_run(runs: pd.DataFrame) -> pd.Series:
    """F1 of every run from its precision and recall; 0 when both are 0."""
    precision: pd.Series = column(runs, "precision")
    recall: pd.Series = column(runs, "recall")
    f1: pd.Series = 2 * precision * recall / (precision + recall)
    return f1.fillna(0.0)


def current_runs(path: Path) -> pd.DataFrame:
    """The unlabelled runs of one query that were made with the current engine."""
    runs: pd.DataFrame = pd.read_csv(path, keep_default_na=False, na_values=[""])
    is_current: pd.Series = column(runs, "label").isna() & (
        column(runs, "time") >= CURRENT_SINCE
    )
    return rows_where(runs, is_current).copy()


# --- Results published by SemBench, SemBench/files/<scenario>/metrics/ ---

#: SemBench file name -> name in the chart, top to bottom.
SYSTEMS: dict[str, str] = {
    "lotus": "LOTUS",
    "palimpzest": "Palimpzest",
    "thalamusdb": "ThalamusDB",
    "bigquery": "BigQuery",
}
#: Our metric -> its name in SemBench, where the two differ.
PUBLISHED_METRICS: dict[str, str] = {"f1": "f1_score", "ari": "accuracy"}

#: The published repeats at the scale factor used here.
FIVE: str = r"across_system_2\.5flash_[1-5]"
MMQA: str = r"across_system_2\.5flash_sf100(_repeat\d)?"
ANIMALS: str = r"across_system_2\.5flash_sf200(_repeat\d)?"


@dataclass(frozen=True)
class Query:
    title: str
    scenario: str
    key: str
    csv_name: str
    #: "f1", "relative_error" or "ari".
    metric: str
    #: Which published repeats to average, as a pattern for their folder names.
    folders: str
    #: Which of our plans to take, when the CSV holds several.
    variant: str | None = None
    #: What makes our run differ from the published one.
    note: str = ""

    @property
    def csv_path(self) -> Path:
        return RUNS_DIR / f"{self.csv_name}.csv"


#: The handout queries that ran on the same data as the published runs.
QUERIES: list[Query] = [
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
    Query("MMQA Q1", "mmqa", "Q1", "mmqa_q1", "f1", MMQA, "default"),
    Query("MMQA Q2a", "mmqa", "Q2a", "mmqa_q2a", "f1", MMQA, note="ours: tuned on this query"),
    Query(
        "MMQA Q7",
        "mmqa",
        "Q7",
        "mmqa_q7",
        "f1",
        MMQA,
        note="ours: tuned on this query, no Europe filter",
    ),
    Query("Animals Q1", "animals", "Q1", "animals_q1", "relative_error", ANIMALS),
    Query("Animals Q10", "animals", "Q10", "animals_q10", "f1", ANIMALS),
]


@dataclass(frozen=True)
class Score:
    #: None when the system has no comparable or no successful run.
    quality: float | None
    cost: float | None
    seconds: float | None


def runs_of_variant(query: Query, runs: pd.DataFrame) -> pd.DataFrame:
    """Only the runs of the plan that the query compares."""
    if query.variant is None:
        return runs
    return rows_where(runs, column(runs, "variant") == query.variant)


def quality_per_run(query: Query, runs: pd.DataFrame) -> pd.Series:
    if query.metric != "f1":
        return column(runs, query.metric)
    if "correct" in runs:  # a one-row answer is right or wrong, which equals its F1
        return column(runs, "correct").astype(float)
    return f1_per_run(runs)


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

    def average(name: str) -> float | None:
        values: list[float] = [float(e[name]) for e in entries if name in e]
        return mean(values) if values else None

    return Score(
        average(PUBLISHED_METRICS.get(query.metric, query.metric)),
        average("money_cost"),
        average("execution_time"),
    )


# --- Drawing ---


def write_beside(
    axes: Axes, text: str, x: float, y: float, gap: float = 5, **style: Any
) -> None:
    """Write text ``gap`` points to the right of a data point (left when negative)."""
    axes.annotate(
        text, (x, y), xytext=(gap, 0), textcoords="offset points", va="center", **style
    )


def hide_spines(axes: Axes, *sides: str) -> None:
    for side in sides:
        axes.spines[side].set_visible(False)


def save(figure: Figure, name: str, dpi: int) -> None:
    target: Path = PLOT_DIR / name
    figure.savefig(target, dpi=dpi)
    plt.close(figure)
    print(f"wrote {target}")
