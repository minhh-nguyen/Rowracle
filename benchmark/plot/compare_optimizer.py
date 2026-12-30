"""The engine with the join optimizer, next to its default and to SemBench's published systems.

    uv run python -m benchmark.plot.compare_optimizer

Reads the runs labelled "join_optimizer" and the current default runs in benchmark/csv/, and
the published metrics (see config.published_score). Writes benchmark/plot/join_optimizer.png,
prints the same numbers and sends no API request.

The optimizer only changes text x image joins, so MMQA Q2a and Q7. On the other queries the
two rows of this engine run the same plan and show the noise between sessions.
"""

from dataclasses import dataclass

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes

from benchmark.plot.config import (
    FIVE,
    GRID,
    MUTED,
    PLAN_COLOUR,
    QUERIES,
    SYSTEMS,
    TEXT,
    Query,
    Score,
    Spread,
    column,
    current_runs,
    hide_spines,
    published_score,
    quality_per_run,
    rows_where,
    runs_of_variant,
    save,
    spread,
    write_beside,
)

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


def our_result(query: Query, name: str, colour: str, runs: pd.DataFrame) -> Result:
    runs = runs_of_variant(query, runs)
    return Result(
        f"{name} ({len(runs)} runs)",
        colour,
        spread(quality_per_run(query, runs)),
        spread(column(runs, "cost_usd")),
        spread(column(runs, "seconds")),
    )


def point(value: float | None) -> Spread | None:
    return None if value is None else Spread(value, value, value)


def published_result(query: Query, system: str, name: str) -> Result:
    score: Score = published_score(query, system)
    return Result(
        name, PRIOR_COLOUR, point(score.quality), point(score.cost), point(score.seconds)
    )


def results_of(query: Query) -> list[Result]:
    runs: pd.DataFrame = pd.read_csv(query.csv_path)
    labelled: pd.DataFrame = rows_where(runs, column(runs, "label") == LABEL)
    return [
        our_result(query, "optimizer", PLAN_COLOUR, labelled),
        our_result(query, "default", DEFAULT_COLOUR, current_runs(query.csv_path)),
        *(published_result(query, system, name) for system, name in SYSTEMS.items()),
    ]


def draw_panel(
    axes: Axes,
    colours: list[str],
    values: list[Spread | None],
    number_format: str,
    limits: tuple[float, float],
) -> None:
    """One dot per system at its mean, with a line from the lowest to the highest run."""
    axes.set_xlim(*limits)
    for row, (colour, value) in enumerate(zip(colours, values, strict=True)):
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
        axes.plot([value.low, value.high], [row, row], color=colour, linewidth=2.5)
        axes.plot(value.mean, row, "o", color=colour, markersize=7)
        write_beside(
            axes,
            format(value.mean, number_format),
            value.high,
            row,
            gap=7,
            fontsize=8.5,
            color=TEXT,
            fontweight="bold" if row == 0 else "normal",
        )
    axes.set_ylim(len(values) - 0.4, -0.6)
    axes.set_yticks([])
    axes.grid(axis="x", color=GRID)
    axes.set_axisbelow(True)
    axes.tick_params(length=0, labelsize=8, labelcolor=MUTED)
    hide_spines(axes, "top", "right", "left", "bottom")


def main() -> None:
    figure, grid = plt.subplots(
        len(ALL_QUERIES), 3, figsize=(14, 19), layout="constrained"
    )
    for (quality, cost, seconds), query in zip(grid, ALL_QUERIES, strict=True):
        results: list[Result] = results_of(query)
        colours: list[str] = [r.colour for r in results]
        cost.set_xscale("log")
        seconds.set_xscale("log")
        draw_panel(quality, colours, [r.quality for r in results], ".2f", (-0.03, 1.15))
        draw_panel(cost, colours, [r.cost for r in results], ".2g", (1e-5, 30))
        draw_panel(seconds, colours, [r.seconds for r in results], ".0f", (0.5, 3000))
        quality.set_yticks(range(len(results)), [r.name for r in results])
        quality.tick_params(axis="y", labelsize=9, labelcolor=TEXT)

        heading: str = f"{query.title}: {METRIC_NAMES[query.metric]}"
        note: str = f"   {query.note}" if query.note else ""
        quality.set_title(heading, loc="left", fontsize=10, fontweight="bold")
        cost.set_title("cost, USD (log)", loc="left", fontsize=9, color=MUTED)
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
    save(figure, "join_optimizer.png", dpi=130)


if __name__ == "__main__":
    main()
