"""The ``SemMap`` node on top of a scan and below ``Limit``."""

import pandas as pd

from aidm_semantic_query.plan.operators import Limit, SemMap
from tests.support.fake_clients import DoublingClient
from tests.support.people import scan_people

INSTRUCTION: str = "Double the id {id}"
OUTPUT_COLUMNS: dict[str, str] = {"test_column": "double the id column"}


def test_map() -> None:
    client: DoublingClient = DoublingClient()
    mapped: SemMap = SemMap(
        instruction=INSTRUCTION,
        child=scan_people(where="id < 5"),
        client=client,
        output_columns=OUTPUT_COLUMNS,
    )
    result: pd.DataFrame = pd.DataFrame(
        data=mapped, columns=["id", "name", "test_column"]
    )
    assert len(result) == 4
    assert result["test_column"].tolist() == [2, 4, 6, 8]


def test_limit_stops_sem_map_early() -> None:
    client: DoublingClient = DoublingClient()
    mapped: SemMap = SemMap(
        instruction=INSTRUCTION,
        child=[{"id": identifier} for identifier in range(100)],
        client=client,
        output_columns=OUTPUT_COLUMNS,
    )
    assert len(list(Limit(num_rows=2, child=mapped))) == 2
    # Parallel requests are sent ahead: the window of 20 plus one, never all 100 rows.
    assert client.stats.calls == 21
