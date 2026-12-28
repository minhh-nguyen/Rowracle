"""Semantic filter node."""

from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient
from aidm_semantic_query.plan.operators.base import Node, Row
from aidm_semantic_query.sem_ops import sem_filter


@dataclass
class SemFilter:
    """Keep the rows for which the instruction holds, e.g. "Positive? {reviewText}"."""

    instruction: str
    child: Node
    client: LLMClient

    def __iter__(self) -> Iterator[Row]:
        def keeps(row: Row) -> bool:
            kept: pd.DataFrame = sem_filter(
                pd.DataFrame([row]), self.instruction, self.client
            )
            return not kept.empty

        # Sliding window: keep up to WINDOW requests in flight and yield results in
        # input order. A batch barrier would wait for its slowest request.
        window: int = 20
        with ThreadPoolExecutor(max_workers=window) as executor:
            pending: deque[tuple[Row, Future[bool]]] = deque()
            for row in self.child:
                pending.append((row, executor.submit(keeps, row)))
                if len(pending) == window:
                    head_row, head_verdict = pending.popleft()
                    if head_verdict.result():
                        yield head_row
            while pending:
                head_row, head_verdict = pending.popleft()
                if head_verdict.result():
                    yield head_row
