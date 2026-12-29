"""The ``SemFilter`` node on its own and below ``Count``, ``Project`` and ``Limit``."""

import pandas as pd

from aidm_semantic_query.llm.client import Message
from aidm_semantic_query.plan.operators import Count, Limit, Project, Row, SemFilter
from tests.support.fake_clients import FakeClient, column_value, user_text
from tests.support.people import scan_people

INSTRUCTION: str = "Is this a valid name? Name: {name}"


def test_query_with_filter(client: FakeClient) -> None:
    filtered: SemFilter = SemFilter(
        instruction=INSTRUCTION,
        child=scan_people(where="id < 5"),
        client=client,
    )
    result: pd.DataFrame = pd.DataFrame(data=filtered, columns=["id", "name"])
    assert len(result) == 4
    assert result["id"].tolist() == [1, 2, 3, 4]


def test_semantic_filter_drops_rows_when_model_says_false() -> None:
    client: FakeClient = FakeClient(answer="False")
    filtered: SemFilter = SemFilter(
        instruction=INSTRUCTION,
        child=scan_people(),
        client=client,
    )
    assert list(filtered) == []
    # One request per row: the relational filter is the only thing that saves calls.
    assert client.stats.calls == 5


def test_only_named_columns_reach_the_model(client: FakeClient) -> None:
    filtered: SemFilter = SemFilter(
        instruction=INSTRUCTION,
        child=scan_people(where="id = 1"),
        client=client,
    )
    list(filtered)
    prompt: str = client.requests[0][1]["content"]
    assert "Alice" in prompt
    assert "[id]" not in prompt


def test_count_counts_rows_of_child(client: FakeClient) -> None:
    filtered: SemFilter = SemFilter(
        instruction=INSTRUCTION,
        child=scan_people(where="id < 5"),
        client=client,
    )
    counted: Count = Count(child=filtered, output_column="cnt")
    assert list(counted) == [{"cnt": 4}]
    # The relational filter ran first, so only 4 rows cost a request.
    assert client.stats.calls == 4


def test_count_is_zero_when_no_row_passes() -> None:
    client: FakeClient = FakeClient(answer="False")
    filtered: SemFilter = SemFilter(
        instruction=INSTRUCTION,
        child=scan_people(),
        client=client,
    )
    assert list(Count(child=filtered)) == [{"count": 0}]


def test_early_stop_limit(client: FakeClient) -> None:
    filtered: SemFilter = SemFilter(
        instruction=INSTRUCTION,
        child=scan_people(where="id < 5"),
        client=client,
    )
    limit_rows: int = 2
    projected: Project = Project(columns=("id",), child=filtered)
    limit: Limit = Limit(num_rows=limit_rows, child=projected)
    result: pd.DataFrame = pd.DataFrame(data=limit, columns=["id"])
    assert len(result) == limit_rows
    # Up to 20 requests are sent ahead, so calls can exceed the limit.
    assert client.stats.calls <= 20


# Parallel requests


ROW_COUNT: int = 45  # more than the 20 requests in flight
PARITY_INSTRUCTION: str = "Is this id even? Id: {id}"


class EvenIdClient(FakeClient):
    """Answers True for even ids and False for odd ids."""

    def reply(self, messages: list[Message]) -> str:
        return str(int(column_value(messages, "id")) % 2 == 0)


def make_rows() -> list[Row]:
    return [{"id": identifier} for identifier in range(ROW_COUNT)]


def test_kept_rows_keep_input_order() -> None:
    client: EvenIdClient = EvenIdClient()
    kept: list[Row] = list(
        SemFilter(instruction=PARITY_INSTRUCTION, child=make_rows(), client=client)
    )
    assert [row["id"] for row in kept] == [i for i in range(ROW_COUNT) if i % 2 == 0]


def test_one_call_per_row() -> None:
    client: EvenIdClient = EvenIdClient()
    list(SemFilter(instruction=PARITY_INSTRUCTION, child=make_rows(), client=client))
    assert client.stats.calls == ROW_COUNT


def test_a_batch_shows_integers_next_to_a_null_unchanged() -> None:
    """pandas would turn [1, None] into [1.0, NaN], and the prompt would change."""
    client: FakeClient = FakeClient('{"1": true, "2": true}')
    rows: list[Row] = [{"age": 1}, {"age": None}]

    list(
        SemFilter(
            instruction="Is {age} an age?", child=rows, client=client, batch_size=2
        )
    )

    prompt: str = user_text(client.requests[0])
    assert "«1»" in prompt
    assert "1.0" not in prompt


class AtLeastTwoClient(FakeClient):
    """Answers True for ids of 2 and above."""

    def reply(self, messages: list[Message]) -> str:
        return str(int(column_value(messages, "id")) >= 2)


def test_a_row_goal_doubles_the_requests_each_round() -> None:
    client: AtLeastTwoClient = AtLeastTwoClient()
    node: SemFilter = SemFilter(
        instruction=PARITY_INSTRUCTION, child=make_rows(), client=client, row_goal=1
    )

    assert list(Limit(num_rows=1, child=node)) == [{"id": 2}]
    assert client.stats.calls == 1 + 2  # not all 45 rows
