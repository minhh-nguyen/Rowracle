"""The engine with the join optimizer, next to its default and to SemBench's published systems.

    uv run python -m benchmark.plot.compare_optimizer

Reads the runs labelled "join_optimizer" and the current default runs in benchmark/csv/, and
the published metrics (see compare_prior.py). Writes benchmark/plot/join_optimizer.png,
prints the same numbers and sends no API request.

The optimizer only changes text x image joins, so MMQA Q2a and Q7. On the other queries the
two rows of this engine run the same plan and show the noise between sessions.
"""

from dataclasses import dataclass, replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # write files; open no window

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes

from benchmark.plot.compare_prior import (
    FIVE,
    QUERIES,
    SYSTEMS,
    Query,
    published_score,
)
from benchmark.plot.plot_runs import (
    GRID,
    MUTED,
    PLAN_COLOUR,
    TEXT,
    Spread,
    column,
    current_runs,
    f1_per_run,
    rows_where,
    spread,
)
from rowracle.benchmark import RUNS_DIR

TARGET: Path = Path(__file__).parent / "join_optimizer.png"
LABEL: str = "join_optimizer"
DEFAULT_COLOUR: str = "#8fbdf0"
PRIOR_COLOUR: str = "#8a8a8a"
SMALL: str = "ours: only 20 rows, published: full SemBench sample"

#: The nine handout queries; the last three ran on less data than the published runs.
ALL_QUERIES: list[Query] = [
    *QUERIES,
    Query("Movie Q1", "movie", "Q1", "movie_q1", "f1", FIVE, note=SMALL),
    Query("E-comm Q1", "ecomm", "Q1", "ecomm_q1", "f1", FIVE, note=SMALL),
    Query("E-comm Q3", "ecomm", "Q3", "ecomm_q3", "ari", FIVE, note=SMALL),
]
METRIC_NAMES: dict[str, str] = {
    "f1": "F1, higher is better",
    "relative_error": "relative error, lower is better",
    "ari": "ARI, higher is better",
}


@dataclass(frozen=True)
class Result:
    name: str
    colour: str
    quality: Spread | None
    cost: Spread | None
    seconds: Spread | None


def labelled_runs(path: Path) -> pd.DataFrame:
    runs: pd.DataFrame = pd.read_csv(path)
    return rows_where(runs, column(runs, "label") == LABEL)


def our_result(query: Query, name: str, colour: str, runs: pd.DataFrame) -> Result:
    if query.variant is not None:
        runs = rows_where(runs, column(runs, "variant") == query.variant)
    if query.metric != "f1":
        quality: pd.Series = column(runs, query.metric)
    elif "correct" in runs:  # a one-row answer is right or wrong
        quality = column(runs, "correct").astype(float)
    else:
        quality = f1_per_run(runs)
    return Result(
        f"{name} ({len(runs)} runs)",
        colour,
        spread(quality),
        spread(column(runs, "cost_usd")),
        spread(column(runs, "seconds")),
    )


def point(value: float | None) -> Spread | None:
    return None if value is None else Spread(value, value, value)


def results_of(query: Query) -> list[Result]:
    path: Path = RUNS_DIR / f"{query.csv_name}.csv"
    results: list[Result] = [
        our_result(query, "optimizer", PLAN_COLOUR, labelled_runs(path)),
        our_result(query, "default", DEFAULT_COLOUR, current_runs(path)),
    ]
    # SemBench stores the ARI of E-Commerce Q3 as "accuracy".
    published: Query = (
        replace(query, metric="accuracy") if query.metric == "ari" else query
    )
    for system, name in SYSTEMS.items():
        score = published_score(published, system)
        results.append(
            Result(
                name,
                PRIOR_COLOUR,
                point(score.quality),
                point(score.cost),
                point(score.seconds),
            )
        )
    return results


def draw_panel(
    axes: Axes,
    results: list[Result],
    values: list[Spread | None],
    number_format: str,
    limits: tuple[float, float],
    log: bool,
) -> None:
    """One dot per system at its mean, with a line from the lowest to the highest run."""
    if log:
        axes.set_xscale("log")
    axes.set_xlim(*limits)
    for row, (result, value) in enumerate(zip(results, values, strict=True)):
        if value is None:
            axes.annotate(
                "no result",
                (0.01, row),
                xycoords=("axes fraction", "data"),
                va="center",
                fontsize=8,
                color=MUTED,
            )
            continue
        axes.plot(
            [value.low, value.high], [row, row], color=result.colour, linewidth=2.5
        )
        axes.plot(value.mean, row, "o", color=result.colour, markersize=7)
        axes.annotate(
            format(value.mean, number_format),
            (value.high, row),
            xytext=(7, 0),
            textcoords="offset points",
            va="center",
            fontsize=8.5,
            color=TEXT,
            fontweight="bold" if row == 0 else "normal",
        )
    axes.set_ylim(len(results) - 0.4, -0.6)
    axes.set_yticks([])
    axes.grid(axis="x", color=GRID)
    axes.set_axisbelow(True)
    axes.tick_params(length=0, labelsize=8, labelcolor=MUTED)
    for side in ("top", "right", "left", "bottom"):
        axes.spines[side].set_visible(False)


def main() -> None:
    figure, grid = plt.subplots(
        len(ALL_QUERIES), 3, figsize=(14, 19), layout="constrained"
    )
    for row, query in enumerate(ALL_QUERIES):
        results: list[Result] = results_of(query)
        quality, cost, seconds = grid[row]
        draw_panel(
            quality, results, [r.quality for r in results], ".2f", (-0.03, 1.15), False
        )
        draw_panel(cost, results, [r.cost for r in results], ".2g", (1e-5, 30), True)
        draw_panel(
            seconds, results, [r.seconds for r in results], ".0f", (0.5, 3000), True
        )
        quality.set_yticks(range(len(results)), [r.name for r in results])
        quality.tick_params(axis="y", labelsize=9, labelcolor=TEXT)
        quality.set_title(
            f"{query.title}: {METRIC_NAMES[query.metric]}",
            loc="left",
            fontsize=10,
            fontweight="bold",
        )
        cost.set_title("cost, USD (log)", loc="left", fontsize=9, color=MUTED)
        note: str = f"   {query.note}" if query.note else ""
        seconds.set_title(f"time, s (log){note}", loc="left", fontsize=9, color=MUTED)
        print(query.title)
        for r in results:
            print("  ", r.name, r.quality, r.cost, r.seconds)
    figure.supxlabel(
        "Dot: mean, line: lowest to highest run. Blue: this engine, gpt-6-luna. Grey: "
        "published by SemBench, gemini-2.5-flash, mean of the successful repeats.\n"
        "The models, prices and sessions differ, so a gap can come from the model as well "
        "as from the engine. The optimizer changes only MMQA Q2a and Q7.",
        fontsize=9,
        color=MUTED,
    )
    figure.savefig(TARGET, dpi=130)
    plt.close(figure)
    print(f"wrote {TARGET}")


if __name__ == "__main__":
    main()
