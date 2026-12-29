"""The relational ``Join`` node: a hash join that streams its left side."""

from collections.abc import Iterator
from dataclasses import dataclass

import pytest

from aidm_semantic_query.plan.operators import Join, Limit, Row


@dataclass
class Rows:
    """A child node that records how it was read."""

    rows: list[Row]
    scans: int = 0
    pulled: int = 0

    def __iter__(self) -> Iterator[Row]:
        self.scans += 1
        for row in self.rows:
            self.pulled += 1
            yield row


def join_rows(left: list[Row], right: list[Row]) -> list[Row]:
    return list(Join(Rows(left), Rows(right), left_on="a", right_on="b"))


def test_matches_every_pair_in_left_order() -> None:
    left: list[Row] = [{"a": 1, "l": "x"}, {"a": 2, "l": "y"}, {"a": 3, "l": "z"}]
    right: list[Row] = [{"b": 2, "r": "p"}, {"b": 1, "r": "q"}, {"b": 2, "r": "s"}]

    assert join_rows(left, right) == [
        {"a": 1, "l": "x", "b": 1, "r": "q"},
        {"a": 2, "l": "y", "b": 2, "r": "p"},
        {"a": 2, "l": "y", "b": 2, "r": "s"},
    ]


@pytest.mark.parametrize("missing", [None, float("nan")])
def test_null_keys_never_match(missing: float | None) -> None:
    assert join_rows([{"a": missing}], [{"b": missing}]) == []


@pytest.mark.parametrize(("left", "right"), [([], [{"b": 1}]), ([{"a": 1}], [])])
def test_an_empty_side_gives_no_rows(left: list[Row], right: list[Row]) -> None:
    assert join_rows(left, right) == []


def test_each_child_is_scanned_once() -> None:
    left: Rows = Rows([{"a": 1}, {"a": 2}, {"a": 3}])
    right: Rows = Rows([{"b": 1}, {"b": 2}])

    list(Join(left, right, left_on="a", right_on="b"))

    assert (left.scans, right.scans) == (1, 1)


def test_limit_stops_reading_the_left_side_early() -> None:
    left: Rows = Rows([{"a": 1}, {"a": 1}, {"a": 1}])
    right: Rows = Rows([{"b": 1}])

    rows: list[Row] = list(Limit(1, Join(left, right, left_on="a", right_on="b")))

    assert len(rows) == 1
    assert left.pulled == 1  # the probe side streams
    assert right.pulled == 1  # the build side is read in full
