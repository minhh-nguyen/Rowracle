"""``SemQ.join``: the relational join, so no LLM request is involved."""

import pandas as pd
import pytest

from aidm_semantic_query.api.sem_q import SemQ
from tests.support.fake_clients import FakeClient


def dataset(columns: dict[str, list[object]]) -> SemQ:
    return SemQ.from_frame(pd.DataFrame(columns), FakeClient())


def test_sem_q_join_with_different_key_names() -> None:
    movies: SemQ = dataset({"title": ["Up", "Heat"], "year": [2009, 1995]})
    directors: SemQ = dataset({"name": ["Heat"], "director": ["Mann"]})

    result: pd.DataFrame = movies.join(directors, "title", "name").execute()

    assert result.to_dict(orient="records") == [
        {"title": "Heat", "year": 1995, "name": "Heat", "director": "Mann"}
    ]


def test_sem_q_join_keeps_a_shared_key_once() -> None:
    movies: SemQ = dataset({"title": ["Heat"], "year": [1995]})
    directors: SemQ = dataset({"title": ["Heat"], "director": ["Mann"]})

    joined: SemQ = movies.join(directors, "title", "title")

    assert joined.columns == ("title", "year", "director")
    assert list(joined.execute().columns) == ["title", "year", "director"]


def test_sem_q_join_where_runs_before_the_join() -> None:
    roles: SemQ = dataset({"Title": ["Up", "Heat"], "role": ["Bob", "Ann"]})
    texts: SemQ = dataset({"title": ["Up", "Heat"], "text": ["t1", "t2"]})

    result: pd.DataFrame = (
        roles.where("role = 'Bob'").join(texts, "Title", "title").execute()
    )

    assert result["text"].tolist() == ["t1"]


def test_sem_q_join_rejects_a_shared_column_that_is_not_the_key() -> None:
    left: SemQ = dataset({"a": [1], "year": [1]})
    right: SemQ = dataset({"b": [1], "year": [2]})

    with pytest.raises(ValueError, match="year"):
        left.join(right, "a", "b")


@pytest.mark.parametrize(("left_on", "right_on"), [("nope", "b"), ("a", "nope")])
def test_sem_q_join_rejects_an_unknown_key(left_on: str, right_on: str) -> None:
    with pytest.raises(ValueError, match="nope"):
        dataset({"a": [1]}).join(dataset({"b": [1]}), left_on, right_on)
