"""``sem_join``: validate the input, prefilter images, and run one strategy.

AUTO picks image_caption for one text column against one image column. Otherwise
it picks between nested and classify, whichever needs fewer requests.
"""

import functools
import logging
from enum import Enum

import pandas as pd

from rowracle.llm.client import LLMClient
from rowracle.sem_ops.common import COLUMN_PATTERN, IMAGE_COLUMN_PATTERN
from rowracle.sem_ops.sem_filter import sem_filter
from rowracle.sem_ops.sem_join import classify, image_caption, nested
from rowracle.sem_ops.siglip_prefilter import SiglipPrefilter


class JoinStrategy(Enum):
    AUTO = "auto"
    NESTED = "nested"
    CLASSIFY = "classify"
    EMBEDDING = "embedding"
    IMAGE_CAPTION = "image_caption"


logger: logging.Logger = logging.getLogger(__name__)


def sem_join(
    left_df: pd.DataFrame,
    right_df: pd.DataFrame,
    condition: str,
    client: LLMClient,
    strategy: JoinStrategy = JoinStrategy.AUTO,
    verify: bool = True,
) -> pd.DataFrame:
    """Return every pair of rows (left, right) for which ``condition`` holds."""
    strategy = JoinStrategy(strategy)  # also accepts "classify"; rejects typos
    if strategy == JoinStrategy.EMBEDDING:
        raise NotImplementedError("strategy 'embedding' is not implemented yet")
    shared_columns: set[str] = set(left_df.columns) & set(right_df.columns)
    if shared_columns:
        raise ValueError(f"column names exist in both tables: {sorted(shared_columns)}")

    # Only the columns the condition reads decide the answer, so deduplicate on them.
    condition_columns: list[str] = list(
        dict.fromkeys(COLUMN_PATTERN.findall(condition))
    )
    left_columns: list[str] = [c for c in condition_columns if c in left_df.columns]
    right_columns: list[str] = [c for c in condition_columns if c in right_df.columns]

    missing_columns: list[str] = [
        c for c in condition_columns if c not in left_columns + right_columns
    ]
    if missing_columns:
        raise ValueError(f"columns {missing_columns} are in neither table")
    if not left_columns or not right_columns:
        raise ValueError("condition must use a column from each table")

    unique_pairs: pd.DataFrame = (
        left_df[left_columns]
        .drop_duplicates()
        .merge(right_df[right_columns].drop_duplicates(), how="cross")
    )

    image_columns: frozenset[str] = frozenset(IMAGE_COLUMN_PATTERN.findall(condition))
    sides: tuple[str, list[str]] | None = _split_sides(
        left_columns, right_columns, image_columns
    )
    image_column: str | None = _single_image_column(sides, image_columns)
    strategy = _pick_strategy(strategy, sides, image_column, unique_pairs)

    # SigLIP ranks images locally before any request; a text join has none to rank.
    # Here the text column gives the labels, and each label keeps its closest images.
    if sides is not None and image_column is not None:
        prefilter: SiglipPrefilter | None = _load_prefilter()
        if prefilter is not None:
            # None keeps the prefilter's own default.
            top_k: int | None = (
                image_caption.IMAGE_CAPTION_TOP_K
                if strategy == JoinStrategy.IMAGE_CAPTION
                else None
            )
            unique_pairs = _prefilter_pairs(
                unique_pairs, sides[0], image_column, prefilter, top_k
            )

    # Two images have no label side, so compare them with each other instead.
    is_image_pair: bool = (
        len(left_columns) == 1
        and len(right_columns) == 1
        and left_columns[0] in image_columns
        and right_columns[0] in image_columns
    )
    if is_image_pair:
        prefilter = _load_prefilter()
        if prefilter is not None:
            unique_pairs = _prefilter_image_pairs(
                unique_pairs, left_columns[0], right_columns[0], prefilter
            )

    matched_pairs: pd.DataFrame
    if strategy == JoinStrategy.CLASSIFY and sides is not None:
        matched_pairs = classify.join_classify(unique_pairs, *sides, condition, client)
    elif strategy == JoinStrategy.IMAGE_CAPTION and sides and image_column:
        matched_pairs = image_caption.join_image_caption(
            unique_pairs, sides[0], image_column, condition, client
        )
    else:
        matched_pairs = nested.join_nested(unique_pairs, condition, client)

    # Nested already asked about each pair with the full condition.
    if verify and strategy in (JoinStrategy.CLASSIFY, JoinStrategy.IMAGE_CAPTION):
        matched_pairs = sem_filter(matched_pairs, condition, client)

    return left_df.merge(matched_pairs, on=left_columns).merge(
        right_df, on=right_columns
    )


def _pick_strategy(
    requested_strategy: JoinStrategy,
    sides: tuple[str, list[str]] | None,  # e.g. ("Track", ["uri"]) | None
    image_column: str | None,
    unique_pairs: pd.DataFrame,
) -> JoinStrategy:
    """Resolve AUTO, and reject a strategy that does not fit the join."""
    is_text_image: bool = (
        sides is not None and image_column is not None and len(sides[1]) == 1
    )
    if requested_strategy == JoinStrategy.IMAGE_CAPTION and not is_text_image:
        raise ValueError(
            "image_caption needs one text column on one side "
            "and one image column on the other"
        )
    if requested_strategy == JoinStrategy.CLASSIFY and sides is None:
        raise ValueError(
            "classify needs one text column on one side and an image column on the other"
        )
    if requested_strategy != JoinStrategy.AUTO:
        return requested_strategy
    if is_text_image:
        return JoinStrategy.IMAGE_CAPTION
    if sides is None:
        return JoinStrategy.NESTED
    # With two or more labels, one request per item beats one per (label, item).
    label_count: int = len(set(unique_pairs[sides[0]].dropna()))
    return JoinStrategy.CLASSIFY if label_count > 1 else JoinStrategy.NESTED


def _split_sides(
    left_columns: list[str],  # e.g. ["Track"]
    right_columns: list[str],  # e.g. ["uri"]
    image_columns: frozenset[str],  # e.g. {"uri"}, from "{uri:image}"
) -> tuple[str, list[str]] | None:  # e.g. ("Track", ["uri"])
    """Return (label column, item columns), or None if there is no such split.

    One side must be a single text column (the labels) and the other side must
    hold the images (the items).
    """
    for label_columns, item_columns in (
        (left_columns, right_columns),
        (right_columns, left_columns),
    ):
        if (
            len(label_columns) == 1
            and label_columns[0] not in image_columns
            and image_columns & set(item_columns)
        ):
            return label_columns[0], item_columns
    return None


def _single_image_column(
    sides: tuple[str, list[str]] | None, image_columns: frozenset[str]
) -> str | None:
    """Return the image column of the item side, or None unless there is exactly one."""
    if sides is None:
        return None
    item_image_columns: list[str] = [c for c in sides[1] if c in image_columns]
    return item_image_columns[0] if len(item_image_columns) == 1 else None


@functools.cache
def _load_prefilter() -> SiglipPrefilter | None:
    """Load SigLIP once per process; None if it cannot be loaded."""
    try:
        return SiglipPrefilter()
    except (ImportError, OSError) as error:
        # OSError: the weights are not downloaded and the hub cannot be reached.
        # The prefilter only saves requests, so the join must still run.
        logger.warning("SigLIP unavailable, joining without prefilter: %s", error)
        return None


def _prefilter_pairs(
    unique_pairs: pd.DataFrame,
    label_column: str,
    image_column: str,
    prefilter: SiglipPrefilter,
    top_k: int | None,
) -> pd.DataFrame:
    """Return the pairs whose image the prefilter keeps for at least one label."""
    labels: list[str] = (
        unique_pairs[label_column].dropna().astype(str).drop_duplicates().tolist()
    )
    paths: list[str] = unique_pairs[image_column].dropna().drop_duplicates().tolist()
    kept_paths: set[str] = prefilter.keep(labels, paths, top_k=top_k)
    return unique_pairs.loc[unique_pairs[image_column].isin(list(kept_paths))]


def _prefilter_image_pairs(
    unique_pairs: pd.DataFrame,
    left_column: str,
    right_column: str,
    prefilter: SiglipPrefilter,
) -> pd.DataFrame:
    """Return the pairs that SigLIP keeps for two image columns.

    See `SiglipPrefilter.keep_pairs`: closest images, those pairs reversed,
    and identical paths.
    """
    left_paths: list[str] = (
        unique_pairs[left_column].dropna().drop_duplicates().tolist()
    )
    right_paths: list[str] = (
        unique_pairs[right_column].dropna().drop_duplicates().tolist()
    )
    kept_pairs: set[tuple[str, str]] = prefilter.keep_pairs(left_paths, right_paths)
    mask: list[bool] = [
        pair in kept_pairs
        for pair in zip(unique_pairs[left_column], unique_pairs[right_column])
    ]
    return unique_pairs.loc[mask]
