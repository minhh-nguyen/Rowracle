"""Sliding window shared by the semantic nodes that stream their rows."""

import math
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from itertools import batched, islice

import pandas as pd

from aidm_semantic_query.plan.operators.base import Row
from aidm_semantic_query.sem_ops.batch import MAX_WORKERS


def rows_to_frame(rows: Iterable[Row]) -> pd.DataFrame:
    """Return the rows as a DataFrame that keeps every value as it is.

    Without dtype=object, pandas turns a column [1, None] into [1.0, NaN], so a prompt
    would depend on which rows share a batch.
    """
    return pd.DataFrame(list(rows), dtype=object)


def stream_batches(
    rows: Iterable[Row],
    batch_size: int,
    run_batch: Callable[[tuple[Row, ...]], list[Row]],
    row_goal: int | None = None,
) -> Iterator[Row]:
    """Run ``run_batch`` on groups of ``batch_size`` rows and yield its rows in order.

    Up to MAX_WORKERS batches are in flight. Waiting for all of them would stall on the
    slowest request.

    ``row_goal`` is the number of rows a LIMIT above needs. The scan then starts with
    just enough batches to reach it and doubles them each round. Once the window is
    full, it can still overshoot by up to MAX_WORKERS * batch_size rows.
    """
    batches: Iterator[tuple[Row, ...]] = batched(rows, batch_size)
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        if row_goal is not None:
            window: int = max(1, math.ceil(row_goal / batch_size))
            while window < MAX_WORKERS:
                current_round: list[Future[list[Row]]] = [
                    executor.submit(run_batch, batch)
                    for batch in islice(batches, window)
                ]
                if not current_round:
                    return
                for future in current_round:
                    yield from future.result()
                window *= 2
        pending: deque[Future[list[Row]]] = deque()
        for batch in batches:
            pending.append(executor.submit(run_batch, batch))
            if len(pending) == MAX_WORKERS:
                yield from pending.popleft().result()
        while pending:
            yield from pending.popleft().result()
