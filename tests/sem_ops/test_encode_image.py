"""encode_image: a JPEG data URL, downscaled to IMAGE_MAX_SIDE, or an error."""

from pathlib import Path

import pytest

from aidm_semantic_query.sem_ops.common import (
    IMAGE_MAX_SIDE,
    ImageContent,
    encode_image,
)
from tests.support.images import sent_size, write_png


def test_png_is_encoded_as_jpeg_data_url(tmp_path: Path) -> None:
    image_path: Path = write_png(tmp_path / "zebra.png", 8, 8)

    part: ImageContent = encode_image(image_path)

    assert part["type"] == "image_url"
    assert part["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert sent_size(image_path) == (8, 8)


def test_large_image_is_shrunk_to_max_side(tmp_path: Path) -> None:
    image_path: Path = write_png(
        tmp_path / "wide.png", IMAGE_MAX_SIDE * 2, IMAGE_MAX_SIDE
    )

    assert sent_size(image_path) == (IMAGE_MAX_SIDE, IMAGE_MAX_SIDE // 2)


def test_small_image_is_not_enlarged(tmp_path: Path) -> None:
    image_path: Path = write_png(tmp_path / "tiny.png", 40, 30)

    assert sent_size(image_path) == (40, 30)


def test_text_file_is_rejected(tmp_path: Path) -> None:
    text_path: Path = tmp_path / "notes.txt"
    text_path.write_text("hello")

    with pytest.raises(ValueError):
        encode_image(text_path)


def test_file_without_extension_is_rejected(tmp_path: Path) -> None:
    # No suffix means mimetypes cannot guess an image type
    bare_path: Path = tmp_path / "image"
    bare_path.write_bytes(b"\x89PNG fake")

    with pytest.raises(ValueError):
        encode_image(bare_path)


def test_undecodable_image_raises(tmp_path: Path) -> None:
    image_path: Path = tmp_path / "broken.png"
    image_path.write_bytes(b"\x89PNG fake")
    with pytest.raises(ValueError, match="cannot decode"):
        encode_image(image_path)
