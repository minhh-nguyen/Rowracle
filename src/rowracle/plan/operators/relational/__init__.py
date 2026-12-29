"""Relational operators: they compute on the rows themselves and never call the model."""

from rowracle.plan.operators.relational.count import Count
from rowracle.plan.operators.relational.filter import Filter
from rowracle.plan.operators.relational.group_by import GroupBy
from rowracle.plan.operators.relational.join import Join
from rowracle.plan.operators.relational.limit import Limit
from rowracle.plan.operators.relational.order_by import OrderBy
from rowracle.plan.operators.relational.project import Project
from rowracle.plan.operators.relational.table_scan import TableScan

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
