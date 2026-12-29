"""sem_map: the prompt, the output columns, unusable answers, and parallel rows."""

import threading
from pathlib import Path

import pandas as pd
import pytest

from aidm_semantic_query.llm.client import Message
from aidm_semantic_query.sem_ops.common import MAX_RETRIES
from aidm_semantic_query.sem_ops.sem_map import sem_map
from tests.support.fake_clients import DoublingClient, FakeClient, column_value
from tests.support.images import write_png
from tests.support.people import PEOPLE

INSTRUCTION: str = "Double the id {id}"
OUTPUT_COLUMNS: dict[str, str] = {"test_column": "double the id column"}


# The DataFrame


def test_sem_map_keeps_rows_and_original_columns() -> None:
    result: pd.DataFrame = sem_map(
        PEOPLE, INSTRUCTION, DoublingClient(), OUTPUT_COLUMNS
    )
    assert list(result.columns) == ["id", "name", "test_column"]
    assert result["name"].tolist() == PEOPLE["name"].tolist()
    assert result["test_column"].tolist() == [2, 4, 6, 8, 10]


def test_sem_map_does_not_modify_input() -> None:
    before: pd.DataFrame = PEOPLE.copy()
    sem_map(PEOPLE, INSTRUCTION, DoublingClient(), OUTPUT_COLUMNS)
    pd.testing.assert_frame_equal(PEOPLE, before)


def test_sem_map_empty_input_keeps_output_columns() -> None:
    client: FakeClient = FakeClient()
    result: pd.DataFrame = sem_map(PEOPLE.head(0), INSTRUCTION, client, OUTPUT_COLUMNS)
    assert list(result.columns) == ["id", "name", "test_column"]
    assert result.empty
    assert client.stats.calls == 0


@pytest.mark.parametrize("rows", [0, 5])
def test_sem_map_overwrites_existing_column(rows: int) -> None:
    client: FakeClient = FakeClient(answer='{"name": "x"}')
    result: pd.DataFrame = sem_map(
        PEOPLE.head(rows), "Rename {name}", client, {"name": "a new name"}
    )
    assert list(result.columns) == ["id", "name"]
    assert result["name"].tolist() == ["x"] * rows
    # The model still reads the old value before it is replaced.
    if rows:
        assert "[name]: «Alice»" in client.requests[0][1]["content"]


# What is sent to the model


def test_sem_map_sends_one_request_per_row() -> None:
    client: DoublingClient = DoublingClient()
    sem_map(PEOPLE, INSTRUCTION, client, OUTPUT_COLUMNS)
    assert client.stats.calls == len(PEOPLE)


def test_sem_map_sends_only_named_columns() -> None:
    client: DoublingClient = DoublingClient()
    sem_map(PEOPLE.head(1), INSTRUCTION, client, OUTPUT_COLUMNS)
    system_prompt: str = client.requests[0][0]["content"]
    user_prompt: str = client.requests[0][1]["content"]
    # The model must be told which keys to return.
    assert "test_column" in system_prompt
    assert "[id]: «1»" in user_prompt
    assert "Alice" not in user_prompt


def test_sem_map_allows_literal_braces_in_instruction() -> None:
    result: pd.DataFrame = sem_map(
        PEOPLE,
        'Double the id {id}, for example {"a": 1}',
        DoublingClient(),
        OUTPUT_COLUMNS,
    )
    assert result["test_column"].tolist() == [2, 4, 6, 8, 10]


@pytest.mark.parametrize("instruction", ["Double the id", "Double the price {price}"])
def test_sem_map_rejects_bad_instruction_before_any_request(instruction: str) -> None:
    client: FakeClient = FakeClient()
    with pytest.raises(ValueError):
        sem_map(PEOPLE, instruction, client, OUTPUT_COLUMNS)
    assert client.stats.calls == 0


def test_sem_map_sends_image_content(tmp_path: Path) -> None:
    # An image column is marked in the instruction as {column:image}.
    image_path: Path = write_png(tmp_path / "zebra.png")
    images: pd.DataFrame = pd.DataFrame({"image": [str(image_path)]})
    client: FakeClient = FakeClient(answer='{"animal": "zebra"}')

    sem_map(
        images, "Name the animal in {image:image}", client, {"animal": "animal name"}
    )

    content: object = client.requests[0][1]["content"]
    assert isinstance(content, list), "an image needs a list of content parts"
    urls: list[str] = [
        part["image_url"]["url"] for part in content if part["type"] == "image_url"
    ]
    # The encoder re-encodes as JPEG (and may downscale), so check the type, not the bytes.
    assert len(urls) == 1
    assert urls[0].startswith("data:image/jpeg;base64,")


# Answers from the model


def test_sem_map_accepts_fenced_json() -> None:
    client: FakeClient = FakeClient(answer='```json\n{"test_column": 7}\n```')
    result: pd.DataFrame = sem_map(PEOPLE.head(1), INSTRUCTION, client, OUTPUT_COLUMNS)
    assert result["test_column"].tolist() == [7]


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param('{"wrong": 1}', id="wrong_key"),
        pytest.param('{"test_column": 1, "why": "because"}', id="extra_key"),
        pytest.param("[1]", id="list_instead_of_object"),
    ],
)
def test_sem_map_returns_exactly_the_requested_columns(answer: str) -> None:
    result: pd.DataFrame = sem_map(
        PEOPLE, INSTRUCTION, FakeClient(answer=answer), OUTPUT_COLUMNS
    )
    assert list(result.columns) == ["id", "name", "test_column"]


def test_sem_map_gives_none_after_all_retries_fail() -> None:
    client: FakeClient = FakeClient(answer="True")
    result: pd.DataFrame = sem_map(PEOPLE, INSTRUCTION, client, OUTPUT_COLUMNS)
    assert result["test_column"].tolist() == [None] * len(PEOPLE)
    assert client.stats.calls == (1 + MAX_RETRIES) * len(PEOPLE)


def test_sem_map_empty_answer_does_not_raise() -> None:
    result: pd.DataFrame = sem_map(
        PEOPLE, INSTRUCTION, FakeClient(answer=""), OUTPUT_COLUMNS
    )
    assert list(result.columns) == ["id", "name", "test_column"]


class OneBadRowClient(DoublingClient):
    """Doubles the id, but never returns valid JSON for the row with id 2."""

    def reply(self, messages: list[Message]) -> str:
        if column_value(messages, "id") == "2":
            return "Sorry, I cannot"
        return super().reply(messages)


def test_sem_map_bad_answer_does_not_lose_other_rows() -> None:
    result: pd.DataFrame = sem_map(
        PEOPLE, INSTRUCTION, OneBadRowClient(), OUTPUT_COLUMNS
    )

    assert result["id"].tolist() == [1, 2, 3, 4, 5]
    # An object column, because pandas would turn None into NaN between numbers.
    assert result["test_column"].astype(object).tolist() == [2, None, 6, 8, 10]


# Parallel requests


ROW_COUNT: int = 20


class PairedClient(FakeClient):
    """Answers only when two requests are waiting at the same time."""

    def __init__(self) -> None:
        super().__init__()
        self.barrier: threading.Barrier = threading.Barrier(2, timeout=2)

    def reply(self, messages: list[Message]) -> str:
        self.barrier.wait()  # a sequential sem_map times out here
        return f'{{"echo": {column_value(messages, "id")}}}'


def test_rows_run_in_parallel_and_keep_input_order() -> None:
    frame: pd.DataFrame = pd.DataFrame({"id": range(ROW_COUNT)})

    result: pd.DataFrame = sem_map(
        frame, "Repeat the id. Id: {id}", PairedClient(), {"echo": "the id"}
    )

    assert result["echo"].tolist() == list(range(ROW_COUNT))
