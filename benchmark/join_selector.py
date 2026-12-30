"""Let an LLM choose the join settings, and score its choice by lookup.

For each join of ``join_grid.py`` or ``join_unseen.py`` one request shows the model what
the engine would send: statistics of the join and a small random sample, never the true
pairs. The answer is a strategy, a SigLIP ``top_k`` and whether to verify. The quality and
cost of that setting are read from the measured CSV of these joins, so no join runs again.
Every repeat draws another sample. This script sends prompt v3; the rows of v1 and v2 in
the CSV were produced by the script of commit 214038f.

Run (needs VPN, spends budget):
    uv run --env-file .env python -m benchmark.join_selector --joins unseen
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pandas as pd
from benchmark.join_grid import JoinCase, list_price
from rowracle.plan.join_selector import (
    EFFORT,
    FORMAT_REMINDER,
    JoinSettings,
    _parse_settings,
    selector_messages,
)

from benchmark import join_grid, join_unseen
from rowracle.benchmark import RUNS_DIR, append_run
from rowracle.config import Config, load_config, setup_logging
from rowracle.llm.client import LLMClient, Message
from rowracle.sem_ops.common import complete_with_retry
from rowracle.sem_ops.sem_join import JoinStrategy
from rowracle.types import Model

SELECTOR_CSV: Path = RUNS_DIR / "join_selector.csv"
MODEL: Model = Model.LUNA
REPEATS: int = 5
PROMPT_VERSION: str = "v3"

#: Used when no answer is usable: the best single setting of the grid.
FALLBACK: JoinSettings = JoinSettings(
    JoinStrategy.CLASSIFY, None, True, reason="fallback"
)


def case_messages(case: JoinCase, seed: int) -> list[Message]:
    """Return the request that the engine would send for this join."""
    messages: list[Message] | None = selector_messages(
        case.left, case.images, case.condition, seed
    )
    if messages is None:
        raise ValueError(f"{case.name} is not a text x image join")
    return messages


def choose(messages: list[Message], client: LLMClient) -> JoinSettings:
    """Ask the model for the settings of one join."""
    choice: JoinSettings | None = complete_with_retry(
        client,
        messages,
        _parse_settings,
        FORMAT_REMINDER,
        "selector",
        reasoning_effort=EFFORT,
    )
    return FALLBACK if choice is None else choice


def look_up(grid: pd.DataFrame, join: str, choice: JoinSettings) -> pd.Series:
    """Return the measured scores of a setting, as the mean of its runs."""
    rows: pd.DataFrame = grid.loc[
        (grid["join"] == join)
        & (grid["strategy"] == choice.strategy.value)
        & (grid["top_k"] == ("off" if choice.top_k is None else str(choice.top_k)))
        & (grid["verify"] == float(choice.verify))
    ]
    if rows.empty:
        raise LookupError(f"no grid row for {join} and {choice}")
    return rows[["precision", "recall", "f1", "cost_usd"]].mean()


def run_choice(
    case: JoinCase,
    seed: int,
    messages: list[Message],
    grid: pd.DataFrame,
    client: LLMClient,
) -> dict[str, object]:
    """Ask once and return the CSV row; ``client`` must be new, its cost is recorded."""
    choice: JoinSettings = choose(messages, client)
    measured: pd.Series = look_up(grid, case.name, choice)
    return {
        "prompt": PROMPT_VERSION,
        "join": case.name,
        "sample_seed": seed,
        "model": client.model,
        "effort": EFFORT.value,
        "strategy": choice.strategy.value,
        "top_k": "off" if choice.top_k is None else choice.top_k,
        "verify": choice.verify,
        "fallback": choice is FALLBACK,
        "label_kind": choice.label_kind,
        "matches_per_label": choice.matches_per_label,
        "precision": measured["precision"],
        "recall": measured["recall"],
        "f1": measured["f1"],
        "join_cost_usd": measured["cost_usd"],
        "selector_cost_usd": round(list_price(client.stats, client.model), 6),
        "selector_calls": client.stats.calls,
        "reason": choice.reason,
    }


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--joins", choices=("grid", "unseen"), required=True)
    arguments: argparse.Namespace = parser.parse_args()
    is_unseen: bool = arguments.joins == "unseen"
    cases: list[JoinCase] = (
        join_unseen.load_unseen_cases() if is_unseen else join_grid.load_cases()
    )
    grid_csv: Path = join_unseen.RESULTS_CSV if is_unseen else join_grid.RESULTS_CSV
    config: Config = replace(load_config(), model=MODEL)
    setup_logging(config)
    grid: pd.DataFrame = pd.read_csv(grid_csv, dtype={"top_k": str})
    # Built one by one, so the local model never runs in several threads at once.
    tasks: list[tuple[JoinCase, int, list[Message]]] = [
        (case, seed, case_messages(case, seed))
        for case in cases
        for seed in range(REPEATS)
    ]
    with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
        rows: list[dict[str, object]] = list(
            pool.map(
                lambda task: run_choice(
                    task[0], task[1], task[2], grid, LLMClient(config)
                ),
                tasks,
            )
        )
    for row in rows:
        append_run(row, SELECTOR_CSV)
        print(row, flush=True)


if __name__ == "__main__":
    main()
