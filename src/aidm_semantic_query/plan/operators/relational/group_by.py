"""Group-by node."""

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from aidm_semantic_query.plan.operators.base import Node, Row


@dataclass
class GroupBy:
    """Group rows by ``group_columns`` and yield one row per group with its row count."""

    group_columns: tuple[str, ...]
    child: Node
    row_count_column: str = "row_count"

    def __iter__(self) -> Iterator[Row]:
        # Blocking operator: every child row must be read before the first group is known.
        row_count_per_group: Counter[tuple[Any, ...]] = Counter(
            tuple(row[column] for column in self.group_columns) for row in self.child
        )
        for group_values, row_count in row_count_per_group.items():
            group_row: Row = dict(zip(self.group_columns, group_values, strict=True))
            yield {**group_row, self.row_count_column: row_count}
