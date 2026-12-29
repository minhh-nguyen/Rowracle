"""``batch_size`` above 1: one request answers several rows, in every operator."""

from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests

from aidm_semantic_query.llm.client import Message
from aidm_semantic_query.llm.type import ReasoningEffort
from aidm_semantic_query.sem_ops import sem_classify, sem_filter, sem_map
from aidm_semantic_query.sem_ops.common import MAX_RETRIES
from tests.support.fake_clients import (
    FakeClient,
    ItemClient,
    column_value,
    user_text,
)
from tests.support.images import write_png

#: The index is unordered on purpose: results must follow the rows, not the index.
TABLE: pd.DataFrame = pd.DataFrame(
    {"text": ["good a", "bad b", "good c", "bad d", "good e"]}, index=[7, 3, 9, 1, 4]
)
INSTRUCTION: str = "Is it good? {text}"
NAMES: pd.DataFrame = pd.DataFrame({"name": ["Ann", "Bob", "Cy", "Dee", "Eve"]})


# sem_filter


@pytest.mark.parametrize("batch_size, calls", [(2, 3), (5, 1), (20, 1)])
def test_batches_keep_the_right_rows_in_order(batch_size: int, calls: int) -> None:
    client: ItemClient = ItemClient(lambda text: "good" in text)
    kept: pd.DataFrame = sem_filter(TABLE, INSTRUCTION, client, batch_size)
    assert kept.index.tolist() == [7, 9, 4]
    assert client.stats.calls == calls


@pytest.mark.parametrize("batch_size, effort", [(1, None), (5, ReasoningEffort.LOW)])
def test_only_batches_fix_the_reasoning_effort(
    batch_size: int, effort: ReasoningEffort | None
) -> None:
    client: FakeClient = FakeClient('{"1": true}' if batch_size > 1 else "True")
    sem_filter(TABLE.head(1), INSTRUCTION, client, batch_size)
    assert client.efforts == [effort]


def test_unusable_batch_falls_back_to_single_rows() -> None:
    client: FakeClient = FakeClient("True")
    kept: pd.DataFrame = sem_filter(TABLE.head(2), INSTRUCTION, client, 2)
    assert len(kept) == 2
    assert client.stats.calls == (1 + MAX_RETRIES) + 2


def test_batch_size_below_one_is_rejected() -> None:
    with pytest.raises(ValueError, match="batch_size"):
        sem_filter(TABLE, INSTRUCTION, FakeClient(), 0)


def test_each_image_follows_its_item_label(tmp_path: Path) -> None:
    paths: list[str] = [
        str(write_png(tmp_path / "a.png", width=8)),
        str(write_png(tmp_path / "b.png", width=16)),
    ]
    client: FakeClient = FakeClient('{"1": true, "2": false}')
    kept: pd.DataFrame = sem_filter(
        pd.DataFrame({"photo": paths}), "Is it a zebra? {photo:image}", client, 2
    )
    assert kept["photo"].tolist() == paths[:1]
    assert client.stats.calls == 1
    parts: list[dict[str, Any]] = client.requests[0][1]["content"]
    kinds: list[str] = [part["type"] for part in parts]
    assert kinds == ["text", "text", "image_url", "text", "image_url"]
    assert [parts[1]["text"], parts[3]["text"]] == ["Item 1:\n", "Item 2:\n"]
    assert parts[2] != parts[4]


class UnusableBatchClient(FakeClient):
    """Gives an unusable batch answer; accepts a single row if its text says "good"."""

    def reply(self, messages: list[Message]) -> str:
        text: str = user_text(messages)
        if "Item 1:" in text:
            return "no idea"
        return str("good" in column_value(messages, "text"))


def test_the_row_by_row_fallback_keeps_the_row_order() -> None:
    kept: pd.DataFrame = sem_filter(
        TABLE.head(2), INSTRUCTION, UnusableBatchClient(), 2
    )

    assert kept["text"].tolist() == ["good a"]


# sem_map and sem_classify


def test_map_batches_keep_row_order() -> None:
    client: ItemClient = ItemClient(lambda name: {"length": len(name)})
    mapped: pd.DataFrame = sem_map(
        NAMES, "Length of {name}?", client, {"length": "letters"}, batch_size=2
    )
    assert mapped["name"].tolist() == NAMES["name"].tolist()
    assert mapped["length"].tolist() == [3, 3, 2, 3, 3]
    assert client.stats.calls == 3


def test_map_batch_with_a_missing_key_falls_back_to_single_rows() -> None:
    client: FakeClient = FakeClient('{"1": {"length": 3}, "2": {}, "length": 9}')
    mapped: pd.DataFrame = sem_map(
        NAMES.head(2), "Length of {name}?", client, {"length": "letters"}, batch_size=2
    )
    assert mapped["length"].tolist() == [9, 9]
    assert client.stats.calls == (1 + MAX_RETRIES) + 2


def test_classify_batches_match_labels_and_keep_none() -> None:
    client: ItemClient = ItemClient(lambda name: "SHORT" if len(name) < 3 else "none")
    labelled: pd.DataFrame = sem_classify(
        NAMES, "Which size is {name}?", ["short"], client, batch_size=5
    )
    assert labelled["label"].tolist() == [None, None, "short", None, None]
    assert client.stats.calls == 1


# A batch the proxy rejects


class RejectingClient(FakeClient):
    """Fails every batch request with ``status``; answers single rows."""

    def __init__(self, status: int) -> None:
        super().__init__('{"length": 9}')
        self.status: int = status

    def reply(self, messages: list[Message]) -> str:
        if "Item 1:" in user_text(messages):
            response: requests.Response = requests.Response()
            response.status_code = self.status
            raise requests.HTTPError("batch failed", response=response)
        return self.answer


def test_a_rejected_batch_is_run_row_by_row() -> None:
    """The proxy answers 400 when the output limit is reached."""
    client: RejectingClient = RejectingClient(400)
    mapped: pd.DataFrame = sem_map(
        NAMES, "Length of {name}?", client, {"length": "letters"}, batch_size=5
    )
    assert mapped["length"].tolist() == [9] * 5
    assert client.stats.calls == 1 + 5  # the same batch is not sent again


@pytest.mark.parametrize("status", [401, 429, 500])
def test_other_http_errors_still_stop_the_query(status: int) -> None:
    client: RejectingClient = RejectingClient(status)
    with pytest.raises(requests.HTTPError):
        sem_map(NAMES, "Length of {name}?", client, {"length": "letters"}, batch_size=5)
    assert client.stats.calls == 1
