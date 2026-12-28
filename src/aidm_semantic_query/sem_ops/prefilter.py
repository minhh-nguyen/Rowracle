from pathlib import Path
from typing import Any, Protocol

from PIL import Image

MODEL_NAME: str = "google/siglip-base-patch16-224"


class ImagePrefilter(Protocol):
    def keep(
        self, labels: list[str], paths: list[str], top_k: int | None = None
    ) -> set[str]:
        """Return the paths worth sending to the LLM for at least one label."""
        ...


def on_white(path: Path) -> Image.Image:
    """Flatten transparency onto white, so dark logos stay visible."""
    rgba: Image.Image = Image.open(path).convert("RGBA")
    white: Image.Image = Image.new("RGBA", rgba.size, "white")
    return Image.alpha_composite(white, rgba).convert("RGB")


class SiglipPrefilter:
    def __init__(self, top_k: int = 5) -> None:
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
        import torch

        if top_k is None:
            top_k = self.top_k

        if top_k < 1:
            raise ValueError(f"top_k must be at least 1, got {top_k}")

        if not labels or not paths:
            return set()

        batch_scores: list[Any] = []
        batch_size: int = 16

        for start in range(0, len(paths), batch_size):
            batch: list[str] = paths[start : start + batch_size]
            images: list[Image.Image] = [on_white(Path(path)) for path in batch]

            inputs: Any = self.processor(
                text=labels,
                images=images,
                padding="max_length",
                truncation=True,
                return_tensors="pt",
            )

            with torch.inference_mode():
                outputs: Any = self.model(**inputs)

            # Shape: (number of labels, number of images in this batch)
            batch_scores.append(outputs.logits_per_text)

        scores: Any = torch.cat(batch_scores, dim=1)
        k: int = min(top_k, len(paths))
        indices: list[int] = torch.topk(scores, k=k, dim=1).indices.flatten().tolist()

        return {paths[index] for index in indices}
