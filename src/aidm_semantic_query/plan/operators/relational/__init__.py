"""Relational operators: they compute on the rows themselves and never call the model."""

from aidm_semantic_query.plan.operators.relational.count import Count
from aidm_semantic_query.plan.operators.relational.filter import Filter
from aidm_semantic_query.plan.operators.relational.group_by import GroupBy
from aidm_semantic_query.plan.operators.relational.join import Join
from aidm_semantic_query.plan.operators.relational.limit import Limit
from aidm_semantic_query.plan.operators.relational.order_by import OrderBy
from aidm_semantic_query.plan.operators.relational.project import Project
from aidm_semantic_query.plan.operators.relational.table_scan import TableScan

__all__ = [
    "Count",
    "Filter",
    "GroupBy",
    "Join",
    "Limit",
    "OrderBy",
    "Project",
    "TableScan",
]
