"""Projection node."""

from collections.abc import Iterator
from dataclasses import dataclass

from aidm_semantic_query.plan.operators.base import Node, Row


@dataclass
class Project:
    """Keep only the given columns."""

    columns: tuple[str, ...]
    child: Node

    def __iter__(self) -> Iterator[Row]:
        for row in self.child:
            yield {column: row[column] for column in self.columns}
