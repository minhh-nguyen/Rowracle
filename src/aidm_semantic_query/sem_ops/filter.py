"""Semantic filter: keep the rows of a DataFrame for which a claim holds.

Follows LOTUS: the instruction names columns in braces, for example
"Is this review clearly positive? Review: {reviewText}". Each row is sent as
context, the instruction as the claim, and the model answers True or False.
With ``batch_size`` above 1, one request judges several rows against the claim.
Requests are sent in parallel from a thread pool.
"""

import logging
from collections.abc import Hashable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient, Message
from aidm_semantic_query.llm.type import ReasoningEffort
from aidm_semantic_query.sem_ops.common import (
    COLUMN_PATTERN,
    IMAGE_COLUMN_PATTERN,
    MAX_RETRIES,
    build_batch_messages,
    build_messages,
    complete_bool,
    parse_batch_answer,
    parse_columns,
)

logger: logging.Logger = logging.getLogger(__name__)

#: Same for every row, so it does not depend on the data.
FILTER_PROMPT: str = (
    "You will be given some context and a claim. "
    "Decide whether the claim is true for the given context. "
    "Answer with exactly one word: True or False."
)


def sem_filter(
    df: pd.DataFrame, instruction: str, client: LLMClient, batch_size: int = 1
) -> pd.DataFrame:
    """Return the rows of ``df`` for which ``instruction`` holds."""
    if batch_size < 1:
        raise ValueError(f"batch_size must be at least 1, got {batch_size}")
    columns: list[str] = parse_columns(instruction, df)

    # Read the ":image" markers before COLUMN_PATTERN.sub strips them.
    image_columns: frozenset[str] = frozenset(IMAGE_COLUMN_PATTERN.findall(instruction))

    # Not str.format: it treats every {} as a placeholder, so a literal example such
    # as {"stars": 5} raises KeyError. Only {column_name} is replaced here.
    # Image placeholders vanish from the claim: their column name must not reach the prompt.
    claim: str = COLUMN_PATTERN.sub(
        lambda match: "" if match[1] in image_columns else match[1], instruction
    )

    def judge_row(row: dict[Hashable, Any]) -> bool:
        messages: list[Message] = build_messages(
            row, columns, claim, FILTER_PROMPT, image_columns=image_columns
        )
        return complete_bool(client, messages)

    def judge_batch(batch: list[dict[Hashable, Any]]) -> list[bool]:
        """Judge multiple rows in a batch at the same time"""
        messages: list[Message] = build_batch_messages(
            batch, columns, claim, image_columns=image_columns
        )
        for attempt in range(1 + MAX_RETRIES):
            # Fixed effort: long batch prompts would otherwise get "medium" by length.
            answer: str = client.complete(
                messages, reasoning_effort=ReasoningEffort.LOW
            )
            verdicts: list[bool] | None = parse_batch_answer(answer, len(batch))
            if verdicts is not None:
                return verdicts
            logger.warning(
                "Unusable batch answer (attempt %d): %r", attempt + 1, answer
            )
            # A new list, not +=: the client may keep the one it was given.
            messages = [
                *messages,
                {"role": "assistant", "content": answer},
                {
                    "role": "user",
                    "content": f'Return only the JSON object with the keys "1" to "{len(batch)}".',
                },
            ]
        # One bad batch must not drop all of its rows.
        logger.warning(
            "No usable batch answer; judging its %d rows one by one", len(batch)
        )
        return [judge_row(row) for row in batch]

    rows: list[dict[Hashable, Any]] = df.to_dict(orient="records")
    mask: list[bool]
    with ThreadPoolExecutor(max_workers=20) as executor:
        if batch_size == 1:
            mask = list(executor.map(judge_row, rows))
        else:
            batches: list[list[dict[Hashable, Any]]] = [
                rows[start : start + batch_size]
                for start in range(0, len(rows), batch_size)
            ]
            mask = [
                verdict
                for verdicts in executor.map(judge_batch, batches)
                for verdict in verdicts
            ]

    return df.loc[mask]
