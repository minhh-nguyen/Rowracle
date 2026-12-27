"""The image prefilter of the semantic join: a fake prefilter, no model and no API."""

from pathlib import Path

import pandas as pd
import pytest

from aidm_semantic_query.api.dataset import Dataset
from aidm_semantic_query.plan.node import SemJoin
from aidm_semantic_query.sem_ops.join import JoinStrategy, sem_join
from tests.client.fake_client import FakeClient
from tests.test_sem_join_classify import (
    CONDITION,
    LogoClient,
    airlines,
    make_client,
    make_images,
    pairs,
)


class FakePrefilter:
    """Keeps a fixed set of images and records what it was asked."""

    def __init__(self, kept: set[str]) -> None:
        self.kept: set[str] = kept
        self.seen: list[tuple[list[str], list[str]]] = []

    def keep(self, labels: list[str], paths: list[str]) -> set[str]:
        self.seen.append((labels, paths))
        return self.kept


def test_only_kept_images_reach_the_llm(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 3)
    # The LLM would also match images[2], but the prefilter drops it.
    client: LogoClient = make_client({images[0]: ["Delta"], images[2]: ["Saudia"]})
    prefilter: FakePrefilter = FakePrefilter({images[0]})

    result: pd.DataFrame = sem_join(
        airlines("Delta", "Saudia"),
        pd.DataFrame({"uri": images}),
        CONDITION,
        client,
        prefilter=prefilter,
    )

    assert pairs(result) == [("Delta", "logo_0.png")]
    assert client.stats.calls == 1
    # Once, with every label and image a single time, not once per pair.
    assert prefilter.seen == [(["Delta", "Saudia"], images)]


def test_dataset_passes_the_prefilter_down_to_the_join(tmp_path: Path) -> None:
    images: list[str] = make_images(tmp_path, 3)
    client: LogoClient = make_client({images[1]: ["Delta"], images[2]: ["Delta"]})
    prefilter: FakePrefilter = FakePrefilter({images[1]})

    result: pd.DataFrame = (
        Dataset.from_frame(airlines("Delta", "Saudia"), client)
        .sem_join(
            Dataset.from_frame(pd.DataFrame({"uri": images}), client),
            CONDITION,
            prefilter=prefilter,
        )
        .execute()
    )

    assert pairs(result) == [("Delta", "logo_1.png")]
    assert client.stats.calls == 1
    assert len(prefilter.seen) == 1


def test_sem_join_node_does_not_verify_by_default() -> None:
    node: SemJoin = SemJoin(
        left_node=[], right_node=[], condition=CONDITION, client=FakeClient()
    )

    assert node.verify is False
    assert node.prefilter is None


@pytest.mark.parametrize("strategy", list(JoinStrategy)[:3])  # auto, nested, classify
def test_keeping_no_image_costs_no_request(
    tmp_path: Path, strategy: JoinStrategy
) -> None:
    images: list[str] = make_images(tmp_path, 2)
    client: FakeClient = FakeClient()

    result: pd.DataFrame = sem_join(
        airlines("Delta"),
        pd.DataFrame({"uri": images}),
        CONDITION,
        client,
        strategy=strategy,
        verify=True,
        prefilter=FakePrefilter(set()),
    )

    assert result.empty
    assert result.columns.tolist() == ["Airline", "code", "uri"]
    assert client.stats.calls == 0


def test_prefilter_on_a_text_join_raises_before_any_request() -> None:
    client: FakeClient = FakeClient()
    cities: pd.DataFrame = pd.DataFrame({"city": ["Berlin"]})

    with pytest.raises(ValueError):
        sem_join(
            airlines("Delta"),
            cities,
            "{Airline} flies to {city}",
            client,
            prefilter=FakePrefilter(set()),
        )

    assert client.stats.calls == 0
