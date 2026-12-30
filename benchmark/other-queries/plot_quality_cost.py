"""Quality, cost and time of the three queries that are not in the handout.

    uv run python -m benchmark.other-queries.plot_quality_cost

Reads the runs labelled "other_queries" in benchmark/csv/ and writes
benchmark/other-queries/quality-cost.png. Sends no API request. A bar is the mean over
the runs and the thin line goes from the lowest to the highest.
"""

from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes

from benchmark.plot.config import (
    GRID,
    MUTED,
    PLAN_COLOUR,
    TEXT,
    Spread,
    column,
    hide_spines,
    rows_where,
    spread,
    write_beside,
)
from rowracle.benchmark import RUNS_DIR

TARGET: Path = Path(__file__).parent / "quality-cost.png"
LABEL: str = "other_queries"


@dataclass(frozen=True)
class Bar:
    label: str
    value: Spread


@dataclass(frozen=True)
class Measure:
    csv_name: str
    column: str
    label: str


QUERY_NAMES: dict[str, str] = {
    "movie_q9": "Movie Q9: score reviews",
    "ecomm_q6": "E-Com Q6: classify images",
    "ecomm_q7": "E-Com Q7: text self-join",
}
QUALITY: list[Measure] = [
    Measure("movie_q9", "spearman", "Spearman"),
    Measure("ecomm_q6", "accuracy", "accuracy"),
    Measure("ecomm_q6", "ari", "ARI"),
    Measure("ecomm_q7", "precision", "precision"),
    Measure("ecomm_q7", "recall", "recall"),
    Measure("ecomm_q7", "f1", "F1"),
    Measure("ecomm_q7", "f1_distinct", "F1 without self pairs"),
]


def labelled_runs(csv_name: str) -> pd.DataFrame:
    runs: pd.DataFrame = pd.read_csv(RUNS_DIR / f"{csv_name}.csv")
    return rows_where(runs, column(runs, "label") == LABEL)


def draw_bars(axes: Axes, title: str, bars: list[Bar], number_format: str) -> None:
    """Horizontal bars from the top, with the mean written after each one."""
    top: float = max(bar.value.high for bar in bars)
    for row, bar in enumerate(bars):
        value: Spread = bar.value
        axes.barh(row, value.mean, height=0.6, color=PLAN_COLOUR)
        axes.plot([value.low, value.high], [row, row], color=TEXT, linewidth=1.2)
        write_beside(
            axes,
            format(value.mean, number_format),
            value.high,
            row,
            fontsize=9,
            color=TEXT,
        )
    axes.set_yticks(range(len(bars)), [bar.label for bar in bars])
    axes.set_ylim(len(bars) - 0.5, -0.5)
    axes.set_xlim(0, top * 1.2)
    axes.set_title(title, loc="left", fontsize=10, fontweight="bold", color=TEXT)
    axes.grid(axis="x", color=GRID)
    axes.set_axisbelow(True)
    axes.tick_params(length=0, labelsize=8.5, labelcolor=MUTED)
    hide_spines(axes, "top", "right", "left", "bottom")


def main() -> None:
    runs: dict[str, pd.DataFrame] = {name: labelled_runs(name) for name in QUERY_NAMES}
    quality: list[Bar] = [
        Bar(
            f"{QUERY_NAMES[m.csv_name].split(':')[0]}  {m.label}",
            spread(column(runs[m.csv_name], m.column)),
        )
        for m in QUALITY
    ]
    cost: list[Bar] = [
        Bar(text, spread(column(runs[name], "cost_usd") * 100))
        for name, text in QUERY_NAMES.items()
    ]
    seconds: list[Bar] = [
        Bar(text, spread(column(runs[name], "seconds")))
        for name, text in QUERY_NAMES.items()
    ]

    figure, axes = plt.subplot_mosaic(
        [["quality", "cost"], ["quality", "seconds"]],
        figsize=(12, 5),
        width_ratios=[1.2, 1],
        layout="constrained",
    )
    draw_bars(axes["quality"], "Quality, higher is better", quality, ".2f")
    # Thin lines between the three queries.
    for boundary in (0.5, 2.5):
        axes["quality"].axhline(boundary, color=MUTED, linewidth=0.6)
    draw_bars(axes["cost"], "Cost per run, US cents", cost, ".2f")
    draw_bars(axes["seconds"], "Time per run, seconds", seconds, ".0f")
    counts: str = "/".join(sorted({str(len(table)) for table in runs.values()}))
    figure.supxlabel(
        f"gpt-6-luna, {counts} runs per query, empty cache. Bar: mean, black line: lowest to "
        "highest run. Q6 and Q7 use small samples, Q9 all rows of the query."
        "\nMovie Q9's cost counts 256 calls; only 128 reviews are distinct.",
        fontsize=8.5,
        color=MUTED,
    )
    figure.savefig(TARGET, dpi=150)
    plt.close(figure)
    print(f"wrote {TARGET}")


if __name__ == "__main__":
    main()
