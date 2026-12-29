"""The image_caption join strategy: caption each image once, then match text."""

import json
from pathlib import Path

import pandas as pd
import pytest

from aidm_semantic_query.api.sem_frame import SemFrame
from aidm_semantic_query.llm.client import Message
from aidm_semantic_query.llm.type import ReasoningEffort
from aidm_semantic_query.sem_ops.common import encode_image
from aidm_semantic_query.sem_ops.sem_join import JoinStrategy, image_caption, sem_join
from aidm_semantic_query.sem_ops.sem_join.image_caption import (
    _caption_match_condition,
    _image_caption_instruction,
)
from tests.client.fake_client import FakeClient
from tests.test_sem_join_classify import airlines, make_images, pairs
from tests.test_sem_join_prefilter import FakePrefilter, use_as_auto

CONDITION: str = (
    "Does the image show the logo of the racetrack? "
    "Racetrack: {Track}, Image: {uri:image}"
)


def test_image_caption_instruction_quotes_the_condition_without_placeholders() -> None:
    assert _image_caption_instruction(CONDITION, "uri") == (
        "Identify what this image shows, as far as it is needed to decide this "
        "statement: «Does the image show the logo of the racetrack? "
        "Racetrack: Track, Image: (the image)». "
        "Name the entity shown, using any text in the image. "
        "If the image is not the kind of thing the statement asks about, or no text or "
        "well-known mark in it identifies which one it is, answer unknown. "
        "Image: {uri:image}"
    )


def test_caption_match_condition_replaces_the_image_with_its_name() -> None:
    assert _caption_match_condition(CONDITION, "uri", "_join_caption") == (
        "Does the image show the logo of the racetrack? "
        "Racetrack: {Track}, Image: (description of the image) {_join_caption}"
    )


LOGO_CONDITION: str = "Does the image show the logo of {Airline}? {uri:image}"


class CaptionClient(FakeClient):
    """Names each image, then matches a label only with the same name."""

    def __init__(self, name_by_image: dict[str, str]) -> None:
        super().__init__()
        self.name_by_url: dict[str, str] = {
            encode_image(Path(path))["image_url"]["url"]: name
            for path, name in name_by_image.items()
        }

    def complete(
        self,
        messages: list[Message],
        reasoning_effort: ReasoningEffort | None = None,
    ) -> str:
        super().complete(messages)
        request: str = str(messages[1])
        name: str | None = next(
            (name for url, name in self.name_by_url.items() if url in request), None
        )
        if "map command" in str(messages[0]):
            return json.dumps({"_join_caption": name})
        if name is not None:  # verify: the request holds an image
            return "True"
        if "Candidates: " in str(messages[0]):  # batched match: one caption
            return json.dumps(
                {label: label in request for label in ("Delta", "Saudia")}
            )
        # match: text only, so a label that matches appears twice
        same: bool = any(request.count(label) >= 2 for label in ("Delta", "Saudia"))
        return str(same)


def test_image_caption_reads_each_image_once_and_drops_unknown(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 3)
    client: CaptionClient = CaptionClient(
        {images[0]: "Delta", images[1]: " Unknown ", images[2]: "Saudia"}
    )

    result: pd.DataFrame = sem_join(
        airlines("Delta", "Saudia"),
        pd.DataFrame({"uri": images}),
        LOGO_CONDITION,
        client,
        strategy=JoinStrategy.IMAGE_CAPTION,
        verify=False,
    )

    assert pairs(result) == [("Delta", "logo_0.png"), ("Saudia", "logo_2.png")]
    assert client.stats.calls == 7  # 3 images + 2 labels x 2 names


def test_sem_frame_passes_the_strategy_and_a_wider_prefilter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    images: list[str] = make_images(tmp_path, 1)
    client: CaptionClient = CaptionClient({images[0]: "Delta"})
    prefilter: FakePrefilter = FakePrefilter({images[0]})
    use_as_auto(monkeypatch, prefilter)

    result: pd.DataFrame = (
        SemFrame.from_frame(airlines("Delta"), client)
        .sem_join(
            SemFrame.from_frame(pd.DataFrame({"uri": images}), client),
            LOGO_CONDITION,
            verify=False,
            strategy=JoinStrategy.IMAGE_CAPTION,
        )
        .execute()
    )

    assert pairs(result) == [("Delta", "logo_0.png")]
    assert client.stats.calls == 2  # one caption, one name match
    assert prefilter.top_ks == [10]


def test_image_caption_rejects_an_extra_item_column_before_any_call(
    tmp_path: Path,
) -> None:
    images: list[str] = make_images(tmp_path, 1)
    client: FakeClient = FakeClient()

    with pytest.raises(ValueError, match="image_caption needs"):
        sem_join(
            airlines("Delta"),
            pd.DataFrame({"uri": images, "note": ["x"]}),
            "Is {Airline} in {note}? {uri:image}",
            client,
            strategy=JoinStrategy.IMAGE_CAPTION,
        )

    assert client.stats.calls == 0


def test_auto_picks_image_caption_for_text_against_images(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 2)
    client: CaptionClient = CaptionClient({images[0]: "Delta", images[1]: "unknown"})

    result: pd.DataFrame = sem_join(
        airlines("Delta", "Saudia"),
        pd.DataFrame({"uri": images}),
        LOGO_CONDITION,
        client,
        verify=False,
    )

    assert pairs(result) == [("Delta", "logo_0.png")]
    assert client.stats.calls == 4  # 2 captions + 2 labels x 1 caption


def test_many_pairs_are_matched_with_one_request_per_caption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(image_caption, "MAX_PAIRWISE_MATCHES", 1)
    images: list[str] = make_images(tmp_path, 2)
    client: CaptionClient = CaptionClient({images[0]: "Delta", images[1]: "Saudia"})

    result: pd.DataFrame = sem_join(
        airlines("Delta", "Saudia"),
        pd.DataFrame({"uri": images}),
        LOGO_CONDITION,
        client,
        strategy=JoinStrategy.IMAGE_CAPTION,
        verify=False,
    )

    assert pairs(result) == [("Delta", "logo_0.png"), ("Saudia", "logo_1.png")]
    assert client.stats.calls == 4  # 2 captions + 1 match per caption, not 2 x 2
