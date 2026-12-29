"""Specification of the chainable ``SemFrame`` API, checked offline with ``FakeClient``."""

import pandas as pd
import pytest

from aidm_semantic_query.api.sem_frame import SemFrame
from tests.support.fake_clients import FakeClient

PEOPLE: pd.DataFrame = pd.DataFrame(
    {
        "id": [1, 2, 3, 4, 5],
        "name": ["Alice", "Bob", "Charlie", "David", "Emma"],
        "team": ["red", "blue", "red", "blue", "red"],
    }
)
CITIES: pd.DataFrame = pd.DataFrame({"city": ["Berlin", "Paris"]})
ALL_COLUMNS: list[str] = ["id", "name", "team"]


def make_people(client: FakeClient) -> SemFrame:
    """Return a fresh dataset over the five test people."""
    return SemFrame.from_frame(PEOPLE, client)


# --- from_frame and execute ---------------------------------------------------


def test_execute_without_operators_returns_the_frame() -> None:
    client: FakeClient = FakeClient()

    result: pd.DataFrame = make_people(client).execute()

    assert result.to_dict(orient="records") == PEOPLE.to_dict(orient="records")
    assert client.stats.calls == 0


def test_building_a_plan_sends_no_request() -> None:
    client: FakeClient = FakeClient()

    make_people(client).sem_filter("Valid? {name}").count()

    assert client.stats.calls == 0


def test_operators_do_not_change_the_original_dataset() -> None:
    people: SemFrame = make_people(FakeClient())

    people.where("id = 1")
    people.project("name")

    assert people.columns == ("id", "name", "team")
    assert len(people.execute()) == 5


# --- where ---------------------------------------------------------------------


def test_where_filters_before_the_model() -> None:
    client: FakeClient = FakeClient(answer="True")

    result: pd.DataFrame = (
        make_people(client).where("id <= 2").sem_filter("Valid? {name}").execute()
    )

    assert result["id"].tolist() == [1, 2]
    assert client.stats.calls == 2


def test_two_where_calls_are_combined_with_and() -> None:
    result: pd.DataFrame = (
        make_people(FakeClient()).where("id = 1 OR id = 2").where("id > 1").execute()
    )

    # Without parentheses this would be "id = 1 OR (id = 2 AND id > 1)".
    assert result["id"].tolist() == [2]


def test_where_after_sem_filter_runs_before_the_model() -> None:
    client: FakeClient = FakeClient(answer="True")

    result: pd.DataFrame = (
        make_people(client).sem_filter("Valid? {name}").where("id = 1").execute()
    )

    assert result["id"].tolist() == [1]
    assert client.stats.calls == 1


def test_where_alone_sends_no_request() -> None:
    client: FakeClient = FakeClient()

    result: pd.DataFrame = make_people(client).where("team = 'red'").execute()

    assert result["name"].tolist() == ["Alice", "Charlie", "Emma"]
    assert result.columns.tolist() == ALL_COLUMNS
    assert client.stats.calls == 0


def test_where_accepts_a_string_literal() -> None:
    result: pd.DataFrame = make_people(FakeClient()).where("name = 'Bob'").execute()

    assert result["id"].tolist() == [2]


def test_or_in_the_second_where_stays_grouped() -> None:
    result: pd.DataFrame = (
        make_people(FakeClient()).where("id > 1").where("id = 1 OR id = 2").execute()
    )

    # Without parentheses this would be "id > 1 AND id = 1 OR id = 2".
    assert result["id"].tolist() == [2]


def test_three_where_calls_keep_every_condition() -> None:
    result: pd.DataFrame = (
        make_people(FakeClient())
        .where("team = 'red'")
        .where("id > 1")
        .where("id < 5")
        .execute()
    )

    assert result["id"].tolist() == [3]


def test_where_without_matches_keeps_columns_and_sends_no_request() -> None:
    client: FakeClient = FakeClient()

    result: pd.DataFrame = (
        make_people(client).where("id > 100").sem_filter("Valid? {name}").execute()
    )

    assert result.empty
    assert result.columns.tolist() == ALL_COLUMNS
    assert client.stats.calls == 0


def test_where_branches_do_not_affect_each_other() -> None:
    people: SemFrame = make_people(FakeClient())

    red: SemFrame = people.where("team = 'red'")
    blue: SemFrame = people.where("team = 'blue'")

    assert red.execute()["id"].tolist() == [1, 3, 5]
    assert blue.execute()["id"].tolist() == [2, 4]
    assert people.execute()["id"].tolist() == [1, 2, 3, 4, 5]


def test_where_with_unknown_column_fails_while_building() -> None:
    client: FakeClient = FakeClient()

    with pytest.raises(ValueError, match="salary"):
        make_people(client).where("salary > 0")

    assert client.stats.calls == 0


def test_where_on_a_mapped_column_stays_above_sem_map() -> None:
    client: FakeClient = FakeClient(answer='{"language": "German"}')

    result: pd.DataFrame = (
        make_people(client)
        .sem_map("Language of {name}?", {"language": "the language"})
        .where("language = 'German'")
        .execute()
    )

    # The column exists only after the map, so every row is still mapped.
    assert result["id"].tolist() == [1, 2, 3, 4, 5]
    assert client.stats.calls == 5


# --- sem_filter ----------------------------------------------------------------


def test_empty_result_keeps_columns() -> None:
    client: FakeClient = FakeClient(answer="False")

    result: pd.DataFrame = make_people(client).sem_filter("Valid? {name}").execute()

    assert result.empty
    assert result.columns.tolist() == ALL_COLUMNS
    assert client.stats.calls == 5


def test_two_semantic_filters_chain() -> None:
    client: FakeClient = FakeClient(answer="True")

    result: pd.DataFrame = (
        make_people(client)
        .sem_filter("Valid? {name}")
        .sem_filter("Is {team} a colour?")
        .execute()
    )

    assert len(result) == 5
    assert client.stats.calls == 10


# --- sem_map -------------------------------------------------------------------


def test_sem_map_adds_the_output_column() -> None:
    client: FakeClient = FakeClient(answer='{"language": "English"}')

    mapped: SemFrame = make_people(client).sem_map(
        "Language of {name}?", {"language": "the language"}
    )
    result: pd.DataFrame = mapped.execute()

    assert mapped.columns == ("id", "name", "team", "language")
    assert result.columns.tolist() == ["id", "name", "team", "language"]
    assert result["language"].tolist() == ["English"] * 5
    assert client.stats.calls == 5


def test_sem_map_replaces_a_column_with_the_same_name() -> None:
    client: FakeClient = FakeClient(answer='{"name": "X"}')

    mapped: SemFrame = make_people(client).sem_map(
        "Anonymise {name}", {"name": "an anonymous name"}
    )

    # The replaced column moves to the end, like in sem_map itself.
    assert mapped.columns == ("id", "team", "name")
    assert mapped.execute()["name"].tolist() == ["X"] * 5


def test_sem_map_on_empty_input_keeps_columns() -> None:
    client: FakeClient = FakeClient(answer='{"language": "English"}')

    result: pd.DataFrame = (
        make_people(client)
        .where("id > 100")
        .sem_map("Language of {name}?", {"language": "the language"})
        .execute()
    )

    assert result.columns.tolist() == ["id", "name", "team", "language"]
    assert client.stats.calls == 0


# --- project and limit ----------------------------------------------------------


def test_project_keeps_the_chosen_columns_in_order() -> None:
    result: pd.DataFrame = make_people(FakeClient()).project("team", "id").execute()

    assert result.columns.tolist() == ["team", "id"]
    assert len(result) == 5


def test_project_unknown_column_fails_before_any_request() -> None:
    client: FakeClient = FakeClient()

    with pytest.raises(ValueError):
        make_people(client).sem_filter("Valid? {name}").project("salary")

    assert client.stats.calls == 0


def test_limit_keeps_the_first_rows() -> None:
    result: pd.DataFrame = make_people(FakeClient()).limit(2).execute()

    assert result["id"].tolist() == [1, 2]
    assert result.columns.tolist() == ALL_COLUMNS


def test_limit_stops_the_semantic_filter_early() -> None:
    client: FakeClient = FakeClient(answer="True")
    many_rows: pd.DataFrame = pd.DataFrame({"id": range(100)})

    result: pd.DataFrame = (
        SemFrame.from_frame(many_rows, client)
        .sem_filter("Is {id} a number?")
        .limit(1)
        .execute()
    )

    assert len(result) == 1
    # SemFilter has at most 20 requests in flight.
    assert client.stats.calls <= 20


# --- count, group_by, order_by --------------------------------------------------


def test_count_returns_one_row() -> None:
    result: pd.DataFrame = (
        make_people(FakeClient(answer="True"))
        .sem_filter("Valid? {name}")
        .count("people_count")
        .execute()
    )

    assert result.to_dict(orient="records") == [{"people_count": 5}]


def test_count_of_nothing_is_zero() -> None:
    result: pd.DataFrame = (
        make_people(FakeClient(answer="False")).sem_filter("Valid? {name}").count()
    ).execute()

    assert result.to_dict(orient="records") == [{"count": 0}]


def test_group_by_counts_rows_per_group() -> None:
    grouped: SemFrame = make_people(FakeClient()).group_by("team")

    assert grouped.columns == ("team", "row_count")
    assert grouped.execute().to_dict(orient="records") == [
        {"team": "red", "row_count": 3},
        {"team": "blue", "row_count": 2},
    ]


def test_group_by_unknown_column_raises() -> None:
    with pytest.raises(ValueError):
        make_people(FakeClient()).group_by("salary")


def test_order_by_descending_then_limit() -> None:
    result: pd.DataFrame = (
        make_people(FakeClient()).order_by("id", descending=True).limit(2).execute()
    )

    assert result["id"].tolist() == [5, 4]
    assert result.columns.tolist() == ALL_COLUMNS


def test_order_by_unknown_column_raises() -> None:
    with pytest.raises(ValueError):
        make_people(FakeClient()).order_by("salary")


# --- sem_join -------------------------------------------------------------------


def test_sem_join_returns_columns_of_both_sides() -> None:
    client: FakeClient = FakeClient(answer="True")
    people: SemFrame = make_people(client).where("id <= 2").project("name")
    cities: SemFrame = SemFrame.from_frame(CITIES, client)

    joined: SemFrame = people.sem_join(cities, "{name} lives in {city}")
    result: pd.DataFrame = joined.execute()

    assert joined.columns == ("name", "city")
    assert result.columns.tolist() == ["name", "city"]
    assert len(result) == 4
    assert client.stats.calls == 4


def test_sem_join_without_matches_keeps_columns() -> None:
    client: FakeClient = FakeClient(answer="False")
    cities: SemFrame = SemFrame.from_frame(CITIES, client)

    result: pd.DataFrame = (
        make_people(client)
        .project("name")
        .sem_join(cities, "{name} lives in {city}")
        .execute()
    )

    assert result.empty
    assert result.columns.tolist() == ["name", "city"]


def test_sem_join_with_shared_column_names_raises() -> None:
    client: FakeClient = FakeClient()

    with pytest.raises(ValueError):
        make_people(client).sem_join(
            make_people(client), "{name} is friends with {team}"
        ).execute()

    assert client.stats.calls == 0


# --- invalid plans fail while being built, before any request ---------------------


@pytest.mark.parametrize("instruction", ["Ok? {nmae}", "Ok?"])
def test_bad_sem_filter_instruction_fails_before_any_request(instruction: str) -> None:
    client: FakeClient = FakeClient()
    valid_people: SemFrame = make_people(client).sem_filter("Valid? {name}")

    with pytest.raises(ValueError):
        valid_people.sem_filter(instruction)

    assert client.stats.calls == 0


def test_bad_sem_map_instruction_fails_before_any_request() -> None:
    client: FakeClient = FakeClient()
    valid_people: SemFrame = make_people(client).sem_filter("Valid? {name}")

    with pytest.raises(ValueError):
        valid_people.sem_map("Language of {nmae}?", {"language": "the language"})

    assert client.stats.calls == 0


def test_instruction_may_use_a_column_added_by_sem_map() -> None:
    mapped: SemFrame = make_people(FakeClient()).sem_map(
        "Language of {name}?", {"language": "the language"}
    )

    filtered: SemFrame = mapped.sem_filter("Is {language} European?")

    assert filtered.columns == ("id", "name", "team", "language")


@pytest.mark.parametrize(
    "join_prompt",
    [
        "{name} lives in {town}",  # unknown column
        "{name} is nice",  # nothing from the right side
        "{city} is nice",  # nothing from the left side
        "They match",  # no column at all
    ],
)
def test_bad_join_prompt_fails_before_any_request(join_prompt: str) -> None:
    client: FakeClient = FakeClient()
    valid_people: SemFrame = make_people(client).sem_filter("Valid? {name}")
    cities: SemFrame = SemFrame.from_frame(CITIES, client)

    with pytest.raises(ValueError):
        valid_people.sem_join(cities, join_prompt)

    assert client.stats.calls == 0


def test_join_with_shared_columns_fails_before_any_request() -> None:
    client: FakeClient = FakeClient()
    valid_people: SemFrame = make_people(client).sem_filter("Valid? {name}")

    with pytest.raises(ValueError):
        valid_people.sem_join(make_people(client), "{name} knows {team}")

    assert client.stats.calls == 0


def test_project_without_columns_raises() -> None:
    with pytest.raises(ValueError):
        make_people(FakeClient()).project()


def test_group_by_without_columns_raises() -> None:
    with pytest.raises(ValueError):
        make_people(FakeClient()).group_by()


def test_negative_limit_raises_while_building() -> None:
    with pytest.raises(ValueError):
        make_people(FakeClient()).limit(-1)


def test_limit_zero_returns_no_rows() -> None:
    client: FakeClient = FakeClient()

    result: pd.DataFrame = (
        make_people(client).sem_filter("Valid? {name}").limit(0).execute()
    )

    assert result.empty
    assert result.columns.tolist() == ALL_COLUMNS
    assert client.stats.calls == 0
