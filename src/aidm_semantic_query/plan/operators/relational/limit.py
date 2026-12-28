"""Limit node."""

import itertools
from collections.abc import Iterator
from dataclasses import dataclass

from aidm_semantic_query.plan.operators.base import Node, Row


@dataclass
class Limit:
    """Yield at most ``num_rows`` rows."""

    num_rows: int
    child: Node

    def __iter__(self) -> Iterator[Row]:
        yield from itertools.islice(self.child, self.num_rows)
