"""Semantic filter node."""

from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from itertools import batched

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
    #: Rows judged by one request.
    batch_size: int = 1

    def __iter__(self) -> Iterator[Row]:
        def kept_rows(batch: tuple[Row, ...]) -> list[Row]:
            kept: pd.DataFrame = sem_filter(
                pd.DataFrame(list(batch)),
                self.instruction,
                self.client,
                self.batch_size,
            )
            # The frame is indexed by position, so this yields the child's own rows.
            return [batch[position] for position in kept.index]

        # Sliding window: keep up to WINDOW requests in flight and yield results in
        # input order. Waiting for all of them would stall on the slowest request.
        # A LIMIT above can therefore overshoot by WINDOW * batch_size rows.
        window: int = 20
        with ThreadPoolExecutor(max_workers=window) as executor:
            pending: deque[Future[list[Row]]] = deque()
            for batch in batched(self.child, self.batch_size):
                pending.append(executor.submit(kept_rows, batch))
                if len(pending) == window:
                    yield from pending.popleft().result()
            while pending:
                yield from pending.popleft().result()
