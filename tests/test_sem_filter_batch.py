"""sem_filter with batch_size above 1: one request judges several rows."""

import json
import re
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from aidm_semantic_query.api.sem_frame import SemFrame
from aidm_semantic_query.llm.client import Message
from aidm_semantic_query.llm.type import ReasoningEffort
from aidm_semantic_query.sem_ops.common import MAX_RETRIES, parse_batch_answer
from aidm_semantic_query.sem_ops.sem_filter import sem_filter
from tests.client.fake_client import FakeClient
from tests.image_fixtures import real_png_bytes

TABLE: pd.DataFrame = pd.DataFrame(
    {"text": ["good a", "bad b", "good c", "bad d", "good e"]}, index=[7, 3, 9, 1, 4]
)
INSTRUCTION: str = "Is it good? {text}"


class KeywordClient(FakeClient):
    """Says True for every item whose text contains "good"."""

    def complete(
        self,
        messages: list[Message],
        reasoning_effort: ReasoningEffort | None = None,
    ) -> str:
        super().complete(messages, reasoning_effort)
        items: list[tuple[str, str]] = re.findall(
            r"Item (\d+):\n\[text\]: «(.*?)»", messages[1]["content"]
        )
        return json.dumps({number: "good" in text for number, text in items})


@pytest.mark.parametrize("batch_size, calls", [(2, 3), (5, 1), (20, 1)])
def test_batches_keep_the_right_rows_in_order(batch_size: int, calls: int) -> None:
    client: KeywordClient = KeywordClient()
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


@pytest.mark.parametrize(
    "answer, expected",
    [
        ('{"2": false, "1": true}', [True, False]),
        ('{"1": true}', None),
        ('{"1": true, "2": "false"}', None),
        ("True", None),
    ],
)
def test_parse_batch_answer(answer: str, expected: list[bool] | None) -> None:
    assert parse_batch_answer(answer, 2) == expected


def test_batch_size_below_one_is_rejected() -> None:
    with pytest.raises(ValueError, match="batch_size"):
        sem_filter(TABLE, INSTRUCTION, FakeClient(), 0)


def test_each_image_follows_its_item_label(tmp_path: Path) -> None:
    paths: list[str] = []
    for name, width in [("a.png", 8), ("b.png", 16)]:
        (tmp_path / name).write_bytes(real_png_bytes(width))
        paths.append(str(tmp_path / name))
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


class KeepAllClient(FakeClient):
    """Answers true for every item of a batch request."""

    def complete(
        self,
        messages: list[Message],
        reasoning_effort: ReasoningEffort | None = None,
    ) -> str:
        self.requests.append(messages)
        items: list[str] = re.findall(
            r"^Item (\d+):", str(messages[1]["content"]), re.M
        )
        return json.dumps({item: True for item in items})


def test_sem_frame_judges_one_batch_per_request() -> None:
    client: KeepAllClient = KeepAllClient()
    numbers: pd.DataFrame = pd.DataFrame({"id": range(25)})
    kept: pd.DataFrame = (
        SemFrame.from_frame(numbers, client)
        .sem_filter("Is {id} a number?", batch_size=10)
        .execute()
    )
    assert kept["id"].tolist() == list(range(25))
    assert len(client.requests) == 3


def test_sem_frame_rejects_batch_size_below_one() -> None:
    numbers: pd.DataFrame = pd.DataFrame({"id": range(3)})
    frame: SemFrame = SemFrame.from_frame(numbers, FakeClient())
    with pytest.raises(ValueError, match="batch_size"):
        frame.sem_filter("Is {id} a number?", batch_size=0)
