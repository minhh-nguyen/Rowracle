"""The join of airline names with logo images that the sem_join tests share."""

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from rowracle.llm.client import Message
from rowracle.sem_ops.sem_join import JoinStrategy, sem_join
from rowracle.sem_ops.sem_join import core as join_core
from tests.support.fake_clients import FakeClient
from tests.support.images import data_url, write_png

CONDITION: str = "Does the image show the logo of {Airline}? {uri:image}"


def airlines(*names: str) -> pd.DataFrame:
    return pd.DataFrame({"Airline": list(names), "code": range(len(names))})


def make_images(directory: Path, count: int) -> list[str]:
    """Write ``count`` images. Each has its own width, so each has its own data URL."""
    return [
        str(write_png(directory / f"logo_{number}.png", width=8 + number))
        for number in range(count)
    ]


def join_logos(
    names: list[str],
    images: list[str],
    client: FakeClient,
    strategy: JoinStrategy = JoinStrategy.AUTO,
    verify: bool = False,
) -> pd.DataFrame:
    """Join the airlines (left) with the images (right) on ``CONDITION``."""
    return sem_join(
        airlines(*names),
        pd.DataFrame({"uri": images}),
        CONDITION,
        client,
        strategy=strategy,
        verify=verify,
    )


def pairs(result: pd.DataFrame) -> list[tuple[str, str]]:
    """Return the joined rows as (airline, image file name)."""
    return [
        (name, Path(uri).name) for name, uri in zip(result["Airline"], result["uri"])
    ]


def is_classify_request(messages: list[Message]) -> bool:
    """Tell a request that lists candidate labels from any other request."""
    return "Candidates: " in messages[0]["content"]


class LogoClient(FakeClient):
    """Says which candidates an image shows, looked up by the image itself.

    The prompt holds the encoded image, not its file name.
    """

    def __init__(self, airlines_by_path: dict[str, list[str]]) -> None:
        super().__init__()
        self.airlines_by_url: dict[str, list[str]] = {
            data_url(Path(path)): shown for path, shown in airlines_by_path.items()
        }

    def reply(self, messages: list[Message]) -> str:
        image_url: str = messages[1]["content"][1]["image_url"]["url"]
        candidates: list[str] = re.findall(
            r"'([^']+)'", messages[0]["content"].split("Candidates: ")[1]
        )
        shown: list[str] = self.airlines_by_url.get(image_url, [])
        return json.dumps({name: name in shown for name in candidates})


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

    def scores(self, labels: list[str], paths: list[str]) -> np.ndarray:
        kept: list[float] = [float(path in self.kept) for path in paths]
        return np.array([kept for _ in labels])


def use_prefilter(monkeypatch: pytest.MonkeyPatch, prefilter: FakePrefilter) -> None:
    """Make sem_join load ``prefilter`` instead of SigLIP."""
    monkeypatch.setattr(join_core, "_load_prefilter", lambda: prefilter)
