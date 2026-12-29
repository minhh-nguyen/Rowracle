"""SiglipPrefilter's ranking logic, with a fake model (no download, no API)."""

import math
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image

from rowracle.sem_ops.siglip_prefilter import SiglipPrefilter, on_white

torch: Any = pytest.importorskip("torch")
transformers: Any = pytest.importorskip("transformers")

#: A label's score for an image is the value of this colour channel.
CHANNEL: dict[str, int] = {"red": 0, "green": 1}


class FakeProcessor:
    def __call__(
        self,
        text: list[str] | None = None,
        images: list[Image.Image] | None = None,
        **_: object,
    ) -> dict[str, Any]:
        if text is not None:
            return {"labels": text}
        return {"pixels": [image.getpixel((0, 0)) for image in images or []]}


class FakeModel:
    def __init__(self) -> None:
        self.text_calls: int = 0

    def get_text_features(self, labels: list[str]) -> SimpleNamespace:
        self.text_calls += 1
        vectors: list[list[float]] = [
            [float(CHANNEL[label] == axis) for axis in range(3)] for label in labels
        ]
        return SimpleNamespace(pooler_output=torch.tensor(vectors))

    def get_image_features(self, pixels: list[tuple[int, ...]]) -> SimpleNamespace:
        # The third value gives every image the same length, so normalizing keeps the order.
        vectors: list[list[float]] = [
            [float(red), float(green), math.sqrt(300**2 - red**2 - green**2)]
            for red, green, _ in pixels
        ]
        return SimpleNamespace(pooler_output=torch.tensor(vectors))


@pytest.fixture(autouse=True)
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        transformers.AutoModel, "from_pretrained", lambda _: FakeModel()
    )
    monkeypatch.setattr(
        transformers.AutoProcessor, "from_pretrained", lambda _: FakeProcessor()
    )


def make_images(folder: Path) -> list[str]:
    """40 images, so that there are several batches; the best ones are not first."""
    paths: list[str] = []
    for number in range(40):
        path: Path = folder / f"{number:02}.png"
        Image.new(
            "RGB", (2, 2), (number, 39 - number if number != 20 else 200, 0)
        ).save(path)
        paths.append(str(path))
    return paths


def test_keeps_the_union_of_each_labels_best_images(tmp_path: Path) -> None:
    paths: list[str] = make_images(tmp_path)

    kept: set[str] = SiglipPrefilter(top_k=2).keep(["red", "green"], paths)

    assert {Path(path).name for path in kept} == {
        "39.png",
        "38.png",
        "20.png",
        "00.png",
    }


def test_labels_are_encoded_once_for_all_image_batches(tmp_path: Path) -> None:
    prefilter: SiglipPrefilter = SiglipPrefilter(top_k=2)

    prefilter.keep(["red", "green"], make_images(tmp_path))  # 40 images, 3 batches

    assert prefilter.model.text_calls == 1


def test_top_k_larger_than_the_images_keeps_them_all(tmp_path: Path) -> None:
    paths: list[str] = make_images(tmp_path)[:3]

    assert SiglipPrefilter(top_k=10).keep(["red"], paths) == set(paths)


def test_no_labels_or_no_images_keeps_nothing() -> None:
    assert SiglipPrefilter().keep([], ["a.png"]) == set()
    assert SiglipPrefilter().keep(["red"], []) == set()


def test_top_k_below_one_is_rejected() -> None:
    with pytest.raises(ValueError, match="top_k"):
        SiglipPrefilter(top_k=0)


def test_transparent_pixels_become_white(tmp_path: Path) -> None:
    path: Path = tmp_path / "clear.png"
    Image.new("RGBA", (2, 2), (0, 0, 0, 0)).save(path)

    assert on_white(path).getpixel((0, 0)) == (255, 255, 255)


def test_top_k_of_one_call_overrides_the_instance(tmp_path: Path) -> None:
    paths: list[str] = make_images(tmp_path)
    prefilter: SiglipPrefilter = SiglipPrefilter(top_k=2)

    assert len(prefilter.keep(["red"], paths, top_k=4)) == 4
    assert len(prefilter.keep(["red"], paths)) == 2


def make_colors(folder: Path) -> list[str]:
    """Two reds, then two greens: each image's closest neighbour has its colour."""
    colors: list[tuple[int, int, int]] = [
        (200, 0, 0),
        (190, 0, 0),
        (0, 200, 0),
        (0, 190, 0),
    ]
    paths: list[str] = []
    for number, color in enumerate(colors):
        path: Path = folder / f"color_{number}.png"
        Image.new("RGB", (2, 2), color).save(path)
        paths.append(str(path))
    return paths


def test_pairs_are_the_closest_other_image_and_the_image_itself(tmp_path: Path) -> None:
    red, dark_red, green, dark_green = paths = make_colors(tmp_path)

    kept: set[tuple[str, str]] = SiglipPrefilter(top_k=1).keep_pairs(paths, paths)

    assert kept == {
        (red, dark_red),
        (dark_red, red),
        (green, dark_green),
        (dark_green, green),
    } | {(path, path) for path in paths}


def test_a_chosen_pair_is_kept_in_both_directions(tmp_path: Path) -> None:
    red, dark_red, green, _ = make_colors(tmp_path)

    # dark_red only chooses red, but red's side must still be asked.
    kept: set[tuple[str, str]] = SiglipPrefilter(top_k=1).keep_pairs(
        [dark_red], [red, green]
    )

    assert kept == {(dark_red, red), (red, dark_red)}


def test_no_images_on_one_side_keeps_no_pair() -> None:
    assert SiglipPrefilter().keep_pairs([], ["a.png"]) == set()
    assert SiglipPrefilter().keep_pairs(["a.png"], []) == set()


def test_pair_top_k_below_one_is_rejected() -> None:
    with pytest.raises(ValueError, match="top_k"):
        SiglipPrefilter().keep_pairs(["a.png"], ["b.png"], top_k=0)


def test_a_self_join_encodes_the_images_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths: list[str] = make_colors(tmp_path)
    prefilter: SiglipPrefilter = SiglipPrefilter(top_k=1)
    encoded: list[list[str]] = []
    encode: Callable[[list[str]], Any] = prefilter._encode_images

    def record(batch: list[str]) -> Any:
        encoded.append(batch)
        return encode(batch)

    monkeypatch.setattr(prefilter, "_encode_images", record)

    prefilter.keep_pairs(paths, list(paths))

    assert encoded == [paths]
