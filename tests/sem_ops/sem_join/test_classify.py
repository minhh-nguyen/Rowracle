"""The classify strategy: one request per image lists all labels, then verify."""

import json
from pathlib import Path

import pandas as pd
import pytest

from aidm_semantic_query.llm.client import Message
from aidm_semantic_query.sem_ops.sem_join import JoinStrategy, sem_join
from aidm_semantic_query.sem_ops.sem_join import classify as classify_module
from tests.support.fake_clients import FakeClient, user_text
from tests.support.logo_join import (
    CONDITION,
    LogoClient,
    airlines,
    is_classify_request,
    join_logos,
    make_images,
    pairs,
)

CLASSIFY: JoinStrategy = JoinStrategy.CLASSIFY


def test_one_request_per_image_and_the_same_pairs_as_the_labels(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 3)
    client: LogoClient = LogoClient({images[0]: ["Delta"], images[2]: ["Saudia"]})

    result: pd.DataFrame = join_logos(["Delta", "Saudia"], images, client, CLASSIFY)

    assert pairs(result) == [("Delta", "logo_0.png"), ("Saudia", "logo_2.png")]
    assert client.stats.calls == 3  # 3 images, not 2 x 3 pairs


def test_one_image_can_match_several_labels(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 1)
    client: LogoClient = LogoClient({images[0]: ["Delta", "Saudia"]})

    result: pd.DataFrame = join_logos(["Delta", "Saudia"], images, client, CLASSIFY)

    assert pairs(result) == [("Delta", "logo_0.png"), ("Saudia", "logo_0.png")]


def test_duplicate_labels_keep_every_original_row(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 2)
    client: LogoClient = LogoClient({images[0]: ["Delta"]})

    result: pd.DataFrame = join_logos(
        ["Delta", "Delta", "Saudia"], images, client, CLASSIFY
    )

    assert list(result["code"]) == [0, 1]


def test_the_image_side_may_be_on_the_left(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 2)
    client: LogoClient = LogoClient({images[1]: ["Saudia"]})

    result: pd.DataFrame = sem_join(
        pd.DataFrame({"uri": images}),
        airlines("Delta", "Saudia"),
        CONDITION,
        client,
        verify=False,
        strategy=CLASSIFY,
    )

    assert pairs(result) == [("Saudia", "logo_1.png")]
    assert client.stats.calls == 2


def test_no_match_gives_an_empty_frame_with_all_columns(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 2)

    result: pd.DataFrame = join_logos(
        ["Delta", "Saudia"], images, LogoClient({}), CLASSIFY
    )

    assert result.empty
    assert list(result.columns) == ["Airline", "code", "uri"]


def test_long_label_lists_are_split(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(classify_module, "LABELS_PER_CALL", 2)
    images: list[str] = make_images(tmp_path, 1)
    client: LogoClient = LogoClient({images[0]: ["C"]})

    result: pd.DataFrame = join_logos(["A", "B", "C"], images, client, CLASSIFY)

    assert pairs(result) == [("C", "logo_0.png")]
    assert client.stats.calls == 2


def test_answer_values_that_are_not_true_do_not_match(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 1)
    client: FakeClient = FakeClient(json.dumps({"Delta": "false", "Saudia": "maybe"}))

    result: pd.DataFrame = join_logos(["Delta", "Saudia"], images, client, CLASSIFY)

    assert result.empty
    assert client.stats.calls == 1  # the answer is usable, so it is not retried


# The verify step


class RejectUnitedClient(LogoClient):
    """Classifies like LogoClient; in the verify step it rejects United."""

    def reply(self, messages: list[Message]) -> str:
        if is_classify_request(messages):
            return super().reply(messages)
        return str("«United»" not in user_text(messages))


def verify_questions(client: FakeClient) -> list[str]:
    """Return the text of every verify request the client received."""
    return [
        user_text(messages)
        for messages in client.requests
        if not is_classify_request(messages)
    ]


def test_verify_drops_the_rejected_pair(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 2)
    client: RejectUnitedClient = RejectUnitedClient(
        {images[0]: ["Delta", "United"], images[1]: ["Saudia"]}
    )

    result: pd.DataFrame = join_logos(
        ["Delta", "Saudia", "United"], images, client, CLASSIFY, verify=True
    )

    assert pairs(result) == [("Delta", "logo_0.png"), ("Saudia", "logo_1.png")]
    assert client.stats.calls == 5  # 2 classify requests + 3 matched pairs


def test_verify_asks_only_about_matched_pairs(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 3)
    client: RejectUnitedClient = RejectUnitedClient({images[0]: ["Delta"]})

    join_logos(["Delta", "Saudia"], images, client, CLASSIFY, verify=True)

    questions: list[str] = verify_questions(client)
    assert len(questions) == 1
    assert "«Delta»" in questions[0]


def test_without_verify_no_pair_is_asked_again(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 1)
    client: RejectUnitedClient = RejectUnitedClient({images[0]: ["United"]})

    result: pd.DataFrame = join_logos(["Delta", "United"], images, client, CLASSIFY)

    assert pairs(result) == [("United", "logo_0.png")]
    assert verify_questions(client) == []


def test_verify_after_no_match_sends_nothing_more(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 2)
    client: RejectUnitedClient = RejectUnitedClient({})

    result: pd.DataFrame = join_logos(
        ["Delta", "Saudia"], images, client, CLASSIFY, verify=True
    )

    assert result.empty
    assert list(result.columns) == ["Airline", "code", "uri"]
    assert client.stats.calls == 2
