"""Retry behaviour of LLMClient. The proxy call is replaced: no network, no cost."""

from typing import Any

import pytest
import requests

from aidm_semantic_query.llm import client as client_module
from aidm_semantic_query.llm.client import (
    MAX_CONNECTION_ATTEMPTS,
    LLMClient,
    Message,
)
from aidm_semantic_query.types import Config, Model

MESSAGES: list[Message] = [{"role": "user", "content": "Say True"}]
RESPONSE: dict[str, Any] = {
    "model": Model.LUNA.value,
    "choices": [{"message": {"content": "True"}}],
    "usage": {"prompt_tokens": 10, "completion_tokens": 2},
}


class FakeProxy:
    """Raises the given errors one per call, then answers normally."""

    def __init__(self, *errors: Exception) -> None:
        self.errors: list[Exception] = list(errors)
        self.call_count: int = 0

    def __call__(self, request: dict[str, Any]) -> dict[str, Any]:
        self.call_count += 1
        if self.errors:
            raise self.errors.pop(0)
        return RESPONSE


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record the requested waits instead of sleeping."""
    recorded_waits: list[float] = []
    monkeypatch.setattr(client_module.time, "sleep", recorded_waits.append)
    return recorded_waits


def use_proxy(monkeypatch: pytest.MonkeyPatch, proxy: FakeProxy) -> LLMClient:
    monkeypatch.setattr(client_module, "execute_chat_completions_request", proxy)
    return LLMClient(Config(model=Model.LUNA))


def test_success_needs_one_call_and_no_wait(
    monkeypatch: pytest.MonkeyPatch, waits: list[float]
) -> None:
    proxy: FakeProxy = FakeProxy()
    client: LLMClient = use_proxy(monkeypatch, proxy)

    assert client.complete(MESSAGES) == "True"
    assert proxy.call_count == 1
    assert waits == []


@pytest.mark.parametrize(
    "error",
    [
        requests.ConnectionError("Connection reset by peer"),
        requests.ConnectTimeout("connect timed out"),
        requests.ReadTimeout("read timed out"),
    ],
)
def test_connection_failure_is_retried(
    monkeypatch: pytest.MonkeyPatch, waits: list[float], error: Exception
) -> None:
    proxy: FakeProxy = FakeProxy(error)
    client: LLMClient = use_proxy(monkeypatch, proxy)

    assert client.complete(MESSAGES) == "True"
    assert proxy.call_count == 2
    assert waits == [1]


def test_wait_doubles_and_the_last_attempt_can_succeed(
    monkeypatch: pytest.MonkeyPatch, waits: list[float]
) -> None:
    errors: list[Exception] = [
        requests.ConnectionError("reset") for _ in range(MAX_CONNECTION_ATTEMPTS - 1)
    ]
    proxy: FakeProxy = FakeProxy(*errors)
    client: LLMClient = use_proxy(monkeypatch, proxy)

    assert client.complete(MESSAGES) == "True"
    assert proxy.call_count == MAX_CONNECTION_ATTEMPTS
    assert waits == [2**attempt for attempt in range(MAX_CONNECTION_ATTEMPTS - 1)]
    # Retries of one request count as one call.
    assert client.stats.calls == 1


def test_error_reaches_the_caller_after_all_attempts(
    monkeypatch: pytest.MonkeyPatch, waits: list[float]
) -> None:
    errors: list[Exception] = [
        requests.ConnectionError("reset") for _ in range(MAX_CONNECTION_ATTEMPTS)
    ]
    proxy: FakeProxy = FakeProxy(*errors)
    client: LLMClient = use_proxy(monkeypatch, proxy)

    with pytest.raises(requests.ConnectionError):
        client.complete(MESSAGES)
    assert proxy.call_count == MAX_CONNECTION_ATTEMPTS
    assert client.stats.calls == 0


def test_http_error_is_not_retried(
    monkeypatch: pytest.MonkeyPatch, waits: list[float]
) -> None:
    proxy: FakeProxy = FakeProxy(requests.HTTPError("400 Client Error"))
    client: LLMClient = use_proxy(monkeypatch, proxy)

    with pytest.raises(requests.HTTPError):
        client.complete(MESSAGES)
    assert proxy.call_count == 1
    assert waits == []
