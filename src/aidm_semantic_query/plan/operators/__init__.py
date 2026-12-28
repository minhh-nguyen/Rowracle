"""Physical operators of a query plan: each one pulls rows from its child and yields rows to its parent.

Movie Q1 as a plan: TableScan -> SemFilter -> Project -> Limit.
Rows are pulled on demand, so Limit stops SemFilter from sending more requests.

Volcano model: Scan -> Filter -> Project -> Limit

``relational`` operators compute on rows; ``semantic`` operators call the model.
"""

from aidm_semantic_query.plan.operators.base import Node, Row
from aidm_semantic_query.plan.operators.relational import (
    Count,
    Filter,
    GroupBy,
    Join,
    Limit,
    OrderBy,
    Project,
    TableScan,
)
from aidm_semantic_query.plan.operators.semantic import SemFilter, SemJoin, SemMap

__all__ = [
    "Count",
    "Filter",
    "GroupBy",
    "Join",
    "Limit",
    "Node",
    "OrderBy",
    "Project",
    "Row",
    "SemFilter",
    "SemJoin",
    "SemMap",
    "TableScan",
]
