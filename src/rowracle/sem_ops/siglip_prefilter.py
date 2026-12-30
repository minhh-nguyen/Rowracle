from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

MODEL_NAME: str = "google/siglip-base-patch16-224"


def on_white(path: Path) -> Image.Image:
    """Flatten transparency onto white, so dark logos stay visible."""
    rgba: Image.Image = Image.open(path).convert("RGBA")
    white: Image.Image = Image.new("RGBA", rgba.size, "white")
    return Image.alpha_composite(white, rgba).convert("RGB")


class SiglipPrefilter:
    def __init__(self, top_k: int = 10, allow_download: bool = False) -> None:
        """Load the model; without ``allow_download`` only from the local cache."""
        if top_k < 1:
            raise ValueError(f"top_k must be at least 1, got {top_k}")

        self.top_k: int = top_k
        from transformers import AutoModel, AutoProcessor

        # Any: the Auto classes are factories, so their names are not the model types.
        self.model: Any = AutoModel.from_pretrained(
            MODEL_NAME, local_files_only=not allow_download
        )
        self.processor: Any = AutoProcessor.from_pretrained(
            MODEL_NAME, local_files_only=not allow_download
        )
        # The last similarity tensor: the join settings selector and the join that
        # follows it ask for the same one.
        self.last: tuple[tuple[tuple[str, ...], tuple[str, ...]], Any] | None = None

    def keep(
        self, labels: list[str], paths: list[str], top_k: int | None = None
    ) -> set[str]:
        """Return the paths worth sending to the LLM for at least one label."""
        import torch

        if top_k is None:
            top_k = self.top_k

        if top_k < 1:
            raise ValueError(f"top_k must be at least 1, got {top_k}")

        if not labels or not paths:
            return set()

        k: int = min(top_k, len(paths))
        similarity: Any = self._cosine_similarity(labels, paths)
        indices: list[int] = (
            torch.topk(similarity, k=k, dim=1).indices.flatten().tolist()
        )

        return {paths[index] for index in indices}

    def scores(self, labels: list[str], paths: list[str]) -> np.ndarray:
        """Cosine similarity of every label with every image, shape (labels, images)."""
        return self._cosine_similarity(labels, paths).numpy()

    def _cosine_similarity(self, labels: list[str], paths: list[str]) -> Any:
        """Return the similarity tensor, computed once for the same labels and paths."""
        key: tuple[tuple[str, ...], tuple[str, ...]] = (tuple(labels), tuple(paths))
        if self.last is not None and self.last[0] == key:
            return self.last[1]

        import torch
        from torch.nn.functional import normalize

        image_vectors: list[Any] = []
        batch_size: int = 16

        # The labels are the same for every image batch, so encode them once.
        text_inputs: Any = self.processor(
            text=labels, padding="max_length", truncation=True, return_tensors="pt"
        )
        with torch.inference_mode():
            label_vectors: Any = normalize(
                self.model.get_text_features(**text_inputs).pooler_output, dim=-1
            )

        for start in range(0, len(paths), batch_size):
            batch: list[str] = paths[start : start + batch_size]
            images: list[Image.Image] = [on_white(Path(path)) for path in batch]

            image_inputs: Any = self.processor(images=images, return_tensors="pt")
            with torch.inference_mode():
                image_vectors.append(
                    normalize(
                        self.model.get_image_features(**image_inputs).pooler_output,
                        dim=-1,
                    )
                )

        # Cosine similarity, shape (number of labels, number of images).
        self.last = (key, label_vectors @ torch.cat(image_vectors).T)
        return self.last[1]
