"""Run requests in parallel, with one row or a batch of rows per request.

Every semantic operator uses these helpers. An operator only supplies its prompts,
how to read the answer, and how to handle one row on its own.
"""

import logging
from collections.abc import Callable, Hashable, Iterable
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from typing import Any

import requests

from aidm_semantic_query.llm.client import MAX_CONCURRENT_REQUESTS, LLMClient, Message
from aidm_semantic_query.llm.type import ReasoningEffort
from aidm_semantic_query.sem_ops.common import complete_with_retry

logger: logging.Logger = logging.getLogger(__name__)

#: The proxy allows 20 concurrent requests.
MAX_WORKERS: int = MAX_CONCURRENT_REQUESTS
#: Added to a batch prompt when the items hold images.
IMAGE_ITEM_NOTE: str = "The images of an item directly follow its label. "


def check_batch_size(batch_size: int) -> None:
    """Raise unless a request holds at least one row."""
    if batch_size < 1:
        raise ValueError(f"batch_size must be at least 1, got {batch_size}")


def run_parallel[Item, Result](
    function: Callable[[Item], Result], items: Iterable[Item]
) -> list[Result]:
    """Apply ``function`` to every item in a thread pool; results keep the item order."""
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        return list(executor.map(function, items))


def run_in_batches[Result](
    rows: list[dict[Hashable, Any]],
    batch_size: int,
    client: LLMClient,
    *,
    run_row: Callable[[dict[Hashable, Any]], Result],
    build_batch: Callable[[list[dict[Hashable, Any]]], list[Message]],
    parse_batch: Callable[[str, int], list[Result] | None],
) -> list[Result]:
    """Return one result per row, in row order, asking about ``batch_size`` rows at once.

    ``batch_size`` 1 only uses ``run_row``. ``parse_batch`` gets the answer and the
    number of rows, and returns None if the answer is unusable. A batch that stays
    unusable after all retries, or that the proxy rejects with HTTP 400, is run row by
    row, so it does not lose its rows. Any other HTTP error reaches the caller.
    """
    check_batch_size(batch_size)

    def run_batch(batch: tuple[dict[Hashable, Any], ...]) -> list[Result]:
        if batch_size == 1:
            return [run_row(batch[0])]
        results: list[Result] | None = None
        try:
            results = complete_with_retry(
                client,
                build_batch(list(batch)),
                lambda answer: parse_batch(answer, len(batch)),
                f'Return only the JSON object with the keys "1" to "{len(batch)}".',
                "batch",
                # Fixed effort: long batch prompts would otherwise get "medium" by length.
                reasoning_effort=ReasoningEffort.LOW,
            )
        except requests.HTTPError as error:
            # 400: the batch is too large, e.g. its answers exceed the output limit.
            # Single rows can still fit; if one does not, its own error stops the query.
            if error.response is None or error.response.status_code != 400:
                raise
            logger.warning("Batch of %d rows rejected: %s", len(batch), error)
        if results is not None:
            return results
        logger.warning(
            "No usable batch answer; running its %d rows one by one", len(batch)
        )
        return run_parallel(run_row, batch)

    batches: list[tuple[dict[Hashable, Any], ...]] = list(batched(rows, batch_size))
    if len(batches) == 1:
        # A plan node passes one batch per call, from a thread pool of its own.
        return run_batch(batches[0])
    batch_results: list[list[Result]] = run_parallel(run_batch, batches)
    return [result for results in batch_results for result in results]
