"""Classify join: one request per image, judging every candidate label on its own."""

from collections.abc import Hashable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient, Message
from aidm_semantic_query.sem_ops.common import (
    COLUMN_PATTERN,
    IMAGE_COLUMN_PATTERN,
    build_messages,
    complete_json,
    parse_bool_answer,
)

#: Longer candidate lists are split over several requests per image.
#: A guess: measure where accuracy starts to drop.
LABELS_PER_CALL: int = 50


def join_classify(
    unique_pairs: pd.DataFrame,
    label_column: str,
    item_columns: list[str],
    condition: str,
    client: LLMClient,
) -> pd.DataFrame:
    """Return the rows of ``unique_pairs`` that match, asking once per item."""
    image_columns: frozenset[str] = frozenset(IMAGE_COLUMN_PATTERN.findall(condition))
    claim: str = COLUMN_PATTERN.sub(
        lambda match: "" if match[1] in image_columns else match[1], condition
    )
    # The model answers with JSON keys, which are always strings.
    label_by_name: dict[str, Any] = {
        str(label): label for label in unique_pairs[label_column].dropna().unique()
    }
    names: list[str] = list(label_by_name)
    items: list[dict[Hashable, Any]] = (
        unique_pairs.loc[:, item_columns].drop_duplicates().to_dict(orient="records")
    )
    requests: list[tuple[dict[Hashable, Any], list[str]]] = [
        (item, names[start : start + LABELS_PER_CALL])
        for item in items
        for start in range(0, len(names), LABELS_PER_CALL)
    ]

    def match_item(
        request: tuple[dict[Hashable, Any], list[str]],
    ) -> list[tuple[Any, ...]]:
        """Send one request and return a key for every matching pair."""
        item, candidates = request
        system_prompt: str = (
            "You will be given some context, a claim and a list of candidate values "
            f"for {label_column}. For each candidate, decide on its own whether the "
            "claim is true. Return only a JSON object mapping every candidate to "
            f"true or false. Candidates: {candidates}"
        )
        messages: list[Message] = build_messages(
            item, item_columns, claim, system_prompt, image_columns=image_columns
        )
        answer: dict[str, Any] = complete_json(client, messages, candidates)
        item_key: tuple[Any, ...] = tuple(item[column] for column in item_columns)
        return [
            (label_by_name[name], *item_key)
            for name in candidates
            if parse_bool_answer(str(answer[name])) is True
        ]

    with ThreadPoolExecutor(max_workers=20) as executor:
        matched_keys: set[tuple[Any, ...]] = {
            key for keys in executor.map(match_item, requests) for key in keys
        }

    mask: list[bool] = [
        key in matched_keys
        for key in unique_pairs[[label_column, *item_columns]].itertuples(
            index=False, name=None
        )
    ]
    # Selecting rows (instead of building a new frame) keeps the column dtypes,
    # so the merge back onto the inputs also works when nothing matched.
    return unique_pairs.loc[mask]
