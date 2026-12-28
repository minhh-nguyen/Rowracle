"""Leaf node: read a DuckDB table."""

from collections.abc import Iterator
from dataclasses import dataclass

import duckdb

from aidm_semantic_query.plan.operators.base import Row


@dataclass
class TableScan:
    """Read the given columns of a DuckDB table."""

    connection: duckdb.DuckDBPyConnection
    table: str
    columns: tuple[str, ...]
    where: str = ""

    def __iter__(self) -> Iterator[Row]:
        column_list: str = ", ".join(f'"{column}"' for column in self.columns)
        where_clause: str = f"WHERE {self.where}" if self.where != "" else ""
        query: str = f'SELECT {column_list} FROM "{self.table}" {where_clause}'
        # fetchall() finishes the query, so other nodes can use the connection.
        for values in self.connection.execute(query).fetchall():
            yield dict(zip(self.columns, values, strict=True))
