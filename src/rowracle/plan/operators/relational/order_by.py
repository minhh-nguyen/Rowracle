"""Order-by node."""

from collections.abc import Iterator
from dataclasses import dataclass

from rowracle.plan.operators.base import Node, Row


@dataclass
class OrderBy:
    """Sort all rows of the child by the value of ``sort_column``.

    Rows without a value (NULL) come last in both directions, as in DuckDB, so a
    ``Limit`` above this node never picks them ahead of a real value.
    """

    sort_column: str
    child: Node
    descending: bool = False

    def __iter__(self) -> Iterator[Row]:
        # Blocking operator, and sorted() is stable: rows with equal values keep their order.
        with_value: list[Row] = []
        without_value: list[Row] = []
        for row in self.child:
            # None cannot be compared with other values, so it is kept apart.
            if row[self.sort_column] is None:
                without_value.append(row)
            else:
                with_value.append(row)

        yield from sorted(
            with_value,
            key=lambda row: row[self.sort_column],
            reverse=self.descending,
        )
        yield from without_value
