"""sem_filter retries an answer that is not exactly True or False, then drops the row with a log."""

import logging

import pandas as pd
import pytest

from aidm_semantic_query.llm.client import Message
from aidm_semantic_query.sem_ops.common import BOOL_FORMAT_REMINDER, MAX_RETRIES
from aidm_semantic_query.sem_ops.sem_filter import sem_filter
from tests.support.fake_clients import ScriptedClient

TABLE: pd.DataFrame = pd.DataFrame({"text": ["a zebra in the grass"]})
INSTRUCTION: str = "Is there a zebra? {text}"


def test_clean_true_keeps_row_with_one_call() -> None:
    client: ScriptedClient = ScriptedClient(["True"])
    assert len(sem_filter(TABLE, INSTRUCTION, client)) == 1
    assert client.stats.calls == 1


def test_clean_false_drops_row_with_one_call() -> None:
    client: ScriptedClient = ScriptedClient(["False"])
    assert sem_filter(TABLE, INSTRUCTION, client).empty
    assert client.stats.calls == 1


def test_malformed_answer_is_retried_and_then_accepted() -> None:
    # "not true" used to be silently False; now it is asked again.
    client: ScriptedClient = ScriptedClient(["not true", "True"])
    assert len(sem_filter(TABLE, INSTRUCTION, client)) == 1
    assert client.stats.calls == 2
    second: list[Message] = client.requests[1]
    assert second[-2] == {"role": "assistant", "content": "not true"}
    assert second[-1] == {"role": "user", "content": BOOL_FORMAT_REMINDER}


def test_malformed_answers_drop_row_after_max_retries_with_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client: ScriptedClient = ScriptedClient(["maybe"])
    with caplog.at_level(logging.WARNING):
        assert sem_filter(TABLE, INSTRUCTION, client).empty
    assert client.stats.calls == 1 + MAX_RETRIES
    assert "row dropped" in caplog.text
    assert caplog.text.count("Unusable filter answer") == 1 + MAX_RETRIES
