"""The image prefilter inside sem_join: a fake prefilter, no model and no API."""

from pathlib import Path

import pandas as pd
import pytest

from rowracle.api.rowracle import Rowracle
from rowracle.sem_ops.sem_join import JoinStrategy, sem_join
from rowracle.sem_ops.sem_join import core as join_core
from tests.support.fake_clients import FakeClient, user_text
from tests.support.logo_join import (
    CONDITION,
    FakePrefilter,
    LogoClient,
    airlines,
    join_logos,
    make_images,
    pairs,
    use_prefilter,
)

#: Taken at import time, before the autouse fixture in conftest.py replaces it.
REAL_LOAD = join_core._load_prefilter


def test_only_kept_images_reach_the_llm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    images: list[str] = make_images(tmp_path, 3)
    # The LLM would also match images[2], but the prefilter drops it.
    client: LogoClient = LogoClient({images[0]: ["Delta"], images[2]: ["Saudia"]})
    prefilter: FakePrefilter = FakePrefilter({images[0]})
    use_prefilter(monkeypatch, prefilter)

    result: pd.DataFrame = join_logos(
        ["Delta", "Saudia"], images, client, JoinStrategy.CLASSIFY
    )

    assert pairs(result) == [("Delta", "logo_0.png")]
    assert client.stats.calls == 1
    # Once, with every label and image a single time, not once per pair.
    assert prefilter.seen == [(["Delta", "Saudia"], images)]


def test_a_dataset_join_is_prefiltered_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    images: list[str] = make_images(tmp_path, 3)
    client: LogoClient = LogoClient({images[1]: ["Delta"], images[2]: ["Delta"]})
    use_prefilter(monkeypatch, FakePrefilter({images[1]}))

    result: pd.DataFrame = (
        Rowracle.from_frame(airlines("Delta", "Saudia"), client)
        .sem_join(
            Rowracle.from_frame(pd.DataFrame({"uri": images}), client),
            CONDITION,
            verify=False,
            strategy=JoinStrategy.CLASSIFY,
        )
        .execute()
    )

    assert pairs(result) == [("Delta", "logo_1.png")]
    assert client.stats.calls == 1


@pytest.mark.parametrize(
    "strategy", [JoinStrategy.AUTO, JoinStrategy.NESTED, JoinStrategy.CLASSIFY]
)
def test_keeping_no_image_costs_no_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, strategy: JoinStrategy
) -> None:
    use_prefilter(monkeypatch, FakePrefilter(set()))
    client: FakeClient = FakeClient()

    result: pd.DataFrame = join_logos(
        ["Delta"], make_images(tmp_path, 2), client, strategy, verify=True
    )

    assert result.empty
    assert result.columns.tolist() == ["Airline", "code", "uri"]
    assert client.stats.calls == 0


def test_auto_does_not_load_the_model_for_a_text_join(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail() -> None:
        raise AssertionError("a text join must not load SigLIP")

    monkeypatch.setattr(join_core, "_load_prefilter", fail)
    client: FakeClient = FakeClient(answer="True")

    result: pd.DataFrame = sem_join(
        airlines("Delta"),
        pd.DataFrame({"city": ["Berlin"]}),
        "{Airline} flies to {city}",
        client,
    )

    assert len(result) == 1


@pytest.mark.parametrize("error", [ImportError("no torch"), OSError("no weights")])
def test_a_model_that_cannot_load_means_no_prefilter(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def fail(**_: object) -> None:
        raise error

    monkeypatch.setattr(join_core, "SiglipPrefilter", fail)

    # __wrapped__ skips the cache, so no result leaks into another test.
    assert REAL_LOAD.__wrapped__() is None


def test_an_image_join_asks_every_pair_without_loading_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> None:
        raise AssertionError("an image x image join must not load SigLIP")

    monkeypatch.setattr(join_core, "_load_prefilter", fail)
    images: list[str] = make_images(tmp_path, 4)
    client: FakeClient = FakeClient(answer="True")

    result: pd.DataFrame = sem_join(
        pd.DataFrame({"a": images[:2]}),
        pd.DataFrame({"b": images[2:]}),
        "{a:image} and {b:image} show the same color",
        client,
    )

    assert len(result) == 4
    assert client.stats.calls == 4
    assert "Claim: image 1 and image 2 show the same color" in user_text(
        client.requests[0]
    )
