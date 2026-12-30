"""Ask the model which settings to use for one text x image semantic join.

One request shows the condition, statistics of all rows of both tables (and of the local
model's label x image similarities, if there is one) and a few random labels and images, and
the model returns the strategy and the SigLIP ``top_k``. Verify follows a fixed rule: on
after ``image_caption``, off after ``classify``. The choice is made while the plan runs, because only then are the rows of both sides known.

It is on by default; ``Rowracle.execute(optimize_joins=False)`` turns it off. Known limit: on
joins that were not used to write the prompt, a fixed ``classify`` setting scored higher than
the model's choices (docs/join-optimization.md).
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from rowracle.llm.client import LLMClient, Message
from rowracle.llm.type import ReasoningEffort
from rowracle.sem_ops.common import (
    chat_messages,
    complete_with_retry,
    encode_image,
    strip_code_fence,
    text_part,
    validate_image_columns,
)
from rowracle.sem_ops.sem_join import (
    JoinStrategy,
    local_prefilter,
    text_image_columns,
)
from rowracle.sem_ops.siglip_prefilter import SiglipPrefilter

EFFORT: ReasoningEffort = ReasoningEffort.HIGH
#: Random rows shown to the model; the statistics describe all rows.
LABEL_SAMPLE_SIZE: int = 5
IMAGE_SAMPLE_SIZE: int = 2
#: Schema columns listed per table.
MAX_SCHEMA_COLUMNS: int = 8
#: A fixed seed gives the same sample, so a rerun is answered from the API cache.
SAMPLE_SEED: int = 0

STRATEGIES: dict[str, JoinStrategy] = {
    strategy.value: strategy
    for strategy in (JoinStrategy.IMAGE_CAPTION, JoinStrategy.CLASSIFY)
}
TOP_KS: tuple[int | None, ...] = (5, 10, 20, None)

#: v3. Frozen: the measured results belong to exactly this text.
SELECTOR_PROMPT: str = """\
You are the optimizer of a semantic join between a table of text labels and a table of \
images. A pair (label, image) belongs to the result if the condition is true for it. \
Choose the settings with precision and recall of at least 0.9 at the lowest cost.

The user message holds statistics of all rows, computed without a language model, and a \
few random labels and images. Some statistics come from a small local model that scores \
how similar each label text is to each image; they are missing if there is no such model.
- "Images kept by top_k": distinct images that remain for each top_k of step 4.
- "Mean gap": best minus median similarity over the images, averaged over the labels. A \
larger gap means the best images of a label stand out more.
- "Best similarity of an image": percentiles, over the images, of the highest similarity \
of an image to any label.
The similarities are not probabilities and have no fixed scale.

Answer these questions in order.

1. label_kind: what does a label say about an image?
- "name": it identifies one specific entity, such as a person, place, organisation or work.
- "attribute": it describes a property or category that many different entities share.

2. matches_per_label: how many of the images match one label, on average? Many images may \
match no label at all. A negated condition usually matches most images.

3. strategy:
- "image_caption": one request per image asks for the name of the entity shown, without \
showing the labels. Then the names are compared with the labels as text. Strong for \
names: the model recognises an entity or reads its name in the image, and an image of \
another entity gets another name and matches nothing. Weak for attributes: the name of an \
entity does not state its properties.
- "classify": one request per image shows the image and all labels, and the model marks \
every label as true or false. Strong for attributes, which can be compared side by side. \
Weak for names when many images match no label: the model tends to pick a label anyway.

4. top_k: before any request, a small local model ranks the images by their similarity to \
the text of each label. An image that is not among the top_k of at least one label is \
dropped, and its matches are lost. null keeps every image. Allowed: 5, 10, 20, null.
- Names with few matches per label: use the smallest top_k that is at least twice \
matches_per_label. This saves most requests.
- Attributes with many matches per label, and every negated condition: use null.

5. verify: true asks one more request for every pair found, and removes the pairs that \
fail. It raises precision, never recall. Pairs found are about labels times \
matches_per_label. Use true if the strategy may accept wrong pairs. Use false if most \
pairs are true anyway, because then it only adds cost.

Return only a JSON object with these keys, in this order:
{"label_kind": "...", "matches_per_label": <number>, \
"reason": "<one or two sentences>", "strategy": "...", "top_k": ..., "verify": ...}"""

FORMAT_REMINDER: str = (
    "Return only the JSON object with exactly the requested keys, using only the "
    "allowed values."
)


@dataclass(frozen=True)
class JoinSettings:
    """The settings of one join; ``top_k`` None means no SigLIP prefilter."""

    strategy: JoinStrategy
    top_k: int | None
    verify: bool
    label_kind: str = ""
    matches_per_label: str = ""
    reason: str = ""


def _parse_settings(answer: str) -> JoinSettings | None:
    """Return the settings in a JSON answer, or None if one is missing or not allowed."""
    try:
        parsed: Any = json.loads(strip_code_fence(answer))
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict) or "top_k" not in parsed:
        return None
    strategy: Any = parsed.get("strategy")
    top_k: Any = parsed["top_k"]
    if (
        not isinstance(strategy, str)
        or strategy not in STRATEGIES
        or isinstance(top_k, bool)
        or top_k not in TOP_KS
    ):
        return None
    return JoinSettings(
        strategy=STRATEGIES[strategy],
        top_k=top_k,
        # The prompt still asks for verify, but the answer is ignored: verify repairs
        # the wrong matches of image_caption and adds little after classify.
        verify=STRATEGIES[strategy] == JoinStrategy.IMAGE_CAPTION,
        label_kind=str(parsed.get("label_kind", "")),
        matches_per_label=str(parsed.get("matches_per_label", "")),
        reason=str(parsed.get("reason", "")),
    )


def selector_messages(
    left_df: pd.DataFrame,
    right_df: pd.DataFrame,
    condition: str,
    seed: int = SAMPLE_SEED,
) -> list[Message] | None:
    """Describe one join to the model: statistics of all rows and a small random sample.

    Return None if the join is not one text column x one image column, or if a side has
    no value.
    """
    columns: tuple[str, str] | None = text_image_columns(
        list(left_df.columns), list(right_df.columns), condition
    )
    if columns is None:
        return None
    label_column, image_column = columns
    label_side, image_side = (
        (left_df, right_df) if label_column in left_df.columns else (right_df, left_df)
    )
    # The same values in the same order as the prefilter gets them in sem_join.
    labels: pd.Series = pd.Series(
        label_side[label_column].dropna().astype(str).drop_duplicates()
    )
    image_paths: pd.Series = pd.Series(
        image_side[image_column].dropna().drop_duplicates()
    )
    if labels.empty or image_paths.empty:
        return None
    validate_image_columns(image_side, frozenset({image_column}))

    sampled_labels: list[str] = labels.sample(
        min(LABEL_SAMPLE_SIZE, len(labels)), random_state=seed
    ).tolist()
    sampled_images: list[str] = image_paths.sample(
        min(IMAGE_SAMPLE_SIZE, len(image_paths)), random_state=seed
    ).tolist()
    lengths: pd.Series = labels.str.len()
    lines: list[str] = [
        f"Condition: {condition}",
        _table_line("Label table", label_side),
        _table_line("Image table", image_side),
        f"Distinct labels: {len(labels)}",
        (
            "Label length in characters, min/median/max: "
            f"{lengths.min()}/{lengths.median():.0f}/{lengths.max()}"
        ),
        f"Distinct images: {len(image_paths)}",
        *_similarity_lines(labels.tolist(), image_paths.tolist()),
        f"Random labels: {json.dumps(sampled_labels, ensure_ascii=False)}",
        f"{len(sampled_images)} random images are attached.",
    ]
    return chat_messages(
        SELECTOR_PROMPT,
        [
            text_part("\n".join(lines)),
            *(encode_image(Path(path)) for path in sampled_images),
        ],
    )


def _table_line(name: str, table: pd.DataFrame) -> str:
    """Return the row count and the column types of one table."""
    columns: list[str] = [
        f"{column} ({dtype})" for column, dtype in table.dtypes.items()
    ]
    if len(columns) > MAX_SCHEMA_COLUMNS:
        hidden: int = len(columns) - MAX_SCHEMA_COLUMNS
        columns = [*columns[:MAX_SCHEMA_COLUMNS], f"and {hidden} more"]
    return f"{name}: {len(table)} rows; columns: {', '.join(columns)}"


def _similarity_lines(labels: list[str], paths: list[str]) -> list[str]:
    """Return what the local model sees in this join, or nothing if there is none."""
    prefilter: SiglipPrefilter | None = local_prefilter()
    if prefilter is None:
        return []
    kept: str = ", ".join(
        f"{top_k} -> {len(prefilter.keep(labels, paths, top_k=top_k))}"
        for top_k in TOP_KS
        if top_k is not None
    )
    similarity: np.ndarray = prefilter.scores(labels, paths)
    gap: float = float(np.mean(similarity.max(axis=1) - np.median(similarity, axis=1)))
    low, middle, high = np.quantile(similarity.max(axis=0), [0.1, 0.5, 0.9])
    return [
        f"Images kept by top_k: {kept}",
        f"Mean gap between a label's best and median similarity: {gap:.3f}",
        (
            "Best similarity of an image over all labels, 10th/50th/90th percentile: "
            f"{low:.3f}/{middle:.3f}/{high:.3f}"
        ),
    ]


def choose_join_settings(
    left_df: pd.DataFrame,
    right_df: pd.DataFrame,
    condition: str,
    client: LLMClient,
) -> JoinSettings | None:
    """Return the model's settings for this join, or None to keep the defaults.

    None means the join is not one text column x one image column, a side has no value,
    or no answer was usable.
    """
    messages: list[Message] | None = selector_messages(left_df, right_df, condition)
    if messages is None:
        return None
    return complete_with_retry(
        client,
        messages,
        _parse_settings,
        FORMAT_REMINDER,
        "join settings",
        reasoning_effort=EFFORT,
    )
