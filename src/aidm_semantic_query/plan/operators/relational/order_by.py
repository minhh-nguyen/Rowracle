"""Order-by node."""

from collections.abc import Iterator
from dataclasses import dataclass

from aidm_semantic_query.plan.operators.base import Node, Row


@dataclass
class OrderBy:
    """Sort all rows of the child by the value of ``sort_column``."""

    sort_column: str
    child: Node
    descending: bool = False

    def __iter__(self) -> Iterator[Row]:
        # Blocking operator, and sorted() is stable: rows with equal values keep their order.
        yield from sorted(
            self.child,
            key=lambda row: row[self.sort_column],
            reverse=self.descending,
        )
