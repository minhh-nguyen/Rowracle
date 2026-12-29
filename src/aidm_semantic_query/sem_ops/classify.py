"""Semantic classify: assign each row one label from a fixed list.

The instruction names the columns to read, e.g. "Which airline is this? {uri:image}";
they can hold text or images. A row gets None if no label fits.
With ``batch_size`` above 1, one request labels several rows. The labels come from the other table of JOIN operator
"""

import json
from collections.abc import Hashable
from typing import Any

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient, Message
from aidm_semantic_query.sem_ops.batch import IMAGE_ITEM_NOTE, run_in_batches
from aidm_semantic_query.sem_ops.common import (
    build_batch_messages,
    build_messages,
    complete_json,
    parse_claim,
    parse_columns,
    parse_items,
)

NO_LABEL: str = "none"


def match_label(answer_label: object, labels: list[str]) -> str | None:
    """Return the label the model meant, spelled as in ``labels``, or None."""
    if type(answer_label) is not str:
        return None
    for label in labels:
        if label.strip().casefold() == answer_label.strip().casefold():
            return label
    return None


def sem_classify(
    df: pd.DataFrame,
    instruction: str,
    labels: list[str],
    client: LLMClient,
    output_column: str = "label",  # column which contains result
    batch_size: int = 1,
) -> pd.DataFrame:
    """Return a copy of ``df`` with the matching label, or None, for each row."""
    columns: list[str] = parse_columns(instruction, df)
    claim, image_columns = parse_claim(instruction)
    system_prompt: str = (
        "You will be given some context, a question and a list of labels. "
        f"Labels: {json.dumps(labels)}. "
        'Return only a JSON object {"label": ...} holding one label from the list, '
        f'or "{NO_LABEL}" if no label fits.'
    )

    batch_prompt: str = (
        "You will be given one question, called the claim, several numbered items and "
        f"a list of labels. {IMAGE_ITEM_NOTE if image_columns else ''}"
        f"Labels: {json.dumps(labels)}. "
        "Answer the question for every item separately. "
        "Return only a JSON object that maps every item number to one label from the "
        f'list, or to "{NO_LABEL}" if no label fits.'
    )

    def classify_row(row: dict[Hashable, Any]) -> object:
        """Send one request for one row and return the label as the model wrote it."""
        messages: list[Message] = build_messages(
            row, columns, claim, system_prompt, image_columns=image_columns
        )
        return complete_json(client, messages, ["label"])["label"]

    answer_labels: list[object] = run_in_batches(
        df.to_dict(orient="records"),
        batch_size,
        client,
        run_row=classify_row,
        build_batch=lambda batch: build_batch_messages(
            batch, columns, claim, batch_prompt, image_columns=image_columns
        ),
        parse_batch=lambda answer, row_count: parse_items(
            answer, row_count, lambda value: value if isinstance(value, str) else None
        ),
    )
    predicted_labels: list[str | None] = [
        match_label(answer_label, labels) for answer_label in answer_labels
    ]

    # dtype=object keeps None; a plain list would turn it into NaN.
    label_column: pd.Series = pd.Series(predicted_labels, index=df.index, dtype=object)
    return df.assign(**{output_column: label_column})
