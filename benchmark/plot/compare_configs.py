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
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Patch

from aidm_semantic_query.benchmark import RUNS_DIR
from benchmark.plot.plot_runs import (
    BASELINE_COLOUR,
    GRID,
    MUTED,
    PLAN_COLOUR,
    TEXT,
    Spread,
    column,
    f1_per_run,
    rows_where,
    spread,
)


@dataclass(frozen=True)
class Config:
    siglip: bool
    verify: bool

    @property
    def name(self) -> str:
        siglip: str = "on" if self.siglip else "off"
        verify: str = "on" if self.verify else "off"
        return f"SigLIP {siglip}, verify {verify}"


@dataclass(frozen=True)
class Result:
    """One configuration of one query over its runs."""

    runs: int
    seconds: Spread
    cost: Spread
    calls: Spread
    precision: Spread
    recall: Spread
    f1: Spread


NEITHER: Config = Config(siglip=False, verify=False)
VERIFY_ONLY: Config = Config(siglip=False, verify=True)
SIGLIP_ONLY: Config = Config(siglip=True, verify=False)
BOTH: Config = Config(siglip=True, verify=True)

#: The "variant" column of the CSV files for each configuration.
VARIANTS: dict[str, dict[Config, str]] = {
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
CHANGES: list[tuple[str, Config, Config]] = [
    ("add SigLIP (verify off)", NEITHER, SIGLIP_ONLY),
    ("add SigLIP (verify on)", VERIFY_ONLY, BOTH),
    ("add verify (SigLIP off)", NEITHER, VERIFY_ONLY),
    ("add verify (SigLIP on)", SIGLIP_ONLY, BOTH),
    ("add both", NEITHER, BOTH),
]


def load(query: str, label: str) -> dict[Config, Result]:
    """The configurations of one query that have runs with this label."""
    table: pd.DataFrame = pd.read_csv(RUNS_DIR / f"{query}.csv")
    tagged: pd.DataFrame = rows_where(table, column(table, "label") == label)
    results: dict[Config, Result] = {}
    for config, variant in VARIANTS[query].items():
        runs: pd.DataFrame = rows_where(tagged, column(tagged, "variant") == variant)
        if runs.empty:
            continue
        results[config] = Result(
            runs=len(runs),
            seconds=spread(column(runs, "seconds")),
            cost=spread(column(runs, "cost_usd")),
            calls=spread(column(runs, "calls")),
            precision=spread(column(runs, "precision")),
            recall=spread(column(runs, "recall")),
            f1=spread(f1_per_run(runs)),
        )
    return results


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


def report(query: str, label: str, results: dict[Config, Result]) -> None:
    print(f"\n=== {query} (label {label}, means over the runs)")
    if not results:
        print("no runs with this label")
        return

    print(
        f"{'configuration':<24}{'runs':>5}{'time s':>8}{'cost USD':>10}{'calls':>7}"
        f"{'precision':>11}{'recall':>8}{'F1':>6}"
    )
    for config, result in results.items():
        print(
            f"{config.name:<24}{result.runs:>5}{result.seconds.mean:>8.0f}"
            f"{result.cost.mean:>10.4f}{result.calls.mean:>7.0f}"
            f"{result.precision.mean:>11.2f}{result.recall.mean:>8.2f}"
            f"{result.f1.mean:>6.2f}"
        )

    print(
        f"\n{'change':<25}{'time':<16}{'cost':<22}{'calls':<15}"
        f"{'precision':<17}{'recall':<16}{'F1':<15}"
    )
    for change, old, new in CHANGES:
        if old not in results or new not in results:
            continue
        before: Result = results[old]
        after: Result = results[new]
        print(
            f"{change:<25}"
            f"{factor(before.seconds, after.seconds, 'slower', 'faster'):<16}"
            f"{factor(before.cost, after.cost, 'more expensive', 'cheaper'):<22}"
            f"{factor(before.calls, after.calls, 'more', 'fewer'):<15}"
            f"{factor(before.precision, after.precision, 'higher', 'lower'):<17}"
            f"{factor(before.recall, after.recall, 'higher', 'lower'):<16}"
            f"{factor(before.f1, after.f1, 'higher', 'lower'):<15}"
        )


@dataclass(frozen=True)
class Metric:
    """One column of the figure."""

    title: str
    #: The attribute of Result it reads.
    name: str
    lower_is_better: bool
    #: Turns the mean into the text of "before -> after".
    scale: float
    text: str
    #: The word for a change in the bad direction.
    worse: str
    #: The column of the CSV files.
    csv_column: str


METRICS: list[Metric] = [
    Metric(
        title="Speed-up (times faster)",
        name="seconds",
        lower_is_better=True,
        scale=1.0,
        text="{:.0f} s",
        worse="slower",
        csv_column="seconds",
    ),
    Metric(
        title="Cost saving (times cheaper)",
        name="cost",
        lower_is_better=True,
        scale=100.0,
        text="{:.3g}¢",
        worse="more expensive",
        csv_column="cost_usd",
    ),
    Metric(
        title="Precision gain (times higher)",
        name="precision",
        lower_is_better=False,
        scale=1.0,
        text="{:.2f}",
        worse="lower",
        csv_column="precision",
    ),
]


def draw_bar(
    axes: Axes, row: int, metric: Metric, before: Spread, after: Spread
) -> None:
    """One change of one number as a bar: above 1 is better, below 1 is worse."""
    gain: float = (
        before.mean / after.mean
        if metric.lower_is_better
        else after.mean / before.mean
    )
    colour: str = BASELINE_COLOUR if overlap(before, after) else PLAN_COLOUR
    axes.barh(row, gain, height=0.62, color=colour)
    values: str = " → ".join(
        metric.text.format(value.mean * metric.scale) for value in (before, after)
    )
    label: str = f"{gain:.1f}×"
    if round(gain, 1) == 1.0:
        label = "same"
    elif gain < 1:
        label = f"{1 / gain:.1f}× {metric.worse}"
    axes.annotate(
        f"{label}  ({values})",
        (max(gain, 1.0), row),  # never on top of the dashed line
        xytext=(5, 0),
        textcoords="offset points",
        va="center",
        fontsize=9,
        color=TEXT,
    )


def draw_panel(axes: Axes, metric: Metric, results: dict[Config, Result]) -> None:
    """One bar per change: above 1 is better, below 1 is worse."""
    changes: list[tuple[str, Config, Config]] = [
        item for item in CHANGES if item[1] in results and item[2] in results
    ]
    for row, (_, old, new) in enumerate(changes):
        draw_bar(
            axes,
            row,
            metric,
            getattr(results[old], metric.name),
            getattr(results[new], metric.name),
        )
    style_panel(axes, [change for change, _, _ in changes])


def style_panel(axes: Axes, names: list[str]) -> None:
    """The 1x line, one tick label per row (the first on top) and a quiet frame."""
    axes.axvline(1.0, color=TEXT, linewidth=1, linestyle=(0, (3, 3)))
    axes.set_yticks(range(len(names)), names)
    axes.set_ylim(len(names) - 0.4, -0.6)
    axes.tick_params(length=0, labelcolor=TEXT, labelsize=10)
    axes.xaxis.grid(True, color=GRID)
    axes.set_axisbelow(True)
    for side in ("top", "right", "bottom"):
        axes.spines[side].set_visible(False)


def add_legend(figure: Figure) -> None:
    figure.legend(
        handles=[
            Patch(
                color=PLAN_COLOUR,
                label="value ranges of the two configurations are apart",
            ),
            Patch(
                color=BASELINE_COLOUR,
                label="value ranges overlap: not a clear difference",
            ),
        ],
        loc="outside upper left",
        ncols=2,
        frameon=False,
    )


def draw(results_by_query: dict[str, dict[Config, Result]], target: Path) -> None:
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
    for row, (query, results) in enumerate(results_by_query.items()):
        for col, metric in enumerate(METRICS):
            axes: Axes = grid[row][col]
            draw_panel(axes, metric, results)
            if row == 0:
                axes.set_title(metric.title, loc="left", color=TEXT, fontweight="bold")
        recalls: list[str] = sorted(
            {f"{result.recall.mean:.2f}" for result in results.values()}
        )
        grid[row][0].set_ylabel(
            f"{query}\nrecall {' / '.join(recalls)}", color=TEXT, fontsize=11
        )
    # A column shares its x scale; leave room on the right for the labels.
    for col in range(len(METRICS)):
        longest: float = max(grid[row][col].dataLim.x1 for row in range(len(grid)))
        grid[-1][col].set_xlim(0, longest * 1.65)

    add_legend(figure)
    figure.supxlabel(
        "Dashed line = 1× (no change); a bar that stops before it is worse. "
        "In brackets: mean before → after.",
        fontsize=9,
        color=MUTED,
    )
    figure.savefig(target, dpi=170)
    plt.close(figure)
    print(f"wrote {target}")


@dataclass(frozen=True)
class QueryRow:
    """One handout query of the second figure."""

    title: str
    query: str
    #: (label, variant) of the runs; "after" is None when nothing else was measured.
    before: tuple[str, str]
    after: tuple[str, str] | None


ALL_QUERIES: list[QueryRow] = [
    QueryRow("Movie Q1", "movie_q1", ("verify_on", "default"), None),
    QueryRow(
        "Movie Q3\n'overall verdict' wording",
        "movie_q3",
        ("verify_on", "clearly_positive"),
        ("verify_on", "overall_verdict"),
    ),
    QueryRow("E-Commerce Q1", "ecomm_q1", ("verify_on", "default"), None),
    QueryRow("E-Commerce Q3", "ecomm_q3", ("verify_on", "default"), None),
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
    QueryRow("Animals Q10", "animals_q10", ("verify_on", "default"), None),
]


def tagged_runs(query: str, tag: tuple[str, str]) -> pd.DataFrame:
    """The runs of one query with this (label, variant)."""
    table: pd.DataFrame = pd.read_csv(RUNS_DIR / f"{query}.csv")
    label: pd.Series = column(table, "label").fillna("")
    keep: pd.Series = (label == tag[0]) & (column(table, "variant") == tag[1])
    return rows_where(table, keep)


def draw_query(axes: Axes, row: int, metric: Metric, query: QueryRow) -> None:
    """The bar of one query, or its single value when there is nothing to compare."""
    before: pd.DataFrame = tagged_runs(query.query, query.before)
    text: str = "not applicable"  # no precision: ARI, or a single answer
    if metric.csv_column in before.columns:
        old: Spread = spread(column(before, metric.csv_column))
        if query.after is not None:
            after: pd.DataFrame = tagged_runs(query.query, query.after)
            new: Spread = spread(column(after, metric.csv_column))
            draw_bar(axes, row, metric, old, new)
            return
        text = f"only one configuration: {metric.text.format(old.mean * metric.scale)}"
    axes.annotate(
        text,
        (0, row),
        xytext=(5, 0),
        textcoords="offset points",
        va="center",
        fontsize=9,
        fontstyle="italic",
        color=MUTED,
        # Cover the grid and the 1x line behind the text.
        bbox={"facecolor": "white", "edgecolor": "none", "pad": 1},
    )


def draw_all_queries(target: Path) -> None:
    """One row per handout query, one column per metric."""
    figure, grid = plt.subplots(
        1,
        len(METRICS),
        figsize=(16, 0.75 * len(ALL_QUERIES) + 1.4),
        sharey=True,
        squeeze=False,
        layout="constrained",
    )
    for col, metric in enumerate(METRICS):
        axes: Axes = grid[0][col]
        for row, query in enumerate(ALL_QUERIES):
            draw_query(axes, row, metric, query)
        style_panel(axes, [query.title for query in ALL_QUERIES])
        axes.set_title(metric.title, loc="left", color=TEXT, fontweight="bold")
        # Room on the right for the labels of the longest bar.
        axes.set_xlim(0, max(axes.dataLim.x1, 2.0) * 1.65)
    add_legend(figure)
    figure.supxlabel(
        "Dashed line = 1× (no change); a bar that stops before it is worse. "
        "Only the image joins and Animals Q1 have an optimisation switched on and off.",
        fontsize=9,
        color=MUTED,
    )
    figure.savefig(target, dpi=170)
    plt.close(figure)
    print(f"wrote {target}")


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--label", default="ablation", help="the label of the runs to compare"
    )
    label: str = parser.parse_args().label
    results_by_query: dict[str, dict[Config, Result]] = {
        query: load(query, label) for query in VARIANTS
    }
    for query, results in results_by_query.items():
        report(query, label, results)
    print("\n'?' = the value ranges of the two configurations overlap: not a clear difference.")

    found: dict[str, dict[Config, Result]] = {
        query: results for query, results in results_by_query.items() if results
    }
    if found:
        suffix: str = "" if label == "ablation" else f"_{label}"
        draw(found, Path(__file__).parent / f"config_factors{suffix}.png")
    draw_all_queries(Path(__file__).parent / "all_queries_factors.png")


if __name__ == "__main__":
    main()
