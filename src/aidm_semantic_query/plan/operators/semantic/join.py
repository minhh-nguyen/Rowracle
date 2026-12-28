"""Semantic join node."""

from collections.abc import Iterator
from dataclasses import dataclass

import pandas as pd

from aidm_semantic_query.llm.client import LLMClient
from aidm_semantic_query.plan.operators.base import Node, Row
from aidm_semantic_query.sem_ops import JoinStrategy, sem_join


@dataclass
class SemJoin:
    """Yield {**l, **r} for every pair (l, r) that satisfies `condition`."""

    left_node: Node
    right_node: Node
    condition: str  # "Photo {uri:image} was taken at {Track}"
    client: LLMClient
    strategy: JoinStrategy = JoinStrategy.AUTO
    verify: bool = True

    def __iter__(self) -> Iterator[Row]:
        # Blocking node: materialise each side once, so a sub-plan runs a single time.
        left_rows: list[Row] = list(self.left_node)
        right_rows: list[Row] = list(self.right_node)
        if not left_rows or not right_rows:
            return  # nothing can match, so spend no request

        joined_df: pd.DataFrame = sem_join(
            left_df=pd.DataFrame(left_rows),
            right_df=pd.DataFrame(right_rows),
            condition=self.condition,
            client=self.client,
            strategy=self.strategy,
            verify=self.verify,
        )

        yield from joined_df.to_dict(orient="records")
