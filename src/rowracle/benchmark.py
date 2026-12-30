"""Base class for the SemBench query scripts: one fixed run order, per-query steps.

Every script under ``benchmark/`` does the same thing: load data, run a plan on a
DuckDB connection, score the result against the gold answer, time the plan and
print the numbers. ``QueryBenchmark.run()`` owns that order (template method),
a subclass only supplies the query-specific steps.
"""

import os
import resource
import sys
import tempfile
import time
from abc import ABC, abstractmethod
from collections.abc import Collection, Iterator, Mapping, Sized
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

from rowracle.config import (
    PROJECT_ROOT,
    Config,
    load_config,
    setup_logging,
)
from rowracle.llm.client import LLMClient
from rowracle.utils import how_to_use_api_proxy as proxy

#: One CSV per benchmark; every run appends one row. Charts: benchmark/plot/plot_runs.py
RUNS_DIR: Path = PROJECT_ROOT / "benchmark" / "csv"


def optimize_joins() -> bool:
    """On by default; OPTIMIZE_JOINS=0 measures the fixed AUTO join settings instead."""
    return os.environ.get("OPTIMIZE_JOINS") != "0"


def count_cached_responses() -> int:
    """Number of responses in the API cache; its growth is the requests really sent."""
    return sum(1 for _ in proxy.CACHE_PATH.glob("*.json"))


@contextmanager
def benchmark_cache() -> Iterator[None]:
    """Give one run an empty API cache, so its time and cost are real.

    The project cache is left untouched. Set USE_CACHE=1 to read it instead,
    for example while debugging the evaluation without spending budget.
    """
    if os.environ.get("USE_CACHE") == "1":
        yield
        return
    project_cache: Path = proxy.CACHE_PATH
    with tempfile.TemporaryDirectory(prefix="bench_cache_") as empty_cache:
        proxy.CACHE_PATH = Path(empty_cache)
        try:
            yield
        finally:
            proxy.CACHE_PATH = project_cache


def peak_memory_gb() -> float:
    """Largest memory this process has held, including loading the data."""
    peak: int = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes, Linux reports kilobytes.
    return peak / (1024**3 if sys.platform == "darwin" else 1024**2)


def append_run(row: Mapping[str, object], path: Path) -> None:
    """Add one row to the CSV; a new column is added to the older rows as empty."""
    path.parent.mkdir(parents=True, exist_ok=True)
    runs: pd.DataFrame = pd.DataFrame([row])
    if path.exists():
        runs = pd.concat([pd.read_csv(path), runs], ignore_index=True)
    runs.to_csv(path, index=False)


def relative_error(predicted: int, gold: int) -> float:
    """SemBench's relative error for counts: |predicted - gold| / |gold|."""
    if gold != 0:
        return abs(predicted - gold) / abs(gold)
    return float("inf") if predicted != 0 else 0.0


def precision_recall[T](
    returned: Collection[T], gold: Collection[T]
) -> tuple[float, float]:
    """Precision and recall of two sets; an empty side scores 0.0, not a division error."""
    returned_set: set[T] = set(returned)
    gold_set: set[T] = set(gold)
    correct: int = len(returned_set & gold_set)
    precision: float = correct / len(returned_set) if returned_set else 0.0
    recall: float = correct / len(gold_set) if gold_set else 0.0
    return precision, recall


def connect_with_tables(
    tables: Mapping[str, pd.DataFrame],
) -> duckdb.DuckDBPyConnection:
    """Open an in-memory DuckDB connection with each DataFrame registered under its name."""
    connection: duckdb.DuckDBPyConnection = duckdb.connect()
    for name, frame in tables.items():
        connection.register(name, frame)
    return connection


class QueryBenchmark[Data, Metrics](ABC):
    """Template for one benchmark query.

    ``Data`` is what ``load_data`` returns (usually the gold-carrying DataFrame)
    and ``Metrics`` is what ``evaluate`` returns (a tuple of scores).
    """

    #: Print the plan's result DataFrame before the metrics.
    show_result: bool = True
    #: File name of the run CSV, e.g. "movie_q1". Empty: runs are not recorded.
    name: str = ""
    #: Separates plans of one query in the CSV and the charts, e.g. a prompt wording.
    variant: str = "default"

    @abstractmethod
    def load_data(self) -> Data:
        """Read the input data; this is not part of the timed section."""

    @abstractmethod
    def run_plan(self, data: Data, client: LLMClient) -> pd.DataFrame:
        """Build and execute the query plan; this is the timed section."""

    @abstractmethod
    def evaluate(self, result: pd.DataFrame, data: Data) -> Metrics:
        """Score the result against the gold answer (labels are never sent to the model)."""

    @abstractmethod
    def format_metrics(self, metrics: Metrics) -> str:
        """Render the metrics as the single line the script prints."""

    def scores(self, metrics: Metrics) -> dict[str, float]:
        """The numbers written to the CSV, e.g. {"precision": 1.0, "recall": 0.5}."""
        return {}

    def input_rows(self, data: Data) -> int:
        """Size of the query's input, the x axis of the charts."""
        return len(data) if isinstance(data, Sized) else 0

    def make_client(self, config: Config) -> LLMClient:
        """Return the client the plan uses; override to use a fake that spends no budget."""
        return LLMClient(config)

    def run(self) -> None:
        """Run the whole benchmark: config, client, data, timed plan, score, report."""
        config: Config = load_config()
        setup_logging(config)
        client: LLMClient = self.make_client(config)
        data: Data = self.load_data()

        with benchmark_cache():
            cached_before: int = count_cached_responses()
            # perf_counter is monotonic, so a clock change cannot give a negative time.
            start: float = time.perf_counter()
            result: pd.DataFrame = self.run_plan(data, client)
            elapsed_s: float = time.perf_counter() - start
            new_requests: int = count_cached_responses() - cached_before

        metrics: Metrics = self.evaluate(result, data)
        self.report(result, metrics, elapsed_s, client)
        # Recorded after the clock stopped, so writing the file adds no latency.
        if self.name:
            self.record_run(
                metrics, elapsed_s, new_requests, self.input_rows(data), client
            )

    def record_run(
        self,
        metrics: Metrics,
        elapsed_s: float,
        new_requests: int,
        rows: int,
        client: LLMClient,
    ) -> None:
        """Append this run to benchmark/csv/<name>.csv.

        ``new_requests`` below ``calls`` means answers came from the cache, so
        ``seconds`` is not a speed measurement. Set RUN_LABEL to tag an experiment.
        """
        append_run(
            {
                "time": datetime.now().isoformat(timespec="seconds"),
                "variant": self.variant,
                "label": os.environ.get("RUN_LABEL", ""),
                "model": client.model,
                "rows": rows,
                "memory_gb": round(peak_memory_gb(), 3),
                "seconds": round(elapsed_s, 2),
                "calls": client.stats.calls,
                "new_requests": new_requests,
                "prompt_tokens": client.stats.prompt_tokens,
                "completion_tokens": client.stats.completion_tokens,
                "cost_usd": round(client.stats.cost_usd, 6),
                **self.scores(metrics),
            },
            RUNS_DIR / f"{self.name}.csv",
        )

    def report(
        self,
        result: pd.DataFrame,
        metrics: Metrics,
        elapsed_s: float,
        client: LLMClient,
    ) -> None:
        """Print result, metrics and cost; override to change the order or add lines."""
        if self.show_result:
            print(result)
        print(self.format_metrics(metrics))
        self.print_footer(elapsed_s, client)

    def print_footer(self, elapsed_s: float, client: LLMClient) -> None:
        """Print how long the query took (latency) and the client's usage stats.

        Every benchmark prints the time. With USE_CACHE=1 the answers may come from
        the API cache, and that time is not a speed measurement.
        """
        print(f"time={elapsed_s:.1f}s {client.stats}")
