"""The image prefilter inside sem_join: a fake prefilter, no model and no API."""

from pathlib import Path

import pandas as pd
import pytest

from rowracle.api.rowracle import Rowracle
from rowracle.sem_ops.sem_join import JoinStrategy, sem_join
from rowracle.sem_ops.sem_join import core as join_core
from tests.support.fake_clients import FakeClient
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
    def fail() -> None:
        raise error

    monkeypatch.setattr(join_core, "SiglipPrefilter", fail)

    # __wrapped__ skips the cache, so no result leaks into another test.
    assert REAL_LOAD.__wrapped__() is None


SAME_COLOR: str = "{a:image} and {b:image} show the same color"


class FakePairPrefilter:
    """Keeps the given pairs and records what it was asked to compare."""

    def __init__(self, kept: set[tuple[str, str]]) -> None:
        self.kept: set[tuple[str, str]] = kept
        self.seen: list[tuple[list[str], list[str]]] = []

    def keep_pairs(
        self, left_paths: list[str], right_paths: list[str]
    ) -> set[tuple[str, str]]:
        self.seen.append((left_paths, right_paths))
        return self.kept


def join_images(left: list[str], right: list[str], client: FakeClient) -> pd.DataFrame:
    return sem_join(
        pd.DataFrame({"a": left}), pd.DataFrame({"b": right}), SAME_COLOR, client
    )


def test_only_kept_image_pairs_reach_the_llm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    images: list[str] = make_images(tmp_path, 3)
    # One direction only: filtering each column on its own would ask four pairs.
    kept: set[tuple[str, str]] = {(images[0], images[1]), (images[1], images[2])}
    prefilter: FakePairPrefilter = FakePairPrefilter(kept)
    monkeypatch.setattr(join_core, "_load_prefilter", lambda: prefilter)
    client: FakeClient = FakeClient(answer="True")

    result: pd.DataFrame = join_images(images, images, client)

    assert set(zip(result["a"], result["b"])) == kept
    assert client.stats.calls == 2
    assert prefilter.seen == [(images, images)]


def test_keeping_no_image_pair_costs_no_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    images: list[str] = make_images(tmp_path, 2)
    prefilter: FakePairPrefilter = FakePairPrefilter(set())
    monkeypatch.setattr(join_core, "_load_prefilter", lambda: prefilter)
    client: FakeClient = FakeClient(answer="True")

    result: pd.DataFrame = join_images(images[:1], images[1:], client)

    assert result.empty
    assert result.columns.tolist() == ["a", "b"]
    assert client.stats.calls == 0


def test_an_image_join_without_a_prefilter_asks_every_pair(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 4)
    client: FakeClient = FakeClient(answer="True")

    result: pd.DataFrame = join_images(images[:2], images[2:], client)

    assert len(result) == 4
    assert client.stats.calls == 4
