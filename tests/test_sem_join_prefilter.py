"""The image prefilter of the semantic join: a fake prefilter, no model and no API."""

from pathlib import Path

import pandas as pd
import pytest

from aidm_semantic_query.api.sem_frame import SemFrame
from aidm_semantic_query.plan.operators import SemJoin
from aidm_semantic_query.sem_ops.sem_join import JoinStrategy, sem_join
from aidm_semantic_query.sem_ops.sem_join import core as join_core
from tests.client.fake_client import FakeClient
from tests.test_sem_join_classify import (
    CONDITION,
    LogoClient,
    airlines,
    make_client,
    make_images,
    pairs,
)

#: Taken at import time, before the autouse fixture replaces it.
REAL_LOAD = join_core._load_prefilter


class FakePrefilter:
    """Keeps a fixed set of images and records what it was asked."""

    def __init__(self, kept: set[str]) -> None:
        self.kept: set[str] = kept
        self.seen: list[tuple[list[str], list[str]]] = []
        self.top_ks: list[int | None] = []

    def keep(
        self, labels: list[str], paths: list[str], top_k: int | None = None
    ) -> set[str]:
        self.seen.append((labels, paths))
        self.top_ks.append(top_k)
        return self.kept


def use_as_auto(monkeypatch: pytest.MonkeyPatch, prefilter: FakePrefilter) -> None:
    monkeypatch.setattr(join_core, "_load_prefilter", lambda: prefilter)


def test_only_kept_images_reach_the_llm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    images: list[str] = make_images(tmp_path, 3)
    # The LLM would also match images[2], but the prefilter drops it.
    client: LogoClient = make_client({images[0]: ["Delta"], images[2]: ["Saudia"]})
    prefilter: FakePrefilter = FakePrefilter({images[0]})
    use_as_auto(monkeypatch, prefilter)

    result: pd.DataFrame = sem_join(
        airlines("Delta", "Saudia"),
        pd.DataFrame({"uri": images}),
        CONDITION,
        client,
        verify=False,
        strategy=JoinStrategy.CLASSIFY,
    )

    assert pairs(result) == [("Delta", "logo_0.png")]
    assert client.stats.calls == 1
    # Once, with every label and image a single time, not once per pair.
    assert prefilter.seen == [(["Delta", "Saudia"], images)]


def test_a_dataset_join_is_prefiltered_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    images: list[str] = make_images(tmp_path, 3)
    client: LogoClient = make_client({images[1]: ["Delta"], images[2]: ["Delta"]})
    use_as_auto(monkeypatch, FakePrefilter({images[1]}))

    result: pd.DataFrame = (
        SemFrame.from_frame(airlines("Delta", "Saudia"), client)
        .sem_join(
            SemFrame.from_frame(pd.DataFrame({"uri": images}), client),
            CONDITION,
            verify=False,
            strategy=JoinStrategy.CLASSIFY,
        )
        .execute()
    )

    assert pairs(result) == [("Delta", "logo_1.png")]
    assert client.stats.calls == 1


def test_sem_join_node_verifies_by_default() -> None:
    node: SemJoin = SemJoin(
        left_node=[], right_node=[], condition=CONDITION, client=FakeClient()
    )

    assert node.verify is True


@pytest.mark.parametrize("strategy", list(JoinStrategy)[:3])  # auto, nested, classify
def test_keeping_no_image_costs_no_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, strategy: JoinStrategy
) -> None:
    use_as_auto(monkeypatch, FakePrefilter(set()))
    images: list[str] = make_images(tmp_path, 2)
    client: FakeClient = FakeClient()

    result: pd.DataFrame = sem_join(
        airlines("Delta"),
        pd.DataFrame({"uri": images}),
        CONDITION,
        client,
        strategy=strategy,
        verify=True,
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
