"""Semantic map node."""

from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient
from aidm_semantic_query.plan.operators.base import Node, Row
from aidm_semantic_query.sem_ops import sem_map


@dataclass
class SemMap:
    """Add the ``output_columns`` to every row, e.g. "Brand of {productDisplayName}?"."""

    instruction: str
    child: Node
    client: LLMClient
    output_columns: dict[str, str]  # new column name: describe column

    def __iter__(self) -> Iterator[Row]:
        def map_row(row: Row) -> Row:
            """Send one request for one row and return the row with its new columns."""
            mapped: pd.DataFrame = sem_map(
                pd.DataFrame([row]), self.instruction, self.client, self.output_columns
            )
            return mapped.to_dict(orient="records")[0]

        # Same sliding window as SemFilter: rows come out in input order, and a
        # Limit above stops the scan instead of paying for every row.
        window: int = 20
        with ThreadPoolExecutor(max_workers=window) as executor:
            pending: deque[Future[Row]] = deque()
            for row in self.child:
                pending.append(executor.submit(map_row, row))
                if len(pending) == window:
                    yield pending.popleft().result()
            while pending:
                yield pending.popleft().result()
