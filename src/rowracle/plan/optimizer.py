import json
from dataclasses import replace
from typing import Any

import duckdb

from rowracle.plan.operators import (
    Count,
    Filter,
    GroupBy,
    Join,
    Limit,
    Node,
    OrderBy,
    Project,
    SemFilter,
    SemJoin,
    SemMap,
    TableScan,
)
from rowracle.sem_ops import JoinStrategy

#: SQL values written without parentheses, which DuckDB parses as column references.
SQL_VALUE_KEYWORDS: frozenset[str] = frozenset(
    {"current_date", "current_time", "current_timestamp", "localtime", "localtimestamp"}
)


def referenced_columns(condition: str) -> set[str]:
    """Return the column names a SQL condition reads.
    ``condition`` is the plain SQL passed to ``where()``, without braces:
    "id = 'taken_3' AND rating > 3" returns {"id", "rating"}.
    Names are casefolded, because DuckDB ignores their case.

    Raise ValueError if the condition is not valid SQL.
    """
    connection: duckdb.DuckDBPyConnection = duckdb.connect()
    serialized: str = connection.execute(
        "SELECT json_serialize_sql(?::VARCHAR)", [f"SELECT 1 WHERE {condition}"]
    ).fetchall()[0][0]
    tree: Any = json.loads(serialized)
    if tree["error"]:
        raise ValueError(tree["error_message"])

    found: set[str] = set()
    pending: list[Any] = [tree]
    while pending:
        item: Any = pending.pop()
        if isinstance(item, dict):
            if item.get("class") == "COLUMN_REF":
                found.add(item["column_names"][-1].casefold())
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    return found - SQL_VALUE_KEYWORDS


def output_columns(node: Node) -> set[str]:
    """Return the column names of the rows that ``node`` yields."""
    match node:
        case TableScan() | Project():
            return set(node.columns)
        case Count():
            return {node.output_column}
        case GroupBy():
            return {*node.group_columns, node.row_count_column}
        case Filter() | SemFilter() | Limit() | OrderBy():
            return output_columns(node.child)
        case SemMap():
            return output_columns(node.child) | set(node.output_columns)
        case Join() | SemJoin():
            return output_columns(node.left_node) | output_columns(node.right_node)
        case _:
            raise TypeError(f"unknown node: {type(node).__name__}")


def push_down(condition: str, node: Node) -> Node:
    """Place the condition as low in the plan as it stays correct.

    Return the new plan below (and including) the filter. Lower means fewer rows
    reach the semantic operators above, so fewer requests are sent.

    Rules, by the node directly under the filter:

    - TableScan: merge the condition into its ``where``.
    - SemFilter, OrderBy, Project: always push through.
    - Filter: push through, so a filter that cannot move does not block this one.
    - SemMap: push through unless the condition reads a column the map creates.
    - Join, SemJoin: push into a side that has all the columns it reads; a
      condition that reads both sides stays above the join.
    - Limit, Count, GroupBy: never push, the result would change.
    """
    match node:
        case TableScan():
            combined: str = (
                f"({node.where}) AND ({condition})" if node.where else condition
            )
            return replace(node, where=combined)
        case Filter() | SemFilter() | OrderBy() | Project():
            return replace(node, child=push_down(condition, node.child))
        case SemMap() if referenced_columns(condition).isdisjoint(
            name.casefold() for name in node.output_columns
        ):
            return replace(node, child=push_down(condition, node.child))
        case Join() | SemJoin():
            referenced_cols: set[str] = referenced_columns(condition)
            left_names: set[str] = {
                n.casefold() for n in output_columns(node.left_node)
            }
            right_names: set[str] = {
                n.casefold() for n in output_columns(node.right_node)
            }
            if referenced_cols <= left_names:
                return replace(node, left_node=push_down(condition, node.left_node))
            if referenced_cols <= right_names:
                return replace(node, right_node=push_down(condition, node.right_node))
            return Filter(condition, node)  # reads both sides
        case _:
            return Filter(condition, node)


def push_row_goal(num_rows: int, node: Node) -> Node:
    """Tell the semantic nodes under a LIMIT how many rows it needs."""
    match node:
        case SemFilter() | SemMap():
            return replace(
                node, row_goal=num_rows, child=push_row_goal(num_rows, node.child)
            )
        case Project() | Filter():
            return replace(node, child=push_row_goal(num_rows, node.child))
        case _:
            return node


def optimize(node: Node) -> Node:
    """Return an equivalent plan with every Filter pushed down."""
    match node:
        case TableScan():
            return node
        case Filter():
            return push_down(node.condition, optimize(node.child))
        case Join() | SemJoin():
            return replace(
                node,
                left_node=optimize(node.left_node),
                right_node=optimize(node.right_node),
            )
        case Limit():
            return replace(
                node, child=push_row_goal(node.num_rows, optimize(node.child))
            )
        case SemFilter() | SemMap() | Project() | OrderBy() | Count() | GroupBy():
            return replace(node, child=optimize(node.child))
        case _:
            raise TypeError(f"unknown node: {type(node).__name__}")


def enable_join_selection(node: Node) -> Node:
    """Let every semantic join with strategy AUTO ask the model for its settings.

    A strategy that the caller chose is kept.
    """
    match node:
        case TableScan():
            return node
        case Join():
            return replace(
                node,
                left_node=enable_join_selection(node.left_node),
                right_node=enable_join_selection(node.right_node),
            )
        case SemJoin():
            return replace(
                node,
                left_node=enable_join_selection(node.left_node),
                right_node=enable_join_selection(node.right_node),
                select_settings=node.strategy == JoinStrategy.AUTO,
            )
        case (
            Filter()
            | SemFilter()
            | SemMap()
            | Project()
            | OrderBy()
            | Limit()
            | Count()
            | GroupBy()
        ):
            return replace(node, child=enable_join_selection(node.child))
        case _:
            raise TypeError(f"unknown node: {type(node).__name__}")
