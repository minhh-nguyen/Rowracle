"""Semantic filter node."""

from collections.abc import Iterator
from dataclasses import dataclass

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient
from aidm_semantic_query.plan.operators.base import Node, Row
from aidm_semantic_query.plan.operators.semantic.window import (
    rows_to_frame,
    stream_batches,
)
from aidm_semantic_query.sem_ops import sem_filter


@dataclass
class SemFilter:
    """Keep the rows for which the instruction holds, e.g. "Positive? {reviewText}"."""

    instruction: str
    child: Node
    client: LLMClient
    batch_size: int = 1  #: Rows judged by one request.
    # Rows a LIMIT above needs, set by the optimizer; None = no limit.
    # Only sets how many requests to start with; Limit itself stops the scan.
    row_goal: int | None = None

    def __iter__(self) -> Iterator[Row]:
        def kept_rows(batch: tuple[Row, ...]) -> list[Row]:
            kept: pd.DataFrame = sem_filter(
                rows_to_frame(batch), self.instruction, self.client, self.batch_size
            )
            # The frame is indexed by position, so this returns the child's own rows.
            return [batch[position] for position in kept.index]

        return stream_batches(self.child, self.batch_size, kept_rows, self.row_goal)
