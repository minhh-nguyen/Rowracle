import json
import re

from aidm_semantic_query.llm.client import Message
from aidm_semantic_query.llm.type import ReasoningEffort
from tests.client.fake_client import FakeClient


class DoublingClient(FakeClient):
    """Fake client that answers with twice the id found in the prompt."""

    def complete(
        self,
        messages: list[Message],
        reasoning_effort: ReasoningEffort | None = None,
    ) -> str:
        super().complete(messages)  # still records the request and counts the call
        match: re.Match[str] | None = re.search(
            r"\[id\]: «(\d+)»", messages[1]["content"]
        )
        assert match is not None, "the prompt does not contain the id column"
        return json.dumps({"test_column": 2 * int(match.group(1))})
