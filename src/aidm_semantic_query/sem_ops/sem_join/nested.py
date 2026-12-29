"""Nested-loop join: ask the model about every (left, right) pair."""

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient
from aidm_semantic_query.sem_ops.sem_filter import sem_filter


def join_nested(
    unique_pairs: pd.DataFrame, condition: str, client: LLMClient
) -> pd.DataFrame:
    """Return the rows of ``unique_pairs`` that match, asking once per pair."""
    return sem_filter(unique_pairs, condition, client)
