import pandas as pd

from aidm_semantic_query.api.sem_frame import SemFrame
from tests.client.fake_client import FakeClient


def test_filter_after_sem_filter_is_pushed_down() -> None:
    client: FakeClient = FakeClient(answer="True")
    frame: pd.DataFrame = pd.DataFrame({"id": [1, 2, 3, 4, 5], "name": list("abcde")})

    result: pd.DataFrame = (
        SemFrame.from_frame(frame, client)
        .sem_filter("Valid? {name}")
        .where("id < 3")
        .execute()
    )

    assert result["id"].tolist() == [1, 2]
    assert client.stats.calls == 2  # 5 without pushdown


def make_people(client: FakeClient) -> SemFrame:
    frame: pd.DataFrame = pd.DataFrame({"id": [1, 2, 3, 4, 5], "name": list("abcde")})
    return SemFrame.from_frame(frame, client)


def test_stuck_filter_does_not_block_the_next_one() -> None:
    client: FakeClient = FakeClient(answer='{"language": "German"}')

    result: pd.DataFrame = (
        make_people(client)
        .sem_map("Language of {name}?", {"language": "the language"})
        .where("language = 'German'")
        .where("id < 3")
        .execute()
    )

    assert result["id"].tolist() == [1, 2]
    assert client.stats.calls == 2  # 5 if the first filter blocks the second


def test_filter_is_not_pushed_below_limit() -> None:
    client: FakeClient = FakeClient(answer="True")

    result: pd.DataFrame = (
        make_people(client)
        .sem_filter("Valid? {name}")
        .limit(3)
        .where("id > 1")
        .execute()
    )

    assert result["id"].tolist() == [2, 3]


def test_filter_after_sem_join_is_pushed_into_its_side() -> None:
    client: FakeClient = FakeClient(answer="True")
    cities: SemFrame = SemFrame.from_frame(
        pd.DataFrame({"city": ["Bonn", "Ulm"]}), client
    )

    result: pd.DataFrame = (
        make_people(client)
        .sem_join(cities, "Does {name} live in {city}?")
        .where("id = 1")
        .execute()
    )

    assert result["city"].tolist() == ["Bonn", "Ulm"]
    assert client.stats.calls == 2  # 1 person x 2 cities, 10 without pushdown


def test_column_names_in_where_ignore_case() -> None:
    client: FakeClient = FakeClient(answer='{"language": "German"}')

    result: pd.DataFrame = (
        make_people(client)
        .sem_map("Language of {name}?", {"language": "the language"})
        .where("ID < 3 AND Language = 'German'")
        .execute()
    )

    assert result["id"].tolist() == [1, 2]


def test_sql_value_keyword_is_not_a_column() -> None:
    frame: pd.DataFrame = pd.DataFrame({"day": pd.to_datetime(["2020-01-01"])})

    result: pd.DataFrame = (
        SemFrame.from_frame(frame, FakeClient()).where("day < current_date").execute()
    )

    assert len(result) == 1
