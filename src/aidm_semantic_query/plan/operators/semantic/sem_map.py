"""Semantic map node."""

from collections.abc import Iterator
from dataclasses import dataclass

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient
from aidm_semantic_query.plan.operators.base import Node, Row
from aidm_semantic_query.plan.operators.semantic.window import (
    rows_to_frame,
    stream_batches,
)
from aidm_semantic_query.sem_ops import sem_map


@dataclass
class SemMap:
    """Add the ``output_columns`` to every row, e.g. "Brand of {productDisplayName}?"."""

    instruction: str
    child: Node
    client: LLMClient
    output_columns: dict[str, str]  # new column name: describe column
    #: Rows answered by one request.
    batch_size: int = 1
    # Rows a LIMIT above needs, set by the optimizer; None = no limit.
    # Only sets how many requests to start with; Limit itself stops the scan.
    row_goal: int | None = None

    def __iter__(self) -> Iterator[Row]:
        def map_rows(batch: tuple[Row, ...]) -> list[Row]:
            """Send one request for the batch and return its rows with the new columns."""
            mapped: pd.DataFrame = sem_map(
                rows_to_frame(batch),
                self.instruction,
                self.client,
                self.output_columns,
                self.batch_size,
            )
            return mapped.to_dict(orient="records")

        return stream_batches(self.child, self.batch_size, map_rows, self.row_goal)
