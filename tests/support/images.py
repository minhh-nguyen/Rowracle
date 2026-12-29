"""Small, real image files for tests: the encoder decodes them."""

import base64
from pathlib import Path

import cv2
import numpy as np

from aidm_semantic_query.sem_ops.common import encode_image


def write_png(path: Path, width: int = 8, height: int = 8) -> Path:
    """Write a valid black PNG of the given size and return its path."""
    image: np.ndarray = np.zeros((height, width, 3), dtype=np.uint8)
    encoded, buffer = cv2.imencode(".png", image)
    assert encoded
    path.write_bytes(buffer.tobytes())
    return path


def data_url(path: Path) -> str:
    """Return the data URL the engine sends to the model for this image."""
    return encode_image(path)["image_url"]["url"]


def sent_size(path: Path) -> tuple[int, int]:
    """Return (width, height) of the image as the model receives it."""
    payload: bytes = base64.b64decode(data_url(path).split(",", 1)[1])
    decoded: np.ndarray | None = cv2.imdecode(
        np.frombuffer(payload, np.uint8), cv2.IMREAD_COLOR
    )
    assert decoded is not None
    height, width = decoded.shape[:2]
    return int(width), int(height)
