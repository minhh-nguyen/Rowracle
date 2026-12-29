"""sem_map and sem_classify with batch_size above 1, through the shared batch runner."""

import json
import re
from collections.abc import Callable

import pandas as pd
import pytest
import requests

from aidm_semantic_query.api.sem_frame import SemFrame
from aidm_semantic_query.llm.client import Message
from aidm_semantic_query.llm.type import ReasoningEffort
from aidm_semantic_query.sem_ops import sem_classify, sem_map
from aidm_semantic_query.sem_ops import batch as batch_module
from aidm_semantic_query.sem_ops.common import MAX_RETRIES
from tests.client.fake_client import FakeClient

PEOPLE: pd.DataFrame = pd.DataFrame({"name": ["Ann", "Bob", "Cy", "Dee", "Eve"]})


class ItemClient(FakeClient):
    """Answers a batch request with ``answer_item(name)`` for every item."""

    def __init__(self, answer_item: Callable[[str], object]) -> None:
        super().__init__()
        self.answer_item: Callable[[str], object] = answer_item

    def complete(
        self,
        messages: list[Message],
        reasoning_effort: ReasoningEffort | None = None,
    ) -> str:
        super().complete(messages, reasoning_effort)
        items: list[tuple[str, str]] = re.findall(
            r"Item (\d+):\n\[\w+\]: «(.*?)»", str(messages[1]["content"])
        )
        return json.dumps({number: self.answer_item(name) for number, name in items})


def test_map_batches_keep_row_order() -> None:
    client: ItemClient = ItemClient(lambda name: {"length": len(name)})
    mapped: pd.DataFrame = sem_map(
        PEOPLE, "Length of {name}?", client, {"length": "letters"}, batch_size=2
    )
    assert mapped["name"].tolist() == PEOPLE["name"].tolist()
    assert mapped["length"].tolist() == [3, 3, 2, 3, 3]
    assert client.stats.calls == 3


def test_map_batch_with_a_missing_key_falls_back_to_single_rows() -> None:
    client: FakeClient = FakeClient('{"1": {"length": 3}, "2": {}, "length": 9}')
    mapped: pd.DataFrame = sem_map(
        PEOPLE.head(2), "Length of {name}?", client, {"length": "letters"}, batch_size=2
    )
    assert mapped["length"].tolist() == [9, 9]
    assert client.stats.calls == (1 + MAX_RETRIES) + 2


def test_classify_batches_match_labels_and_keep_none() -> None:
    client: ItemClient = ItemClient(lambda name: "SHORT" if len(name) < 3 else "none")
    labelled: pd.DataFrame = sem_classify(
        PEOPLE, "Which size is {name}?", ["short"], client, batch_size=5
    )
    assert labelled["label"].tolist() == [None, None, "short", None, None]
    assert client.stats.calls == 1


@pytest.mark.parametrize("batch_size, calls", [(1, 3), (3, 1)])
def test_values_do_not_depend_on_the_batch_size(batch_size: int, calls: int) -> None:
    """pandas would turn [1, None] into [1.0, NaN] once rows share a DataFrame."""

    class AgeClient(ItemClient):
        def complete(
            self,
            messages: list[Message],
            reasoning_effort: ReasoningEffort | None = None,
        ) -> str:
            answer: str = super().complete(messages, reasoning_effort)
            if answer != "{}":
                return answer
            name: str = re.findall(r"«(.*?)»", str(messages[1]["content"]))[0]
            return json.dumps(self.answer_item(name))

    client: AgeClient = AgeClient(lambda name: {"age": 7 if name == "Ann" else None})
    frame: SemFrame = SemFrame.from_frame(PEOPLE.head(3), client).sem_map(
        "Age of {name}?", {"age": "years"}, batch_size=batch_size
    )
    ages: list[object] = [row["age"] for row in frame.node]
    assert ages == [7, None, None]
    assert type(ages[0]) is int
    assert client.stats.calls == calls


def test_sem_frame_map_rejects_batch_size_below_one() -> None:
    frame: SemFrame = SemFrame.from_frame(PEOPLE, FakeClient())
    with pytest.raises(ValueError, match="batch_size"):
        frame.sem_map("Age of {name}?", {"age": "years"}, batch_size=0)


class RejectingClient(FakeClient):
    """Fails every batch request with ``status``; answers single rows."""

    def __init__(self, status: int) -> None:
        super().__init__('{"length": 9}')
        self.status: int = status

    def complete(
        self,
        messages: list[Message],
        reasoning_effort: ReasoningEffort | None = None,
    ) -> str:
        answer: str = super().complete(messages, reasoning_effort)
        if "Item 1:" in str(messages[1]["content"]):
            response: requests.Response = requests.Response()
            response.status_code = self.status
            raise requests.HTTPError("batch failed", response=response)
        return answer


def test_a_rejected_batch_is_run_row_by_row() -> None:
    """The proxy answers 400 when the output limit is reached."""
    client: RejectingClient = RejectingClient(400)
    mapped: pd.DataFrame = sem_map(
        PEOPLE, "Length of {name}?", client, {"length": "letters"}, batch_size=5
    )
    assert mapped["length"].tolist() == [9] * 5
    assert client.stats.calls == 1 + 5  # the same batch is not sent again


@pytest.mark.parametrize("status", [401, 429, 500])
def test_other_http_errors_still_stop_the_query(status: int) -> None:
    client: RejectingClient = RejectingClient(status)
    with pytest.raises(requests.HTTPError):
        sem_map(
            PEOPLE, "Length of {name}?", client, {"length": "letters"}, batch_size=5
        )
    assert client.stats.calls == 1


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
        SemFrame.from_frame(PEOPLE, client)
        .sem_filter("Is {name} a name?", batch_size=batch_size)
        .execute()
    )

    assert kept["name"].tolist() == PEOPLE["name"].tolist()
