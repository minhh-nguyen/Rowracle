from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image

if TYPE_CHECKING:
    import torch

MODEL_NAME: str = "google/siglip-base-patch16-224"


def on_white(path: Path) -> Image.Image:
    """Flatten transparency onto white, so dark logos stay visible."""
    rgba: Image.Image = Image.open(path).convert("RGBA")
    white: Image.Image = Image.new("RGBA", rgba.size, "white")
    return Image.alpha_composite(white, rgba).convert("RGB")


class SiglipPrefilter:
    def __init__(self, top_k: int = 10) -> None:
        if top_k < 1:
            raise ValueError(f"top_k must be at least 1, got {top_k}")

        self.top_k: int = top_k
        from transformers import AutoModel, AutoProcessor

        # Any: the Auto classes are factories, so their names are not the model types.
        self.model: Any = AutoModel.from_pretrained(MODEL_NAME)
        self.processor: Any = AutoProcessor.from_pretrained(MODEL_NAME)

    def keep(
        self, labels: list[str], paths: list[str], top_k: int | None = None
    ) -> set[str]:
        """Return the paths worth sending to the LLM for at least one label."""
        import torch
        from torch.nn.functional import normalize

        if top_k is None:
            top_k = self.top_k

        if top_k < 1:
            raise ValueError(f"top_k must be at least 1, got {top_k}")

        if not labels or not paths:
            return set()

        # The labels are the same for every image batch, so encode them once.
        text_inputs: Any = self.processor(
            text=labels, padding="max_length", truncation=True, return_tensors="pt"
        )
        with torch.inference_mode():
            label_vectors: torch.Tensor = normalize(
                self.model.get_text_features(**text_inputs).pooler_output, dim=-1
            )

        # Cosine similarity, shape (number of labels, number of images).
        image_tensor: torch.Tensor = self._encode_images(paths)
        scores: torch.Tensor = label_vectors @ image_tensor.T
        k: int = min(top_k, len(paths))
        indices: list[int] = torch.topk(scores, k=k, dim=1).indices.flatten().tolist()

        return {paths[index] for index in indices}

    def _encode_images(self, paths: list[str]) -> torch.Tensor:
        """Return one normalized vector per image, shape (len(paths), dimension)."""
        import torch
        from torch.nn.functional import normalize

        image_vectors: list[torch.Tensor] = []
        batch_size: int = 16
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

        return torch.cat(image_vectors)

    def keep_pairs(
        self, left_paths: list[str], right_paths: list[str], top_k: int | None = None
    ) -> set[tuple[str, str]]:
        """Return the (left, right) pairs worth sending to the LLM."""
        import torch

        if top_k is None:
            top_k = self.top_k

        if top_k < 1:
            raise ValueError(f"top_k must be at least 1, got {top_k}")

        if len(left_paths) == 0 or len(right_paths) == 0:
            return set()

        left_tensor: torch.Tensor = self._encode_images(left_paths)
        # A self-join has the same images on both sides, so encode them once.
        right_tensor: torch.Tensor = (
            left_tensor
            if right_paths == left_paths
            else self._encode_images(right_paths)
        )
        scores: torch.Tensor = left_tensor @ right_tensor.T
        # An image is always most similar to itself; keep it from taking a top-k slot.
        for i_left, left_path in enumerate(left_paths):
            for i_right, right_path in enumerate(right_paths):
                if left_path == right_path:
                    scores[i_left, i_right] = float("-inf")

        k: int = min(top_k, len(right_paths))
        best: list[list[int]] = torch.topk(scores, k=k, dim=1).indices.tolist()

        # topk still returns a -inf cell when k reaches the number of right images.
        pairs: set[tuple[str, str]] = {
            (left_path, right_paths[i_right])
            for left_path, row in zip(left_paths, best, strict=True)
            for i_right in row
            if left_path != right_paths[i_right]
        }
        # The condition may be symmetric ("same colour"), so ask both directions.
        pairs |= {(right_path, left_path) for left_path, right_path in pairs}
        # Without SigLIP the join asks about identical images too, so keep them.
        pairs |= {(path, path) for path in set(left_paths) & set(right_paths)}
        return pairs
