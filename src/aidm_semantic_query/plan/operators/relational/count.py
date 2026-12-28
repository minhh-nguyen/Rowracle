"""Count node."""

from collections.abc import Iterator
from dataclasses import dataclass

from aidm_semantic_query.plan.operators.base import Node, Row


@dataclass
class Count:
    """Count the rows of the child and yield one row, like SQL ``COUNT(*)``."""

    child: Node
    output_column: str = "count"

    def __iter__(self) -> Iterator[Row]:
        total: int = sum(1 for _ in self.child)
        yield {self.output_column: total}
