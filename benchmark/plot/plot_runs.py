"""One overview of the current engine: precision, recall, F1, cost and time side by side.

    uv run python -m benchmark.plot.plot_runs

Reads benchmark/csv/<query>.csv and writes benchmark/plot/overview.png. Only runs of the
current engine count (no RUN_LABEL, started after config.CURRENT_SINCE); older experiments
stay in the CSV files. A query with several plans gets one row per plan. A bar is the mean
over the runs and the thin line goes from the lowest to the highest.
"""

from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes

from benchmark.plot.config import (
    BASELINE_COLOUR,
    GRID,
    MUTED,
    PLAN_COLOUR,
    TEXT,
    Spread,
    column,
    current_runs,
    f1_per_run,
    hide_spines,
    rows_where,
    save,
    spread,
    write_beside,
)
from rowracle.benchmark import RUNS_DIR

#: The handout queries per scenario, from top to bottom.
SCENARIOS: dict[str, list[str]] = {
    "Movie": ["movie_q1", "movie_q3"],
    "E-Commerce": ["ecomm_q1", "ecomm_q3"],
    "MMQA": ["mmqa_q1", "mmqa_q2a", "mmqa_q7"],
    "Wildlife": ["animals_q1", "animals_q10"],
}
#: Empty space between two scenarios, in rows.
SCENARIO_GAP: float = 0.9
#: Below this share of really-sent requests a run was mostly answered by the cache.
MIN_NEW_SHARE: float = 0.9


@dataclass(frozen=True)
class Plan:
    name: str
    is_baseline: bool
    runs: int
    #: None for a query without a set of returned rows (E-Commerce Q3, Wildlife Q10).
    precision: Spread | None
    recall: Spread | None
    f1: Spread | None
    cost_cents: Spread
    #: None when every run of the plan was answered by the cache.
    seconds: Spread | None


@dataclass(frozen=True)
class Row:
    y: float
    label: str
    #: None when the query has no run yet.
    plan: Plan | None


@dataclass(frozen=True)
class Panel:
    title: str
    #: The attribute of Plan it shows.
    name: str
    number_format: str
    missing_note: str
    limit: float | None = None


PANELS: list[Panel] = [
    Panel("Precision ↑", "precision", ".2f", "not applicable", limit=1.0),
    Panel("Recall ↑", "recall", ".2f", "not applicable", limit=1.0),
    Panel("F1 ↑", "f1", ".2f", "not applicable", limit=1.0),
    Panel("Cost per run, US cents ↓", "cost_cents", ".3f", "not recorded"),
    Panel("Time per run, seconds ↓", "seconds", ".0f", "cached, no real time"),
]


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
        has_rows: bool = "precision" in of_plan and "recall" in of_plan
        plans.append(
            Plan(
                name=name,
                is_baseline=all(
                    str(label).startswith("baseline") for label in of_plan["label"]
                ),
                runs=len(of_plan),
                precision=spread(column(of_plan, "precision")) if has_rows else None,
                recall=spread(column(of_plan, "recall")) if has_rows else None,
                f1=spread(f1_per_run(of_plan)) if has_rows else None,
                cost_cents=spread(column(of_plan, "cost_usd") * 100),
                seconds=None if timed.empty else spread(column(timed, "seconds")),
            )
        )
    return plans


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
            for plan in plans or [None]:
                # The plan's name matters only when there is something to compare.
                name: str = f"  {plan.name}" if plan and len(plans) > 1 else ""
                run_count: int = plan.runs if plan else 0
                rows.append(Row(y, f"{short_name}{name}  (n={run_count})", plan))
                y += 1
    return rows, headings


def draw_panel(axes: Axes, panel: Panel, rows: list[Row]) -> None:
    """Draw one bar per row, with its value written behind it."""
    largest: float = 0.0
    for row in rows:
        value: Spread | None = getattr(row.plan, panel.name) if row.plan else None
        if row.plan is None or value is None:
            note: str = "no run yet" if row.plan is None else panel.missing_note
            write_beside(axes, note, 0, row.y, fontsize=9, color=MUTED, style="italic")
            continue
        largest = max(largest, value.high)
        colour: str = BASELINE_COLOUR if row.plan.is_baseline else PLAN_COLOUR
        axes.barh(row.y, value.mean, height=0.62, color=colour, zorder=2)
        if value.high > value.low:
            axes.hlines(
                row.y, value.low, value.high, color=TEXT, linewidth=1.2, zorder=3
            )
        text: str = format(value.mean, panel.number_format)
        write_beside(axes, text, value.high, row.y, fontsize=9.5, color=TEXT)
    axes.set_xlim(0, (panel.limit or largest or 1.0) * 1.22)  # room for the numbers
    axes.set_title(panel.title, loc="left", fontsize=11, fontweight="bold", color=TEXT)
    axes.grid(axis="x", color=GRID, linewidth=0.8)
    axes.set_axisbelow(True)
    axes.tick_params(length=0, labelsize=9, labelcolor=MUTED)
    axes.locator_params(axis="x", nbins=5)
    if panel.limit == 1.0:
        axes.set_xticks([0, 0.5, 1])
    hide_spines(axes, "top", "right", "bottom")
    axes.spines["left"].set_color(MUTED)


def main() -> None:
    rows, headings = build_rows()
    run_counts: list[int] = [row.plan.runs for row in rows if row.plan is not None]
    if not run_counts:
        print(f"no run CSV in {RUNS_DIR}; run a benchmark first")
        return

    height: float = rows[-1].y + 1
    figure, grid = plt.subplots(
        1, len(PANELS), figsize=(17, 1.3 + 0.42 * height), sharey=True
    )
    for axes, panel in zip(grid, PANELS, strict=True):
        draw_panel(axes, panel, rows)

    first: Axes = grid[0]
    first.set_ylim(height - 0.4, -0.5)  # the first query at the top
    first.set_yticks([row.y for row in rows], [row.label for row in rows])
    first.tick_params(axis="y", labelsize=10, labelcolor=TEXT)
    for scenario, y in headings.items():
        write_beside(
            first,
            scenario,
            0,
            y,
            gap=-6,
            ha="right",
            fontsize=10.5,
            fontweight="bold",
            color=TEXT,
            annotation_clip=False,
        )

    fewest, most = min(run_counts), max(run_counts)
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
    save(figure, "overview.png", dpi=160)


if __name__ == "__main__":
    main()
