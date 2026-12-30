
from __future__ import annotations

from dataclasses import dataclass

import duckdb
import pandas as pd

from rowracle.llm.client import LLMClient
from rowracle.plan.operators import (
    Count,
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
from rowracle.plan.operators.relational import Filter
from rowracle.plan.optimizer import (
    enable_join_selection,
    optimize,
    referenced_columns,
)
from rowracle.sem_ops.batch import check_batch_size
from rowracle.sem_ops.common import COLUMN_PATTERN
from rowracle.sem_ops.sem_join import JoinStrategy


@dataclass(frozen=True)
class Rowracle:
    """A lazy query plan; every method checks its arguments and returns a new one.

    A wrong column name raises while the plan is built, so it costs no request.
    """

    node: Node
    client: LLMClient
    columns: tuple[str, ...]

    @classmethod
    def from_frame(cls, frame: pd.DataFrame, client: LLMClient) -> Rowracle:
        connection: duckdb.DuckDBPyConnection = duckdb.connect()
        connection.register("input_table", frame)
        column_names: tuple[str, ...] = tuple(frame.columns)
        scan: TableScan = TableScan(connection, "input_table", column_names)
        return cls(scan, client, column_names)

    def _check_columns(self, *column_names: str) -> None:
        missing_columns: list[str] = [
            column_name
            for column_name in column_names
            if column_name not in self.columns
        ]

        if missing_columns:
            raise ValueError(
                f"columns {missing_columns} not in Rowracle columns {list(self.columns)}"
            )

    def _check_instruction(self, instruction: str) -> None:
        """Raise unless the instruction names columns and all of them exist."""
        named_columns: list[str] = COLUMN_PATTERN.findall(instruction)
        if not named_columns:
            raise ValueError(f"instruction names no column: {instruction!r}")
        self._check_columns(*named_columns)

    def sem_filter(self, instruction: str, batch_size: int = 1) -> Rowracle:
        self._check_instruction(instruction)
        check_batch_size(batch_size)
        filtered: SemFilter = SemFilter(instruction, self.node, self.client, batch_size)
        return Rowracle(filtered, self.client, self.columns)  # filter keeps columns

    def sem_map(
        self, instruction: str, output_columns: dict[str, str], batch_size: int = 1
    ) -> Rowracle:
        self._check_instruction(instruction)
        check_batch_size(batch_size)
        mapped_node: SemMap = SemMap(
            instruction, self.node, self.client, output_columns, batch_size
        )
        kept_columns: tuple[str, ...] = tuple(
            column for column in self.columns if column not in output_columns
        )
        return Rowracle(mapped_node, self.client, (*kept_columns, *output_columns))

    def sem_join(
        self,
        join_data: Rowracle,
        join_prompt: str,
        verify: bool = True,
        strategy: JoinStrategy = JoinStrategy.AUTO,
    ) -> Rowracle:
        # SemJoin runs both sides before sem_join checks them, so check here.
        shared_columns: set[str] = set(self.columns) & set(join_data.columns)
        if shared_columns:
            raise ValueError(
                f"column names exist in both datasets: {sorted(shared_columns)}"
            )
        named_columns: set[str] = set(COLUMN_PATTERN.findall(join_prompt))
        unknown_columns: set[str] = named_columns.difference(
            self.columns, join_data.columns
        )
        if unknown_columns:
            raise ValueError(
                f"columns {sorted(unknown_columns)} are in neither dataset"
            )
        if named_columns.isdisjoint(self.columns) or named_columns.isdisjoint(
            join_data.columns
        ):
            raise ValueError("join prompt must use a column from each dataset")

        joined_node: SemJoin = SemJoin(
            left_node=self.node,
            right_node=join_data.node,
            condition=join_prompt,
            client=self.client,
            strategy=strategy,
            verify=verify,
        )

        return Rowracle(joined_node, self.client, (*self.columns, *join_data.columns))

    def join(self, other_ds: Rowracle, left_on: str, right_on: str) -> Rowracle:
        # left_on is a colimn in self, right_on is a column in other
        self._check_columns(left_on)
        other_ds._check_columns(right_on)

        # remove a duplicate column between 2 ds
        shared: set[str] = set(self.columns) & set(other_ds.columns)
        if left_on == right_on:
            shared.discard(left_on)
        if shared:
            raise ValueError(f"column {shared} duplicate between two tables")

        joined_node: Join = Join(
            left_node=self.node,
            right_node=other_ds.node,
            left_on=left_on,
            right_on=right_on,
        )

        # join columns (from both tables)
        joined_columns: tuple[str, ...] = (
            *self.columns,
            *(c for c in other_ds.columns if c not in self.columns),
        )

        return Rowracle(joined_node, self.client, joined_columns)

    def project(self, *columns: str) -> Rowracle:
        if not columns:
            raise ValueError("project() needs at least one column")
        self._check_columns(*columns)
        projected: Project = Project(columns=columns, child=self.node)
        return Rowracle(projected, self.client, columns)

    def limit(self, num_rows: int) -> Rowracle:
        if num_rows < 0:
            raise ValueError(f"limit() needs num_rows >= 0, got {num_rows}")
        return Rowracle(
            Limit(num_rows=num_rows, child=self.node), self.client, columns=self.columns
        )

    def count(self, output_column: str = "count") -> Rowracle:
        return Rowracle(
            Count(output_column=output_column, child=self.node),
            self.client,
            columns=(output_column,),
        )

    def group_by(self, *group_columns: str) -> Rowracle:
        if not group_columns:
            raise ValueError("group_by() needs at least one column")
        self._check_columns(*group_columns)
        grouped_by: GroupBy = GroupBy(group_columns, child=self.node)
        return Rowracle(
            grouped_by, self.client, (*group_columns, grouped_by.row_count_column)
        )

    def order_by(self, sort_column: str, *, descending: bool = False) -> Rowracle:
        self._check_columns(sort_column)
        ordered: OrderBy = OrderBy(sort_column, child=self.node, descending=descending)
        return Rowracle(ordered, self.client, self.columns)

    def where(self, condition: str) -> Rowracle:
        # SQL ignores the case of column names, unlike _check_columns.
        known_columns: set[str] = {name.casefold() for name in self.columns}
        missing_columns: set[str] = referenced_columns(condition) - known_columns
        if missing_columns:
            raise ValueError(
                f"columns {sorted(missing_columns)} not in Rowracle columns "
                f"{list(self.columns)}"
            )
        filter_node: Filter = Filter(condition, self.node)
        return Rowracle(filter_node, self.client, self.columns)

    def execute(self, *, optimize_joins: bool = True) -> pd.DataFrame:
        """Run the plan.

        By default the model chooses strategy and SigLIP ``top_k`` for every text x image
        semantic join that has strategy AUTO, at the cost of one more request per join.
        Verify then runs after image_caption only. ``optimize_joins=False`` keeps the
        fixed AUTO settings.
        """
        plan: Node = optimize(self.node)
        if optimize_joins:
            plan = enable_join_selection(plan)
        return pd.DataFrame(list(plan), columns=list(self.columns))
