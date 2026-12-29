"""Fake LLM clients: no network, no cost.

``FakeClient.complete`` records every request. A subclass only overrides ``reply``.
"""

import json
import re
import threading
from collections.abc import Callable

from aidm_semantic_query.llm.client import LLMClient, LLMStats, Message
from aidm_semantic_query.llm.type import ReasoningEffort


def user_text(messages: list[Message]) -> str:
    """Return the text of the user message, without its images."""
    content: str | list[dict[str, str]] = messages[1]["content"]
    if isinstance(content, str):
        return content
    return "".join(part["text"] for part in content if part["type"] == "text")


def column_value(messages: list[Message], column: str) -> str:
    """Return the value of ``column`` that the prompt shows to the model."""
    match: re.Match[str] | None = re.search(
        rf"\[{column}\]: «(.*?)»", user_text(messages)
    )
    assert match is not None, f"the prompt does not contain the column {column!r}"
    return match[1]


class FakeClient(LLMClient):
    """Stand-in for ``LLMClient`` that always returns the same answer.

    It never calls the API proxy, so tests spend no budget and need no VPN.
    """

    def __init__(self, answer: str = "True") -> None:
        # Skip LLMClient.__init__: it needs a Config and sets up the real client.
        self.answer: str = answer
        self.model: str = "fake"
        self.temperature: float = 0.0
        self.max_completion_tokens: int = 0
        self.stats: LLMStats = LLMStats()
        self._stats_lock: threading.Lock = threading.Lock()
        self.debug: bool = False
        #: Every request received, so tests can check what was sent to the model.
        self.requests: list[list[Message]] = []
        #: The effort asked for by each request, None when the caller left it open.
        self.efforts: list[ReasoningEffort | None] = []

    def complete(
        self,
        messages: list[Message],
        reasoning_effort: ReasoningEffort | None = None,
    ) -> str:
        """Record the request and return ``reply``."""
        with self._stats_lock:
            self.efforts.append(reasoning_effort)
            # A copy, because a retry appends to the caller's list.
            self.requests.append(list(messages))
            self.stats.calls += 1
        return self.reply(messages)

    def reply(self, messages: list[Message]) -> str:
        """Return the answer to one request. Rows run in parallel, so do not rely on order."""
        return self.answer

    def reset_stats(self) -> None:
        """Start counting from zero, like ``LLMClient.reset_stats``."""
        self.stats = LLMStats()


class ScriptedClient(FakeClient):
    """Returns the scripted answers in order; the last one repeats forever.

    Only for tests that send one request at a time.
    """

    def __init__(self, answers: list[str]) -> None:
        super().__init__()
        self.answers: list[str] = answers

    def reply(self, messages: list[Message]) -> str:
        return self.answers[min(len(self.requests), len(self.answers)) - 1]


class DoublingClient(FakeClient):
    """Answers with twice the id found in the prompt."""

    def reply(self, messages: list[Message]) -> str:
        return json.dumps({"test_column": 2 * int(column_value(messages, "id"))})


class ItemClient(FakeClient):
    """Answers with ``answer_item(value)`` for the first column of every row.

    A batch request gets one answer per item number, a single row gets a plain answer.
    """

    def __init__(self, answer_item: Callable[[str], object]) -> None:
        super().__init__()
        self.answer_item: Callable[[str], object] = answer_item

    def reply(self, messages: list[Message]) -> str:
        text: str = user_text(messages)
        items: list[tuple[str, str]] = re.findall(
            r"Item (\d+):\n\[\w+\]: «(.*?)»", text
        )
        if items:
            return json.dumps(
                {number: self.answer_item(value) for number, value in items}
            )
        return json.dumps(self.answer_item(re.findall(r"«(.*?)»", text)[0]))
