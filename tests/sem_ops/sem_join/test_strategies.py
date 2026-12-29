"""Choosing a join strategy, and what every strategy rejects."""

from pathlib import Path

import pandas as pd
import pytest

from aidm_semantic_query.sem_ops.sem_join import JoinStrategy, sem_join
from tests.support.fake_clients import FakeClient
from tests.support.logo_join import (
    airlines,
    is_classify_request,
    join_logos,
    make_images,
)


def test_nested_can_still_be_forced(tmp_path: Path) -> None:
    client: FakeClient = FakeClient("False")

    join_logos(
        ["Delta", "Saudia"], make_images(tmp_path, 3), client, JoinStrategy.NESTED
    )

    assert client.stats.calls == 6


def test_verify_does_not_add_requests_to_the_nested_strategy(tmp_path: Path) -> None:
    client: FakeClient = FakeClient("True")

    join_logos(
        ["Delta", "Saudia"],
        make_images(tmp_path, 3),
        client,
        JoinStrategy.NESTED,
        verify=True,
    )

    assert client.stats.calls == 6


@pytest.mark.parametrize("unusable_strategy", ["classify", "typo"])
def test_unusable_strategy_fails_before_any_request(unusable_strategy: str) -> None:
    client: FakeClient = FakeClient()
    text_left: pd.DataFrame = pd.DataFrame({"first": ["a"]})
    text_right: pd.DataFrame = pd.DataFrame({"second": ["b"]})

    with pytest.raises(ValueError):
        sem_join(
            text_left,
            text_right,
            "{first} equals {second}",
            client,
            strategy=unusable_strategy,  # type: ignore[arg-type]
        )
    assert client.stats.calls == 0


def test_sem_join_operator_rejects_a_shared_column_name() -> None:
    with pytest.raises(ValueError, match="both tables"):
        sem_join(
            pd.DataFrame([{"id": 1}]),
            pd.DataFrame([{"id": 2}]),
            "Same? {id}",
            FakeClient(),
        )


@pytest.mark.parametrize("names", [["Delta"], ["Delta", "Saudia"]])
def test_auto_classifies_only_with_two_or_more_labels(
    tmp_path: Path, names: list[str]
) -> None:
    """A second item column rules out image_caption, so AUTO weighs the other two."""
    # Each strategy gets the format it expects, so nothing is retried.
    answer: str = "False" if len(names) == 1 else '{"Delta": false, "Saudia": false}'
    client: FakeClient = FakeClient(answer)
    images: pd.DataFrame = pd.DataFrame(
        {"uri": make_images(tmp_path, 2), "note": ["front", "back"]}
    )

    sem_join(
        airlines(*names),
        images,
        "Is {Airline} shown on the {note} in {uri:image}?",
        client,
        verify=False,
    )

    classified: list[bool] = [is_classify_request(sent) for sent in client.requests]
    assert classified == [len(names) > 1] * 2
