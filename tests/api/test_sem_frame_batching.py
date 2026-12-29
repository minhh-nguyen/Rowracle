"""``batch_size`` of ``SemFrame.sem_filter`` and ``SemFrame.sem_map``."""

import json

import pandas as pd
import pytest

from aidm_semantic_query.api.sem_frame import SemFrame
from aidm_semantic_query.sem_ops import batch as batch_module
from tests.support.fake_clients import FakeClient, ItemClient

NAMES: pd.DataFrame = pd.DataFrame({"name": ["Ann", "Bob", "Cy", "Dee", "Eve"]})


def test_sem_frame_judges_one_batch_per_request() -> None:
    client: ItemClient = ItemClient(lambda _: True)
    numbers: pd.DataFrame = pd.DataFrame({"id": range(25)})
    kept: pd.DataFrame = (
        SemFrame.from_frame(numbers, client)
        .sem_filter("Is {id} a number?", batch_size=10)
        .execute()
    )
    assert kept["id"].tolist() == list(range(25))
    assert len(client.requests) == 3


@pytest.mark.parametrize("batch_size, calls", [(1, 3), (3, 1)])
def test_values_do_not_depend_on_the_batch_size(batch_size: int, calls: int) -> None:
    """pandas would turn [1, None] into [1.0, NaN] once rows share a DataFrame."""
    client: ItemClient = ItemClient(lambda name: {"age": 7 if name == "Ann" else None})
    frame: SemFrame = SemFrame.from_frame(NAMES.head(3), client).sem_map(
        "Age of {name}?", {"age": "years"}, batch_size=batch_size
    )

    ages: list[object] = [row["age"] for row in frame.node]

    assert ages == [7, None, None]
    assert type(ages[0]) is int
    assert client.stats.calls == calls


@pytest.mark.parametrize("batch_size", [1, 5])
def test_a_plan_node_opens_no_second_thread_pool(
    batch_size: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The node's sliding window is the only pool; each call gets a single batch."""

    def fail(*_: object, **__: object) -> None:
        raise AssertionError("run_in_batches opened a pool for a single batch")

    monkeypatch.setattr(batch_module, "ThreadPoolExecutor", fail)
    client: FakeClient = FakeClient(
        "True" if batch_size == 1 else json.dumps({str(i): True for i in range(1, 6)})
    )

    kept: pd.DataFrame = (
        SemFrame.from_frame(NAMES, client)
        .sem_filter("Is {name} a name?", batch_size=batch_size)
        .execute()
    )

    assert kept["name"].tolist() == NAMES["name"].tolist()


def test_sem_frame_rejects_batch_size_below_one() -> None:
    numbers: pd.DataFrame = pd.DataFrame({"id": range(3)})
    frame: SemFrame = SemFrame.from_frame(numbers, FakeClient())
    with pytest.raises(ValueError, match="batch_size"):
        frame.sem_filter("Is {id} a number?", batch_size=0)


def test_sem_frame_map_rejects_batch_size_below_one() -> None:
    frame: SemFrame = SemFrame.from_frame(NAMES, FakeClient())
    with pytest.raises(ValueError, match="batch_size"):
        frame.sem_map("Age of {name}?", {"age": "years"}, batch_size=0)
