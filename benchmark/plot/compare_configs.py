"""How much SigLIP and verify change the time, cost and quality of the semantic joins.

    uv run python -m benchmark.plot.compare_configs
    uv run python -m benchmark.plot.compare_configs --label final_k5

Prints tables and draws two figures, both as "times faster / cheaper / more precise":

- plot/config_factors.png: SigLIP and verify, on and off, for the two image joins (runs
  with one label, because API latency differs between sessions);
- plot/all_queries_factors.png: every handout query, with the one other configuration
  that was measured for it, if any.

Reads benchmark/csv/ and sends no API request.
"""

import argparse
from dataclasses import dataclass

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Patch

from benchmark.plot.config import (
    BASELINE_COLOUR,
    GRID,
    MUTED,
    PLAN_COLOUR,
    TEXT,
    Spread,
    column,
    f1_per_run,
    hide_spines,
    rows_where,
    save,
    spread,
    write_beside,
)
from rowracle.benchmark import RUNS_DIR

NEITHER: str = "SigLIP off, verify off"
VERIFY_ONLY: str = "SigLIP off, verify on"
SIGLIP_ONLY: str = "SigLIP on, verify off"
BOTH: str = "SigLIP on, verify on"

#: The "variant" column of the CSV files for each configuration.
VARIANTS: dict[str, dict[str, str]] = {
    "mmqa_q2a": {
        NEITHER: "no_verify",
        VERIFY_ONLY: "default",
        SIGLIP_ONLY: "siglip_no_verify",
        BOTH: "siglip_auto",
    },
    "mmqa_q7": {
        NEITHER: "no_verify_no_europe",
        VERIFY_ONLY: "no_europe",
        SIGLIP_ONLY: "siglip_no_verify_no_europe",
        BOTH: "siglip_auto_no_europe",
    },
}

#: (what changes, configuration before, configuration after)
CHANGES: list[tuple[str, str, str]] = [
    ("add SigLIP (verify off)", NEITHER, SIGLIP_ONLY),
    ("add SigLIP (verify on)", VERIFY_ONLY, BOTH),
    ("add verify (SigLIP off)", NEITHER, VERIFY_ONLY),
    ("add verify (SigLIP on)", SIGLIP_ONLY, BOTH),
    ("add both", NEITHER, BOTH),
]

#: First printed table, CSV column -> (heading, width, number format).
VALUE_COLUMNS: dict[str, tuple[str, int, str]] = {
    "seconds": ("time s", 8, ".0f"),
    "cost_usd": ("cost USD", 10, ".4f"),
    "calls": ("calls", 7, ".0f"),
    "precision": ("precision", 11, ".2f"),
    "recall": ("recall", 8, ".2f"),
    "f1": ("F1", 6, ".2f"),
}
#: Second printed table, CSV column -> (heading, width, word for up, word for down).
CHANGE_COLUMNS: dict[str, tuple[str, int, str, str]] = {
    "seconds": ("time", 16, "slower", "faster"),
    "cost_usd": ("cost", 22, "more expensive", "cheaper"),
    "calls": ("calls", 15, "more", "fewer"),
    "precision": ("precision", 17, "higher", "lower"),
    "recall": ("recall", 16, "higher", "lower"),
    "f1": ("F1", 15, "higher", "lower"),
}

#: The runs of each configuration of one query.
Results = dict[str, pd.DataFrame]


@dataclass(frozen=True)
class Metric:
    """One column of the figures."""

    title: str
    csv_column: str
    lower_is_better: bool
    #: Turns the mean into the text of "before -> after".
    scale: float
    text: str
    #: The word for a change in the bad direction.
    worse: str

    def format(self, value: Spread) -> str:
        return self.text.format(value.mean * self.scale)


METRICS: list[Metric] = [
    Metric("Speed-up (times faster)", "seconds", True, 1.0, "{:.0f} s", "slower"),
    Metric(
        "Cost saving (times cheaper)", "cost_usd", True, 100.0, "{:.3g}¢", "more expensive"
    ),
    Metric("Precision gain (times higher)", "precision", False, 1.0, "{:.2f}", "lower"),
]


@dataclass(frozen=True)
class QueryRow:
    """One handout query of the second figure."""

    title: str
    query: str
    #: (label, variant) of the runs; "after" is None when nothing else was measured.
    before: tuple[str, str]
    after: tuple[str, str] | None = None


ALL_QUERIES: list[QueryRow] = [
    QueryRow("Movie Q1", "movie_q1", ("verify_on", "default")),
    QueryRow(
        "Movie Q3\n'overall verdict' wording",
        "movie_q3",
        ("verify_on", "clearly_positive"),
        ("verify_on", "overall_verdict"),
    ),
    QueryRow("E-Commerce Q1", "ecomm_q1", ("verify_on", "default")),
    QueryRow("E-Commerce Q3", "ecomm_q3", ("verify_on", "default")),
    QueryRow(
        "MMQA Q1\nengine Join (other session)",
        "mmqa_q1",
        ("", "default"),
        ("", "reljoin"),
    ),
    QueryRow(
        "MMQA Q2a\n+ SigLIP + verify",
        "mmqa_q2a",
        ("ablation", "no_verify"),
        ("ablation", "siglip_auto"),
    ),
    QueryRow(
        "MMQA Q7\n+ SigLIP + verify",
        "mmqa_q7",
        ("ablation", "no_verify_no_europe"),
        ("ablation", "siglip_auto_no_europe"),
    ),
    QueryRow(
        "Animals Q1\n+ SigLIP top 20 (experiment)",
        "animals_q1",
        ("prefilter-check", "default"),
        ("prefilter-check", "siglip_k20"),
    ),
    QueryRow("Animals Q10", "animals_q10", ("verify_on", "default")),
]


def tagged_runs(query: str, tag: tuple[str, str]) -> pd.DataFrame:
    """The runs of one query with this (label, variant); an unlabelled run has label ""."""
    table: pd.DataFrame = pd.read_csv(RUNS_DIR / f"{query}.csv")
    label: pd.Series = column(table, "label").fillna("")
    keep: pd.Series = (label == tag[0]) & (column(table, "variant") == tag[1])
    return rows_where(table, keep)


def load(query: str, label: str) -> Results:
    """The configurations of one query that have runs with this label."""
    results: Results = {}
    for config, variant in VARIANTS[query].items():
        runs: pd.DataFrame = tagged_runs(query, (label, variant))
        if not runs.empty:
            results[config] = runs.assign(f1=f1_per_run(runs))
    return results


def measured_changes(results: Results) -> list[tuple[str, pd.DataFrame, pd.DataFrame]]:
    """The changes for which both configurations have runs."""
    return [
        (change, results[old], results[new])
        for change, old, new in CHANGES
        if old in results and new in results
    ]


def overlap(before: Spread, after: Spread) -> bool:
    """Whether the value ranges of two configurations overlap (not about run times)."""
    return before.low <= after.high and after.low <= before.high


def factor(before: Spread, after: Spread, up: str, down: str) -> str:
    """'2.1x faster' style text for the change of one mean.

    The mark '?' means that the value ranges (lowest to highest run) of the two
    configurations overlap, so three runs are not enough to call the difference real.
    """
    mark: str = " ?" if overlap(before, after) else ""
    if before.mean == 0 or after.mean == 0:
        return f"{before.mean:.2f} -> {after.mean:.2f}{mark}"
    ratio: float = after.mean / before.mean
    if round(ratio, 1) == 1.0:
        return "same"
    if ratio > 1:
        return f"{ratio:.1f}x {up}{mark}"
    return f"{1 / ratio:.1f}x {down}{mark}"


def report(query: str, label: str, results: Results) -> None:
    print(f"\n=== {query} (label {label}, means over the runs)")
    if not results:
        print("no runs with this label")
        return

    line: str = f"{'configuration':<24}{'runs':>5}"
    for heading, width, _ in VALUE_COLUMNS.values():
        line += f"{heading:>{width}}"
    print(line)
    for config, runs in results.items():
        line = f"{config:<24}{len(runs):>5}"
        for name, (_, width, number_format) in VALUE_COLUMNS.items():
            line += f"{format(column(runs, name).mean(), number_format):>{width}}"
        print(line)

    line = f"\n{'change':<25}"
    for heading, width, _, _ in CHANGE_COLUMNS.values():
        line += f"{heading:<{width}}"
    print(line)
    for change, before, after in measured_changes(results):
        line = f"{change:<25}"
        for name, (_, width, up, down) in CHANGE_COLUMNS.items():
            old: Spread = spread(column(before, name))
            new: Spread = spread(column(after, name))
            line += f"{factor(old, new, up, down):<{width}}"
        print(line)


def draw_bar(
    axes: Axes, row: int, metric: Metric, before_runs: pd.DataFrame, after_runs: pd.DataFrame
) -> None:
    """One change of one number as a bar: above 1 is better, below 1 is worse."""
    before: Spread = spread(column(before_runs, metric.csv_column))
    after: Spread = spread(column(after_runs, metric.csv_column))
    gain: float = (
        before.mean / after.mean
        if metric.lower_is_better
        else after.mean / before.mean
    )
    colour: str = BASELINE_COLOUR if overlap(before, after) else PLAN_COLOUR
    axes.barh(row, gain, height=0.62, color=colour)
    label: str = f"{gain:.1f}×"
    if round(gain, 1) == 1.0:
        label = "same"
    elif gain < 1:
        label = f"{1 / gain:.1f}× {metric.worse}"
    write_beside(
        axes,
        f"{label}  ({metric.format(before)} → {metric.format(after)})",
        max(gain, 1.0),  # never on top of the dashed line
        row,
        fontsize=9,
        color=TEXT,
    )


def style_panel(axes: Axes, names: list[str]) -> None:
    """The 1x line, one tick label per row (the first on top) and a quiet frame."""
    axes.axvline(1.0, color=TEXT, linewidth=1, linestyle=(0, (3, 3)))
    axes.set_yticks(range(len(names)), names)
    axes.set_ylim(len(names) - 0.4, -0.6)
    axes.tick_params(length=0, labelcolor=TEXT, labelsize=10)
    axes.xaxis.grid(True, color=GRID)
    axes.set_axisbelow(True)
    hide_spines(axes, "top", "right", "bottom")


def finish(figure: Figure, note: str, name: str) -> None:
    """Add the colour legend and the footnote, then write the file."""
    apart: str = "value ranges of the two configurations are apart"
    unclear: str = "value ranges overlap: not a clear difference"
    figure.legend(
        handles=[
            Patch(color=PLAN_COLOUR, label=apart),
            Patch(color=BASELINE_COLOUR, label=unclear),
        ],
        loc="outside upper left",
        ncols=2,
        frameon=False,
    )
    figure.supxlabel(
        f"Dashed line = 1× (no change); a bar that stops before it is worse. {note}",
        fontsize=9,
        color=MUTED,
    )
    save(figure, name, dpi=170)


def draw_joins(results_by_query: dict[str, Results], name: str) -> None:
    """One row per query, one column per metric; a column shares its x scale."""
    figure, grid = plt.subplots(
        len(results_by_query),
        len(METRICS),
        figsize=(16, 3.0 * len(results_by_query) + 1.2),
        sharex="col",
        sharey="row",
        squeeze=False,
        layout="constrained",
    )
    for panels, (query, results) in zip(grid, results_by_query.items(), strict=True):
        changes = measured_changes(results)
        for axes, metric in zip(panels, METRICS, strict=True):
            for row, (_, before, after) in enumerate(changes):
                draw_bar(axes, row, metric, before, after)
            style_panel(axes, [change for change, _, _ in changes])
        recalls: list[str] = sorted(
            {f"{column(runs, 'recall').mean():.2f}" for runs in results.values()}
        )
        panels[0].set_ylabel(
            f"{query}\nrecall {' / '.join(recalls)}", color=TEXT, fontsize=11
        )
    for metric, panels in zip(METRICS, grid.T, strict=True):
        panels[0].set_title(metric.title, loc="left", color=TEXT, fontweight="bold")
        # Room on the right for the labels of the longest bar.
        panels[0].set_xlim(0, max(axes.dataLim.x1 for axes in panels) * 1.65)
    finish(figure, "In brackets: mean before → after.", name)


def draw_query(axes: Axes, row: int, metric: Metric, query: QueryRow) -> None:
    """The bar of one query, or its single value when there is nothing to compare."""
    before: pd.DataFrame = tagged_runs(query.query, query.before)
    text: str = "not applicable"  # no precision: ARI, or a single answer
    if metric.csv_column in before.columns:
        if query.after is not None:
            draw_bar(axes, row, metric, before, tagged_runs(query.query, query.after))
            return
        value: Spread = spread(column(before, metric.csv_column))
        text = f"only one configuration: {metric.format(value)}"
    write_beside(
        axes,
        text,
        0,
        row,
        fontsize=9,
        fontstyle="italic",
        color=MUTED,
        # Cover the grid and the 1x line behind the text.
        bbox={"facecolor": "white", "edgecolor": "none", "pad": 1},
    )


def draw_all_queries() -> None:
    """One row per handout query, one column per metric."""
    figure, grid = plt.subplots(
        1,
        len(METRICS),
        figsize=(16, 0.75 * len(ALL_QUERIES) + 1.4),
        sharey=True,
        layout="constrained",
    )
    for axes, metric in zip(grid, METRICS, strict=True):
        for row, query in enumerate(ALL_QUERIES):
            draw_query(axes, row, metric, query)
        style_panel(axes, [query.title for query in ALL_QUERIES])
        axes.set_title(metric.title, loc="left", color=TEXT, fontweight="bold")
        # Room on the right for the labels of the longest bar.
        axes.set_xlim(0, max(axes.dataLim.x1, 2.0) * 1.65)
    finish(
        figure,
        "Only the image joins and Animals Q1 have an optimisation switched on and off.",
        "all_queries_factors.png",
    )


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--label", default="ablation", help="the label of the runs to compare"
    )
    label: str = parser.parse_args().label
    found: dict[str, Results] = {}
    for query in VARIANTS:
        results: Results = load(query, label)
        report(query, label, results)
        if results:
            found[query] = results
    print("\n'?' = the value ranges of the two configurations overlap: not a clear difference.")

    if found:
        suffix: str = "" if label == "ablation" else f"_{label}"
        draw_joins(found, f"config_factors{suffix}.png")
    draw_all_queries()


if __name__ == "__main__":
    main()
