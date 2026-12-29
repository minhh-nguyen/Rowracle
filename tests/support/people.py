"""The five people most tests query, as a DataFrame and as a table scan."""

import duckdb
import pandas as pd

from aidm_semantic_query.plan.operators import TableScan

PEOPLE: pd.DataFrame = pd.DataFrame(
    {
        "id": range(1, 6),
        "name": ["Alice", "Bob", "Charlie", "David", "Emma"],
    }
)


def scan_people(where: str = "") -> TableScan:
    """Scan ``PEOPLE``, optionally with a relational filter."""
    connection: duckdb.DuckDBPyConnection = duckdb.connect()
    connection.register("people", PEOPLE)
    return TableScan(
        connection=connection,
        table="people",
        columns=("id", "name"),
        where=where,
    )
