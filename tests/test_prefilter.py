"""SiglipPrefilter's ranking logic, with a fake model (no download, no API)."""

from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from aidm_semantic_query.sem_ops.prefilter import SiglipPrefilter, on_white

torch: Any = pytest.importorskip("torch")
transformers: Any = pytest.importorskip("transformers")

#: A label's score for an image is the value of this colour channel.
CHANNEL: dict[str, int] = {"red": 0, "green": 1}


class FakeProcessor:
    def __call__(
        self, text: list[str], images: list[Image.Image], **_: object
    ) -> dict[str, Any]:
        return {"labels": text, "pixels": [image.getpixel((0, 0)) for image in images]}


class FakeModel:
    def __call__(self, labels: list[str], pixels: list[tuple[int, ...]]) -> Any:
        scores: list[list[float]] = [
            [float(pixel[CHANNEL[label]]) for pixel in pixels] for label in labels
        ]

        class Output:
            logits_per_text: Any = torch.tensor(scores)

        return Output()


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
