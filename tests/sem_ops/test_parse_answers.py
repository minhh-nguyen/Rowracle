"""Reading a model answer: one True/False, or one per item of a batch."""

import pytest

from aidm_semantic_query.sem_ops.common import parse_batch_answer, parse_bool_answer


@pytest.mark.parametrize(
    "answer, expected",
    [
        ("True", True),
        ("true.", True),
        (" TRUE\n", True),
        ("False", False),
        ("false", False),
    ],
)
def test_clean_answers_are_parsed(answer: str, expected: bool) -> None:
    assert parse_bool_answer(answer) is expected


@pytest.mark.parametrize("answer", ["not true", "maybe", "", "Yes, it is a zebra"])
def test_unclear_answers_are_not_parsed(answer: str) -> None:
    assert parse_bool_answer(answer) is None


@pytest.mark.parametrize(
    "answer, expected",
    [
        ('{"2": false, "1": true}', [True, False]),
        ('{"Item 1": true, "Item 2" : false}', [True, False]),
        ('{"1": true}', None),
        ('{"1": true, "2": "false"}', None),
        ("True", None),
    ],
)
def test_parse_batch_answer(answer: str, expected: list[bool] | None) -> None:
    assert parse_batch_answer(answer, 2) == expected
