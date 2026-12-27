from dataclasses import dataclass, replace

import duckdb
import pandas as pd

from aidm_semantic_query.llm.client import LLMClient
from aidm_semantic_query.plan.node import (
    Count,
    GroupBy,
    Limit,
    Node,
    OrderBy,
    Project,
    SemFilter,
    SemJoin,
    SemMap,
    TableScan,
)


@dataclass(frozen=True)
class Dataset:
    node: Node
    client: LLMClient
    columns: tuple[str, ...]

    @classmethod
    def from_frame(cls, frame: pd.DataFrame, client: LLMClient) -> Dataset:
        connection: duckdb.DuckDBPyConnection = duckdb.connect()
        connection.register("input_table", frame)
        column_names: tuple[str, ...] = tuple(frame.columns)
        scan: TableScan = TableScan(connection, "input_table", column_names)
        return cls(scan, client, column_names)

    def _check_columns(self, *column_names: str) -> None:
        missing_columns: list[str] = [
            col for col in column_names if col not in self.columns
        ]

        if missing_columns:
            raise ValueError(f"{missing_columns} not exist in Dataset.columns")

    def sem_filter(self, instruction: str) -> Dataset:
        filtered: SemFilter = SemFilter(instruction, self.node, self.client)

        return Dataset(filtered, self.client, self.columns)  # filter keeps columns

    def execute(self) -> pd.DataFrame:
        return pd.DataFrame(list(self.node), columns=list(self.columns))

    def where(self, condition: str) -> Dataset:
        if not isinstance(self.node, TableScan):
            raise TypeError("where() must come before every other operator")

        combined: str = (
            f"({self.node.where}) AND ({condition})" if self.node.where else condition
        )
        scan: TableScan = replace(self.node, where=combined)  # dataclasses.replace

        return Dataset(scan, self.client, self.columns)

    def sem_map(self, instruction: str, output_columns: dict[str, str]) -> Dataset:
        mapped_node: SemMap = SemMap(
            instruction, self.node, self.client, output_columns
        )
        kept_columns: tuple[str, ...] = tuple(
            column for column in self.columns if column not in output_columns
        )

        return Dataset(mapped_node, self.client, (*kept_columns, *output_columns))

    def sem_join(self, join_data: Dataset, join_prompt: str) -> Dataset:
        joined_node: SemJoin = SemJoin(
            left_node=self.node,
            right_node=join_data.node,
            condition=join_prompt,
            client=self.client,
        )

        return Dataset(joined_node, self.client, (*self.columns, *join_data.columns))

    def project(self, *columns: str) -> Dataset:
        self._check_columns(*columns)

        projected: Project = Project(columns=columns, child=self.node)

        return Dataset(projected, self.client, columns)

    def limit(self, num_rows: int) -> Dataset:

        return Dataset(
            Limit(num_rows=num_rows, child=self.node), self.client, columns=self.columns
        )

    def count(self, output_column: str = "count") -> Dataset:

        return Dataset(
            Count(output_column=output_column, child=self.node),
            self.client,
            columns=(output_column,),
        )

    def group_by(self, *group_columns: str) -> Dataset:
        self._check_columns(*group_columns)
        grouped_by: GroupBy = GroupBy(group_columns, child=self.node)

        return Dataset(
            grouped_by, self.client, (*group_columns, grouped_by.row_count_column)
        )

    def order_by(self, *sort_column: str, descending: bool = False) -> Dataset:
        self._check_columns(*sort_column)

        return Dataset(
            OrderBy(*sort_column, child=self.node, descending=descending),
            self.client,
            self.columns,
        )
