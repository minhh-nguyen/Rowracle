from collections.abc import Iterator
from dataclasses import dataclass

import duckdb
import pandas as pd

from aidm_semantic_query.plan.operators.base import Node, Row


@dataclass
class Filter:
    """Keep the rows that satisfy a SQL condition; never calls the model."""

    condition: str
    child: Node

    def __iter__(self) -> Iterator[Row]:
        connection: duckdb.DuckDBPyConnection = duckdb.connect()
        query: str = f"SELECT 1 FROM one_row WHERE {self.condition}"
        for row in self.child:
            connection.register("one_row", pd.DataFrame([row]))
            if connection.execute(query).fetchall():
                yield row
