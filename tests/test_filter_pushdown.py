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
