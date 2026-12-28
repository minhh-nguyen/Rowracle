from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient, Message
from aidm_semantic_query.sem_ops.common import (
    COLUMN_PATTERN,
    IMAGE_COLUMN_PATTERN,
    build_messages,
    complete_json,
    parse_columns,
)


def sem_map(
    df: pd.DataFrame,
    instruction: str,
    client: LLMClient,
    output_columns: dict[str, str],  # {name_output_col: column description}
) -> pd.DataFrame:
    """Return a copy of ``df`` with ``instruction`` applied to each row.
    The answer for each row is stored in ``output_column``.
    """
    columns: list[str] = parse_columns(instruction, df)
    # Read the ":image" markers before COLUMN_PATTERN.sub strips them.
    image_columns: frozenset[str] = frozenset(IMAGE_COLUMN_PATTERN.findall(instruction))
    # Image placeholders vanish from the command: their column name must not reach the prompt.
    map_command: str = COLUMN_PATTERN.sub(
        lambda match: "" if match[1] in image_columns else match[1], instruction
    )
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

    keys: list[str] = list(output_columns)
    # results: list[dict[str, Any]] = []

    def map_row(
        row: dict[Any, Any],
    ) -> dict[str, Any]:
        messages: list[Message] = build_messages(
            row, columns, map_command, system_prompt, image_columns=image_columns
        )
        return complete_json(client, messages, keys)

    rows: list[dict[Any, Any]] = df.to_dict(orient="records")
    with ThreadPoolExecutor(max_workers=20) as executor:
        results: list[dict[str, Any]] = list(executor.map(map_row, rows))

    return pd.concat([kept.reset_index(drop=True), pd.DataFrame(results)], axis=1)
