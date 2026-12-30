"""The optimizer can let the model choose the settings of a semantic join."""

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from rowracle.api.rowracle import Rowracle
from rowracle.llm.client import Message
from rowracle.plan.join_selector import (
    SELECTOR_PROMPT,
    JoinSettings,
    _parse_settings,
    selector_messages,
)
from rowracle.sem_ops.sem_join import JoinStrategy, text_image_columns
from tests.support.logo_join import (
    CONDITION,
    FakePrefilter,
    LogoClient,
    airlines,
    is_classify_request,
    make_images,
    pairs,
    use_prefilter,
)


class SelectingClient(LogoClient):
    """Answers the settings request with ``settings``, and verify with True."""

    def __init__(self, airlines_by_path: dict[str, list[str]], settings: str) -> None:
        super().__init__(airlines_by_path)
        self.settings: str = settings

    def reply(self, messages: list[Message]) -> str:
        if messages[0]["content"] == SELECTOR_PROMPT:
            return self.settings
        return super().reply(messages) if is_classify_request(messages) else "True"

    def selector_requests(self) -> int:
        return sum(r[0]["content"] == SELECTOR_PROMPT for r in self.requests)


def settings(top_k: int | None, verify: bool) -> str:
    return json.dumps({"strategy": "classify", "top_k": top_k, "verify": verify})


def run(
    images: list[str],
    client: SelectingClient,
    optimize_joins: bool = True,
    strategy: JoinStrategy = JoinStrategy.AUTO,
) -> list[tuple[str, str]]:
    logos: Rowracle = Rowracle.from_frame(pd.DataFrame({"uri": images}), client)
    joined: Rowracle = Rowracle.from_frame(airlines("A", "B"), client).sem_join(
        logos, CONDITION, strategy=strategy
    )
    return pairs(joined.execute(optimize_joins=optimize_joins))


@pytest.mark.parametrize("top_k", [5, None])
def test_the_chosen_settings_are_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, top_k: int | None
) -> None:
    images: list[str] = make_images(tmp_path, 2)
    prefilter: FakePrefilter = FakePrefilter(set(images))
    use_prefilter(monkeypatch, prefilter)
    client: SelectingClient = SelectingClient(
        {images[0]: ["A"], images[1]: ["B"]}, settings(top_k, verify=False)
    )

    assert sorted(run(images, client)) == [("A", "logo_0.png"), ("B", "logo_1.png")]
    # The statistics look at every top_k, then the join uses the chosen one.
    assert prefilter.top_ks == [5, 10, 20, *([] if top_k is None else [top_k])]
    # One request for the settings and one per image; no verify.
    assert client.stats.calls == 3


def test_the_model_cannot_turn_verify_on_after_classify(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 1)
    client: SelectingClient = SelectingClient(
        {images[0]: ["A"]}, settings(None, verify=True)
    )

    assert run(images, client) == [("A", "logo_0.png")]
    assert client.stats.calls == 2  # settings, classify


@pytest.mark.parametrize(
    ("strategy", "verify"), [("classify", False), ("image_caption", True)]
)
def test_verify_follows_the_strategy(strategy: str, verify: bool) -> None:
    answer: str = json.dumps({"strategy": strategy, "top_k": 5, "verify": not verify})

    chosen: JoinSettings | None = _parse_settings(answer)

    assert chosen is not None
    assert chosen.verify is verify


def test_the_model_is_asked_by_default(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 1)
    client: SelectingClient = SelectingClient(
        {images[0]: ["A"]}, settings(None, verify=False)
    )
    logos: Rowracle = Rowracle.from_frame(pd.DataFrame({"uri": images}), client)

    Rowracle.from_frame(airlines("A", "B"), client).sem_join(logos, CONDITION).execute()

    assert client.selector_requests() == 1


@pytest.mark.parametrize(
    ("optimize_joins", "strategy"),
    [(False, JoinStrategy.AUTO), (True, JoinStrategy.CLASSIFY)],
)
def test_the_model_is_not_asked(
    tmp_path: Path, optimize_joins: bool, strategy: JoinStrategy
) -> None:
    images: list[str] = make_images(tmp_path, 1)
    client: SelectingClient = SelectingClient({images[0]: ["A"]}, "unused")

    run(images, client, optimize_joins=optimize_joins, strategy=strategy)

    assert client.selector_requests() == 0


@pytest.mark.parametrize(
    "answer",
    [
        "not json",
        "[]",
        '{"strategy": "nested", "top_k": 5, "verify": true}',
        '{"strategy": "classify", "top_k": 7, "verify": true}',
        '{"strategy": "classify", "top_k": true, "verify": true}',
        '{"strategy": "classify", "verify": true}',
        '{"strategy": ["classify"], "top_k": 5, "verify": true}',
    ],
)
def test_an_answer_outside_the_allowed_values_is_rejected(answer: str) -> None:
    assert _parse_settings(answer) is None


def test_only_one_text_column_x_one_image_column_is_selected() -> None:
    assert text_image_columns(["Airline"], ["uri"], CONDITION) == ("Airline", "uri")
    assert text_image_columns(["a"], ["b"], "{a} equals {b}") is None
    assert text_image_columns(["a"], ["b"], "{a:image} like {b:image}") is None


def test_the_model_gets_statistics_of_all_rows_and_two_images(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    images: list[str] = make_images(tmp_path, 4)
    use_prefilter(monkeypatch, FakePrefilter({images[0]}))

    messages: list[Message] | None = selector_messages(
        airlines("A", "B"), pd.DataFrame({"uri": images}), CONDITION
    )

    assert messages is not None
    parts: Any = messages[1]["content"]
    assert len(parts) == 3  # the text and two of the four images
    assert "Distinct images: 4" in parts[0]["text"]
    assert "Images kept by top_k: 5 -> 1, 10 -> 1, 20 -> 1" in parts[0]["text"]


def test_without_a_local_model_there_are_no_similarity_statistics(
    tmp_path: Path,
) -> None:
    images: list[str] = make_images(tmp_path, 1)

    messages: list[Message] | None = selector_messages(
        airlines("A"), pd.DataFrame({"uri": images}), CONDITION
    )

    assert messages is not None
    parts: Any = messages[1]["content"]
    assert "Distinct images: 1" in parts[0]["text"]
    assert "similarity" not in parts[0]["text"]
