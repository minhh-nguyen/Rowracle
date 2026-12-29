"""Semantic filter: keep the rows of a DataFrame for which a claim holds.

Follows LOTUS: the instruction names columns in braces, for example
"Is this review clearly positive? Review: {reviewText}". Each row is sent as
context, the instruction as the claim, and the model answers True or False.
With ``batch_size`` above 1, one request judges several rows against the claim.
"""

from collections.abc import Hashable
from typing import Any

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient, Message
from aidm_semantic_query.sem_ops.batch import run_in_batches
from aidm_semantic_query.sem_ops.common import (
    build_batch_messages,
    build_messages,
    complete_bool,
    parse_batch_answer,
    parse_claim,
    parse_columns,
)

#: Same for every row, so it does not depend on the data.
FILTER_PROMPT: str = (
    "You will be given some context and a claim. "
    "Decide whether the claim is true for the given context. "
    "Answer with exactly one word: True or False."
)
# The measurements in examples/bench/results.md used these exact batch prompts.
FILTER_BATCH_TEXT_PROMPT: str = (
    "You will be given one claim and several numbered items. "
    "Decide for every item whether the claim is true for that item. "
    "Return only a JSON object that maps every item number to true or false, "
    'for example {"1": true, "2": false}.'
)
FILTER_BATCH_IMAGE_PROMPT: str = (
    "You will be given one claim and several numbered items, each an image. "
    "Each image follows its item label. Decide for every item separately whether "
    "the claim is true for its image. "
    "Return only a JSON object that maps every item number to true or false, "
    'for example {"1": true, "2": false}.'
)


def sem_filter(
    df: pd.DataFrame, instruction: str, client: LLMClient, batch_size: int = 1
) -> pd.DataFrame:
    """Return the rows of ``df`` for which ``instruction`` holds."""
    columns: list[str] = parse_columns(instruction, df)
    claim, image_columns = parse_claim(instruction)
    batch_prompt: str = (
        FILTER_BATCH_IMAGE_PROMPT if image_columns else FILTER_BATCH_TEXT_PROMPT
    )

    def judge_row(row: dict[Hashable, Any]) -> bool:
        messages: list[Message] = build_messages(
            row, columns, claim, FILTER_PROMPT, image_columns=image_columns
        )
        return complete_bool(client, messages)

    mask: list[bool] = run_in_batches(
        df.to_dict(orient="records"),
        batch_size,
        client,
        run_row=judge_row,
        build_batch=lambda batch: build_batch_messages(
            batch, columns, claim, batch_prompt, image_columns=image_columns
        ),
        parse_batch=parse_batch_answer,
    )
    return df.loc[mask]
