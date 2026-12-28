"""Relational hash join node."""

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pandas as pd

from aidm_semantic_query.plan.operators.base import Node, Row


@dataclass
class Join:
    """Normal relational Join (hash table, not semantic)
    Yield {**l, **r} for every pair with l[left_on] == r[right_on]."""

    left_node: Node
    right_node: Node
    left_on: str
    right_on: str

    def __iter__(self) -> Iterator[Row]:
        matched_rows: defaultdict[Any, list[Row]] = defaultdict(list)
        for right_row in self.right_node:  # build
            key: Any = right_row[self.right_on]
            if pd.isna(key):
                continue
            matched_rows[key].append(right_row)

        for left_row in self.left_node:  # probe: stream, so Limit can stop early
            for match in matched_rows.get(left_row[self.left_on], []):
                yield {**left_row, **match}
