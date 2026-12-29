"""Image-caption join: caption each image once, then join captions with labels."""

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient
from aidm_semantic_query.sem_ops.common import COLUMN_PATTERN
from aidm_semantic_query.sem_ops.sem_filter import sem_filter
from aidm_semantic_query.sem_ops.sem_join import classify
from aidm_semantic_query.sem_ops.sem_map import sem_map

#: SigLIP images kept per label. Captioning costs one request per image, so it can
#: afford more than classify; 10 was measured on q2a and q7 only.
IMAGE_CAPTION_TOP_K: int = 10

#: Above this many (label, caption) pairs the match step asks about many labels at once.
#: Pair by pair finds more (q2a) but costs one request each (about 4000 on q7).
#: 500 was chosen after seeing those two queries only.
MAX_PAIRWISE_MATCHES: int = 500

CAPTION_COLUMN: str = "_join_caption"


def join_image_caption(
    unique_pairs: pd.DataFrame,
    label_column: str,
    image_column: str,
    condition: str,
    client: LLMClient,
) -> pd.DataFrame:
    """Return the rows of ``unique_pairs`` that match, captioning each image once."""
    images: pd.DataFrame = unique_pairs.loc[:, [image_column]].drop_duplicates()
    captioned_images: pd.DataFrame = sem_map(
        images,
        _image_caption_instruction(condition, image_column),
        client,
        {CAPTION_COLUMN: "name of the entity shown, or unknown"},
    )
    captions: pd.Series = pd.Series(captioned_images[CAPTION_COLUMN])
    is_known: pd.Series = captions.notna() & (
        captions.astype(str).str.strip().str.lower() != "unknown"
    )
    known_images: pd.DataFrame = captioned_images.loc[is_known]

    labels: pd.DataFrame = unique_pairs.loc[:, [label_column]].drop_duplicates()
    label_captions: pd.DataFrame = labels.dropna().merge(
        known_images.loc[:, [CAPTION_COLUMN]].drop_duplicates(), how="cross"
    )
    matched_captions: pd.DataFrame = _match_captions(
        label_captions,
        label_column,
        _caption_match_condition(condition, image_column, CAPTION_COLUMN),
        client,
    )
    matched_images: pd.DataFrame = matched_captions.merge(
        known_images, on=CAPTION_COLUMN
    )
    return unique_pairs.merge(
        matched_images[[label_column, image_column]],
        on=[label_column, image_column],
    )


def _match_captions(
    label_captions: pd.DataFrame,
    label_column: str,
    match_condition: str,
    client: LLMClient,
) -> pd.DataFrame:
    """Return the (label, caption) pairs that match, batched when there are many."""
    if len(label_captions) <= MAX_PAIRWISE_MATCHES:
        return sem_filter(label_captions, match_condition, client)
    return classify.join_classify(
        label_captions, label_column, [CAPTION_COLUMN], match_condition, client
    )


def _image_caption_instruction(condition: str, image_column: str) -> str:
    """Return the ``sem_map`` instruction that captions one image for ``condition``."""
    claim: str = COLUMN_PATTERN.sub(
        lambda match: "(the image)" if match[1] == image_column else match[1], condition
    )
    placeholder: str = "{" + image_column + ":image}"
    return (
        "Identify what this image shows, as far as it is needed to decide this "
        f"statement: «{claim}». "
        "Name the entity shown, using any text in the image. "
        "If the image is not the kind of thing the statement asks about, or no text or "
        "well-known mark in it identifies which one it is, answer unknown. "
        f"Image: {placeholder}"
    )


def _caption_match_condition(
    condition: str, image_column: str, caption_column: str
) -> str:
    """Return ``condition`` with the image replaced by its caption."""
    placeholder: str = "{" + image_column + ":image}"
    replacement: str = "(description of the image) {" + caption_column + "}"
    return condition.replace(placeholder, replacement)
