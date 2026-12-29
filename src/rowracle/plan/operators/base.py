"""What every plan node shares: the row type and the node interface."""

from collections.abc import Iterator
from typing import Any, Protocol

Row = dict[str, Any]


class Node(Protocol):
    """Anything that yields rows; this is what makes nodes composable."""

    def __iter__(self) -> Iterator[Row]: ...
