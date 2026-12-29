"""sem_map sends rows in parallel; output order must match input order."""

import re
import threading
from typing import Any

import pandas as pd

from aidm_semantic_query.llm.client import Message
from aidm_semantic_query.llm.type import ReasoningEffort
from aidm_semantic_query.sem_ops.sem_map import sem_map
from tests.client.fake_client import FakeClient

INSTRUCTION: str = "Repeat the id. Id: {id}"
ROW_COUNT: int = 20


class PairedClient(FakeClient):
    """Answers only when two requests are waiting at the same time."""

    def __init__(self) -> None:
        super().__init__()
        self.barrier: threading.Barrier = threading.Barrier(2, timeout=2)

    def complete(
        self,
        messages: list[Message],
        reasoning_effort: ReasoningEffort | None = None,
    ) -> str:
        self.barrier.wait()  # a sequential sem_map times out here
        content: Any = messages[1]["content"]
        found: re.Match[str] | None = re.search(r"«(\d+)»", content)
        assert found is not None
        return f'{{"echo": {found[1]}}}'


def test_rows_run_in_parallel_and_keep_input_order() -> None:
    frame: pd.DataFrame = pd.DataFrame({"id": range(ROW_COUNT)})

    result: pd.DataFrame = sem_map(
        frame, INSTRUCTION, PairedClient(), {"echo": "the id"}
    )

    assert result["echo"].tolist() == list(range(ROW_COUNT))
