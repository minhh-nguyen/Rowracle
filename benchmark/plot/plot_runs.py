"""One overview of the current engine: precision, recall, F1, cost and time side by side.

    uv run python -m benchmark.plot.plot_runs

Reads benchmark/csv/<query>.csv and writes benchmark/plot/overview.png. Only runs of the
current engine count (no RUN_LABEL, started after CURRENT_SINCE); older experiments stay in
the CSV files. A query with several plans gets one row per plan. A bar is the mean over the
runs and the thin line goes from the lowest to the highest.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import cast

import matplotlib

matplotlib.use("Agg")  # write files; open no window

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes

from aidm_semantic_query.benchmark import RUNS_DIR

TARGET: Path = Path(__file__).parent / "overview.png"
#: The handout queries per scenario, from top to bottom.
SCENARIOS: dict[str, list[str]] = {
    "Movie": ["movie_q1", "movie_q3"],
    "E-Commerce": ["ecomm_q1", "ecomm_q3"],
    "MMQA": ["mmqa_q1", "mmqa_q2a", "mmqa_q7"],
    "Wildlife": ["animals_q1", "animals_q10"],
}
PLAN_COLOUR: str = "#257de0"
BASELINE_COLOUR: str = "#a8a8a8"
TEXT: str = "#191919"
MUTED: str = "#666666"
GRID: str = "#e6e6e6"
#: Empty space between two scenarios, in rows.
SCENARIO_GAP: float = 0.9


#: Runs from this time on were made with the current engine. Raise it when a change
#: moves the results, so that old and new code are not averaged together.
CURRENT_SINCE: str = "2026-12-28T21:00"


#: Below this share of really-sent requests a run was mostly answered by the cache.
MIN_NEW_SHARE: float = 0.9


@dataclass(frozen=True)
class Spread:
    """The mean of one number over the runs of a plan, with its smallest and largest."""

    mean: float
    low: float
    high: float


@dataclass(frozen=True)
class Plan:
    name: str
    is_baseline: bool
    runs: int
    #: None for a query without a set of returned rows (E-Commerce Q3, Wildlife Q10).
    precision: Spread | None
    recall: Spread | None
    f1: Spread | None
    cost: Spread
    #: None when every run of the plan was answered by the cache.
    seconds: Spread | None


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


def plan_names(runs: pd.DataFrame) -> list[str]:
    """For each run, the name of its plan: its wording and label, else its model."""
    names: list[str] = []
    for variant, label, model in zip(runs["variant"], runs["label"], runs["model"]):
        parts: list[str] = [
            str(value)
            for value in (variant, label)
            if str(value) not in ("", "nan", "default")
        ]
        if len(set(runs["model"])) > 1 or not parts:
            parts.append(str(model))
        names.append(" · ".join(parts))
    return names


def load_plans(path: Path) -> list[Plan]:
    """Read one query's runs; return one Plan per plan."""
    runs: pd.DataFrame = current_runs(path)
    runs["plan"] = plan_names(runs)

    plans: list[Plan] = []
    for name in dict.fromkeys(str(value) for value in runs["plan"]):
        of_plan: pd.DataFrame = rows_where(runs, column(runs, "plan") == name)
        is_timed: pd.Series = column(of_plan, "new_requests") >= (
            MIN_NEW_SHARE * column(of_plan, "calls")
        )
        timed: pd.DataFrame = rows_where(of_plan, is_timed)
        labels: list[str] = [str(label) for label in of_plan["label"]]
        has_rows: bool = "precision" in of_plan and "recall" in of_plan
        plans.append(
            Plan(
                name=name,
                is_baseline=all(label.startswith("baseline") for label in labels),
                runs=len(of_plan),
                precision=spread(column(of_plan, "precision")) if has_rows else None,
                recall=spread(column(of_plan, "recall")) if has_rows else None,
                f1=spread(f1_per_run(of_plan)) if has_rows else None,
                cost=spread(column(of_plan, "cost_usd")),
                seconds=None if timed.empty else spread(column(timed, "seconds")),
            )
        )
    return plans


@dataclass(frozen=True)
class Row:
    y: float
    label: str
    #: None when the query has no run yet.
    plan: Plan | None


def build_rows() -> tuple[list[Row], dict[str, float]]:
    """All rows from top to bottom, and the height of each scenario's heading."""
    rows: list[Row] = []
    headings: dict[str, float] = {}
    y: float = 0.0
    for scenario, queries in SCENARIOS.items():
        headings[scenario] = y
        y += SCENARIO_GAP
        for query in queries:
            short_name: str = query.split("_")[1].upper()
            path: Path = RUNS_DIR / f"{query}.csv"
            plans: list[Plan] = load_plans(path) if path.exists() else []
            if not plans:
                rows.append(Row(y, f"{short_name}  (n=0)", None))
                y += 1
            for plan in plans:
                # The plan's name matters only when there is something to compare.
                name: str = (
                    f"{short_name}  {plan.name}" if len(plans) > 1 else short_name
                )
                rows.append(Row(y, f"{name}  (n={plan.runs})", plan))
                y += 1
    return rows, headings


def draw_panel(
    axes: Axes,
    title: str,
    bars: list[tuple[Row, Spread | None]],
    number_format: str,
    missing_note: str,
    limit: float | None = None,
) -> None:
    """Draw one bar per row, with its value written behind it."""
    largest: float = max((s.high for _, s in bars if s is not None), default=0.0)
    axes.set_xlim(0, (limit or largest or 1.0) * 1.22)  # room for the numbers
    for row, value in bars:
        if value is None:
            note: str = "no run yet" if row.plan is None else missing_note
            axes.annotate(
                note,
                (0, row.y),
                xytext=(5, 0),
                textcoords="offset points",
                va="center",
                fontsize=9,
                color=MUTED,
                style="italic",
            )
            continue
        is_baseline: bool = row.plan is not None and row.plan.is_baseline
        axes.barh(
            row.y,
            value.mean,
            height=0.62,
            color=BASELINE_COLOUR if is_baseline else PLAN_COLOUR,
            zorder=2,
        )
        if value.high > value.low:
            axes.hlines(
                row.y, value.low, value.high, color=TEXT, linewidth=1.2, zorder=3
            )
        axes.annotate(
            format(value.mean, number_format),
            (max(value.high, value.mean), row.y),
            xytext=(5, 0),
            textcoords="offset points",
            va="center",
            fontsize=9.5,
            color=TEXT,
        )
    axes.set_title(title, loc="left", fontsize=11, fontweight="bold", color=TEXT)
    axes.grid(axis="x", color=GRID, linewidth=0.8)
    axes.set_axisbelow(True)
    axes.tick_params(length=0, labelsize=9, labelcolor=MUTED)
    axes.locator_params(axis="x", nbins=5)
    for side in ("top", "right", "bottom"):
        axes.spines[side].set_visible(False)
    axes.spines["left"].set_color(MUTED)


def main() -> None:
    rows, headings = build_rows()
    plans: list[Plan] = [row.plan for row in rows if row.plan is not None]
    if not plans:
        print(f"no run CSV in {RUNS_DIR}; run a benchmark first")
        return

    height: float = rows[-1].y + 1
    figure, panels = plt.subplots(
        1,
        5,
        figsize=(17, 1.3 + 0.42 * height),
        sharey=True,
    )
    precision, recall, f1, cost, time = panels

    scores: list[tuple[Axes, str, list[tuple[Row, Spread | None]]]] = [
        (
            precision,
            "Precision ↑",
            [(row, row.plan.precision if row.plan else None) for row in rows],
        ),
        (
            recall,
            "Recall ↑",
            [(row, row.plan.recall if row.plan else None) for row in rows],
        ),
        (f1, "F1 ↑", [(row, row.plan.f1 if row.plan else None) for row in rows]),
    ]
    for axes, title, bars in scores:
        draw_panel(axes, title, bars, ".2f", "not applicable", limit=1.0)
        axes.set_xticks([0, 0.5, 1])

    draw_panel(
        cost,
        "Cost per run, US cents ↓",
        [(row, in_cents(row.plan.cost) if row.plan else None) for row in rows],
        ".3f",
        "not recorded",
    )
    draw_panel(
        time,
        "Time per run, seconds ↓",
        [(row, row.plan.seconds if row.plan else None) for row in rows],
        ".0f",
        "cached, no real time",
    )

    precision.set_ylim(height - 0.4, -0.5)  # the first query at the top
    precision.set_yticks([row.y for row in rows], [row.label for row in rows])
    precision.tick_params(axis="y", labelsize=10, labelcolor=TEXT)
    for scenario, y in headings.items():
        precision.annotate(
            scenario,
            (0, y),
            xytext=(-6, 0),
            textcoords="offset points",
            ha="right",
            va="center",
            fontsize=10.5,
            fontweight="bold",
            color=TEXT,
            annotation_clip=False,
        )

    fewest: int = min(plan.runs for plan in plans)
    most: int = max(plan.runs for plan in plans)
    runs: str = str(most) if fewest == most else f"{fewest} to {most}"
    figure.text(
        0.01,
        0.01,
        f"Bar: mean of {runs} run(s) per plan. Thin line: lowest to highest run. "
        "Precision, recall and F1 are means over the runs.",
        fontsize=8.5,
        color=MUTED,
    )
    figure.tight_layout(rect=(0, 0.04, 1, 1), w_pad=2)
    figure.savefig(TARGET, dpi=160)
    plt.close(figure)
    print(f"wrote {TARGET}")


def in_cents(dollars: Spread) -> Spread:
    return Spread(dollars.mean * 100, dollars.low * 100, dollars.high * 100)


if __name__ == "__main__":
    main()
