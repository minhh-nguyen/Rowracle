"""QueryBenchmark.run() runs the steps in order and prints the metrics line."""

from pathlib import Path

import duckdb
import pandas as pd
import pytest

from aidm_semantic_query import benchmark as benchmark_module
from aidm_semantic_query.benchmark import (
    QueryBenchmark,
    connect_with_tables,
    precision_recall,
    relative_error,
)
from aidm_semantic_query.config import Config
from aidm_semantic_query.llm.client import LLMClient
from aidm_semantic_query.plan.operators import Project, SemFilter, TableScan
from aidm_semantic_query.utils import how_to_use_api_proxy as proxy
from tests.support.fake_clients import FakeClient


class TinyBenchmark(QueryBenchmark[pd.DataFrame, tuple[float, float]]):
    """Keep the rows the fake model accepts and compare them with the ids 1 and 2."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fake: FakeClient = FakeClient()

    def make_client(self, config: Config) -> LLMClient:
        self.calls.append("make_client")
        return self.fake

    def load_data(self) -> pd.DataFrame:
        self.calls.append("load_data")
        return pd.DataFrame({"id": [1, 2, 3], "text": ["a", "b", "c"]})

    def run_plan(self, data: pd.DataFrame, client: LLMClient) -> pd.DataFrame:
        self.calls.append("run_plan")
        connection: duckdb.DuckDBPyConnection = connect_with_tables({"t": data})
        scan = TableScan(connection=connection, table="t", columns=("id", "text"))
        kept = SemFilter(instruction="Is it good? {text}", child=scan, client=client)
        return pd.DataFrame(data=Project(columns=("id",), child=kept), columns=["id"])

    def evaluate(self, result: pd.DataFrame, data: pd.DataFrame) -> tuple[float, float]:
        self.calls.append("evaluate")
        return precision_recall(set(result["id"]), {1, 2})

    def format_metrics(self, metrics: tuple[float, float]) -> str:
        precision, recall = metrics
        return f"precision={precision:.2f} recall={recall:.2f}"


def test_run_calls_steps_in_order_and_prints_metrics(
    capsys: pytest.CaptureFixture[str],
) -> None:
    benchmark: TinyBenchmark = TinyBenchmark()

    benchmark.run()

    assert benchmark.calls == ["make_client", "load_data", "run_plan", "evaluate"]
    output: str = capsys.readouterr().out
    # FakeClient answers True for every row, so all 3 rows are kept: 2 of 3 correct.
    assert "precision=0.67 recall=1.00" in output
    assert "time=" in output
    assert "calls=3" in output


def test_every_benchmark_prints_the_query_time(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """There is no switch to hide the latency: the footer always shows it."""
    benchmark: TinyBenchmark = TinyBenchmark()

    benchmark.run()

    assert not hasattr(benchmark, "show_time")
    assert "time=" in capsys.readouterr().out


def test_named_benchmark_appends_one_row_per_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(benchmark_module, "RUNS_DIR", tmp_path)
    benchmark: TinyBenchmark = TinyBenchmark()
    benchmark.name = "tiny"

    benchmark.run()
    benchmark.run()

    runs: pd.DataFrame = pd.read_csv(tmp_path / "tiny.csv")
    assert len(runs) == 2
    # The fake client sends nothing, so no request is new.
    assert runs["new_requests"].tolist() == [0, 0]
    assert runs["variant"].tolist() == ["default", "default"]
    assert runs["rows"].tolist() == [3, 3]
    assert all(memory_gb > 0 for memory_gb in runs["memory_gb"].tolist())


def test_unnamed_benchmark_writes_no_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(benchmark_module, "RUNS_DIR", tmp_path)

    TinyBenchmark().run()

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("use_cache", [False, True])
def test_run_uses_an_empty_cache_unless_asked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, use_cache: bool
) -> None:
    monkeypatch.setattr(proxy, "CACHE_PATH", tmp_path)
    (tmp_path / "old_answer.json").write_text("{}")
    if use_cache:
        monkeypatch.setenv("USE_CACHE", "1")
    else:
        monkeypatch.delenv("USE_CACHE", raising=False)
    seen: list[Path] = []

    class Spy(TinyBenchmark):
        def run_plan(self, data: pd.DataFrame, client: LLMClient) -> pd.DataFrame:
            seen.append(proxy.CACHE_PATH)
            return super().run_plan(data, client)

    Spy().run()

    assert (seen[0] == tmp_path) is use_cache
    # The project cache is restored and nothing in it was deleted.
    assert proxy.CACHE_PATH == tmp_path
    assert (tmp_path / "old_answer.json").exists()


def test_relative_error_and_precision_recall() -> None:
    assert relative_error(8, 10) == pytest.approx(0.2)
    assert relative_error(0, 0) == 0.0
    assert relative_error(3, 0) == float("inf")
    assert precision_recall({1, 2, 3}, {1, 2}) == (pytest.approx(2 / 3), 1.0)
    assert precision_recall(set[int](), {1}) == (0.0, 0.0)
