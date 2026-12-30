"""Semantic join node."""

from collections.abc import Iterator
from dataclasses import dataclass

import pandas as pd

from rowracle.llm.client import LLMClient
from rowracle.plan.join_selector import JoinSettings, choose_join_settings
from rowracle.plan.operators.base import Node, Row
from rowracle.sem_ops import JoinStrategy, sem_join


@dataclass
class SemJoin:
    """Yield {**l, **r} for every pair (l, r) that satisfies `condition`."""

    left_node: Node
    right_node: Node
    condition: str  # "Photo {uri:image} was taken at {Track}"
    client: LLMClient
    strategy: JoinStrategy = JoinStrategy.AUTO
    verify: bool = True
    select_settings: bool = False  # set by the optimizer: ask the model at run time

    def __iter__(self) -> Iterator[Row]:
        # Blocking node: materialise each side once, so a sub-plan runs a single time.
        left_rows: list[Row] = list(self.left_node)
        right_rows: list[Row] = list(self.right_node)
        if not left_rows or not right_rows:
            return  # nothing can match, so spend no request

        left_df: pd.DataFrame = pd.DataFrame(left_rows)
        right_df: pd.DataFrame = pd.DataFrame(right_rows)
        settings: JoinSettings | None = (
            choose_join_settings(left_df, right_df, self.condition, self.client)
            if self.select_settings
            else None
        )

        joined_df: pd.DataFrame = sem_join(
            left_df=left_df,
            right_df=right_df,
            condition=self.condition,
            client=self.client,
            strategy=self.strategy if settings is None else settings.strategy,
            # verify=False from the caller stays off, whatever the model says.
            verify=self.verify and (settings is None or settings.verify),
            use_prefilter=settings is None or settings.top_k is not None,
            top_k=None if settings is None else settings.top_k,
        )

        yield from joined_df.to_dict(orient="records")
