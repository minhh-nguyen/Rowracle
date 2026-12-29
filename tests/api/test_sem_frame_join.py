"""``SemFrame.join``: the relational join, so no LLM request is involved."""

import pandas as pd
import pytest

from aidm_semantic_query.api.sem_frame import SemFrame
from tests.support.fake_clients import FakeClient


def dataset(columns: dict[str, list[object]]) -> SemFrame:
    return SemFrame.from_frame(pd.DataFrame(columns), FakeClient())


def test_sem_frame_join_with_different_key_names() -> None:
    movies: SemFrame = dataset({"title": ["Up", "Heat"], "year": [2009, 1995]})
    directors: SemFrame = dataset({"name": ["Heat"], "director": ["Mann"]})

    result: pd.DataFrame = movies.join(directors, "title", "name").execute()

    assert result.to_dict(orient="records") == [
        {"title": "Heat", "year": 1995, "name": "Heat", "director": "Mann"}
    ]


def test_sem_frame_join_keeps_a_shared_key_once() -> None:
    movies: SemFrame = dataset({"title": ["Heat"], "year": [1995]})
    directors: SemFrame = dataset({"title": ["Heat"], "director": ["Mann"]})

    joined: SemFrame = movies.join(directors, "title", "title")

    assert joined.columns == ("title", "year", "director")
    assert list(joined.execute().columns) == ["title", "year", "director"]


def test_sem_frame_join_where_runs_before_the_join() -> None:
    roles: SemFrame = dataset({"Title": ["Up", "Heat"], "role": ["Bob", "Ann"]})
    texts: SemFrame = dataset({"title": ["Up", "Heat"], "text": ["t1", "t2"]})

    result: pd.DataFrame = (
        roles.where("role = 'Bob'").join(texts, "Title", "title").execute()
    )

    assert result["text"].tolist() == ["t1"]


def test_sem_frame_join_rejects_a_shared_column_that_is_not_the_key() -> None:
    left: SemFrame = dataset({"a": [1], "year": [1]})
    right: SemFrame = dataset({"b": [1], "year": [2]})

    with pytest.raises(ValueError, match="year"):
        left.join(right, "a", "b")


@pytest.mark.parametrize(("left_on", "right_on"), [("nope", "b"), ("a", "nope")])
def test_sem_frame_join_rejects_an_unknown_key(left_on: str, right_on: str) -> None:
    with pytest.raises(ValueError, match="nope"):
        dataset({"a": [1]}).join(dataset({"b": [1]}), left_on, right_on)
