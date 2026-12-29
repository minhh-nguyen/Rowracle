"""Semantic map: add columns that the model derives from each row.

The instruction names the columns to read, e.g. "Brand of {productDisplayName}?".
With ``batch_size`` above 1, one request answers for several rows.
"""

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
    select_keys,
)


def sem_map(
    df: pd.DataFrame,
    instruction: str,
    client: LLMClient,
    output_columns: dict[str, str],  # {name_output_col: column description}
    batch_size: int = 1,
) -> pd.DataFrame:
    """Return a copy of ``df`` with ``instruction`` applied to each row.
    The answer for each row is stored in ``output_columns``.
    """
    columns: list[str] = parse_columns(instruction, df)
    map_command, image_columns = parse_claim(instruction)
    # An output column with the name of an input column replaces it.
    kept: pd.DataFrame = df.drop(columns=list(output_columns), errors="ignore")
    if len(df) == 0:
        return pd.DataFrame(columns=[*kept.columns, *output_columns])

    system_prompt: str = (
        "You will be given some context and a map command. "
        "Apply the map command to the given context. "
        f"Return a JSON object with keys correspond to {output_columns} "
        "Do not add explanations."
    )
    batch_prompt: str = (
        "You will be given one map command, called the claim, and several numbered "
        f"items. {IMAGE_ITEM_NOTE if image_columns else ''}"
        "Apply the map command to every item separately. "
        "Return only a JSON object that maps every item number to a JSON object "
        f"with keys correspond to {output_columns} "
        "Do not add explanations."
    )
    keys: list[str] = list(output_columns)

    def map_row(row: dict[Hashable, Any]) -> dict[str, Any]:
        messages: list[Message] = build_messages(
            row, columns, map_command, system_prompt, image_columns=image_columns
        )
        return complete_json(client, messages, keys)

    results: list[dict[str, Any]] = run_in_batches(
        df.to_dict(orient="records"),
        batch_size,
        client,
        run_row=map_row,
        build_batch=lambda batch: build_batch_messages(
            batch, columns, map_command, batch_prompt, image_columns=image_columns
        ),
        parse_batch=lambda answer, row_count: parse_items(
            answer, row_count, lambda value: select_keys(value, keys)
        ),
    )
    # dtype=object keeps the model's values: [1, None] would become [1.0, NaN].
    mapped: pd.DataFrame = pd.DataFrame(results, dtype=object)
    return pd.concat([kept.reset_index(drop=True), mapped], axis=1)
