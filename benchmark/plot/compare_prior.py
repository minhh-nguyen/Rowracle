"""The current engine next to the systems SemBench published results for.

    uv run python -m benchmark.plot.compare_prior

Reads benchmark/csv/ (our runs, see config.CURRENT_SINCE) and
SemBench/files/<scenario>/metrics/ (LOTUS, Palimpzest, ThalamusDB and BigQuery with
gemini-2.5-flash). Writes benchmark/plot/prior_work.png, prints the same numbers and
sends no API request. The models differ, so a gap in quality, cost or time can come from
the model as well as from the engine: this is context, not a ranking.

Only queries that ran on the same data as the published runs are drawn. Movie Q1 (first
20 reviews) and E-Commerce Q1 and Q3 (20-row samples; the one of Q1 holds every gold row)
are left out until they run on that data.
"""

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes

from benchmark.plot.config import (
    BASELINE_COLOUR,
    MUTED,
    PLAN_COLOUR,
    QUERIES,
    SYSTEMS,
    TEXT,
    Query,
    Score,
    column,
    current_runs,
    hide_spines,
    published_score,
    quality_per_run,
    runs_of_variant,
    save,
    write_beside,
)

METRIC_NAMES: dict[str, str] = {"f1": "F1 ↑", "relative_error": "relative error ↓"}


def our_score(query: Query) -> Score:
    runs: pd.DataFrame = runs_of_variant(query, current_runs(query.csv_path))
    return Score(
        float(quality_per_run(query, runs).mean()),
        float(column(runs, "cost_usd").mean()),
        float(column(runs, "seconds").mean()),
    )


def draw_panel(axes: Axes, values: list[float | None], number_format: str) -> None:
    """One bar per system; ours is the coloured one."""
    largest: float = max((v for v in values if v is not None), default=0.0) or 1.0
    for row, value in enumerate(values):
        if value is not None:
            colour: str = PLAN_COLOUR if row == 0 else BASELINE_COLOUR
            axes.barh(row, value, height=0.66, color=colour)
        write_beside(
            axes,
            "no result" if value is None else format(value, number_format),
            value or 0.0,
            row,
            gap=4,
            fontsize=8.5,
            color=MUTED if value is None else TEXT,
            fontweight="bold" if row == 0 else "normal",
        )
    axes.set_xlim(0, largest * 1.3)
    axes.set_ylim(len(values) - 0.4, -0.6)
    axes.set_xticks([])
    axes.set_yticks([])
    axes.tick_params(length=0, labelsize=9, labelcolor=TEXT)
    hide_spines(axes, "top", "right", "bottom")
    axes.spines["left"].set_color(MUTED)


def main() -> None:
    figure, grid = plt.subplots(
        len(QUERIES), 3, figsize=(13, 1.35 * len(QUERIES) + 1.0), layout="constrained"
    )
    names: list[str] = ["this engine", *SYSTEMS.values()]
    for (quality, cost, seconds), query in zip(grid, QUERIES, strict=True):
        scores: list[Score] = [our_score(query)]
        scores += [published_score(query, system) for system in SYSTEMS]
        draw_panel(quality, [s.quality for s in scores], ".2f")
        draw_panel(cost, [s.cost for s in scores], ".3g")
        draw_panel(seconds, [s.seconds for s in scores], ".0f")
        quality.set_yticks(range(len(names)), names)

        heading: str = f"{query.title}: {METRIC_NAMES[query.metric]}"
        note: str = f"   ({query.note})" if query.note else ""
        quality.set_title(heading, loc="left", fontsize=10, fontweight="bold")
        cost.set_title("cost, USD ↓", loc="left", fontsize=9, color=MUTED)
        seconds.set_title(f"time, s ↓{note}", loc="left", fontsize=9, color=MUTED)
        print(query.title, dict(zip(names, scores)))
    figure.supxlabel(
        "Each panel has its own scale. Ours: gpt-6-luna, mean of the current runs. "
        "Others: gemini-2.5-flash, published by SemBench.\n"
        "Different models, prices and sessions: a gap can come from the model as well as "
        "from the engine, also in quality.",
        fontsize=8.5,
        color=MUTED,
    )
    save(figure, "prior_work.png", dpi=150)


if __name__ == "__main__":
    main()
