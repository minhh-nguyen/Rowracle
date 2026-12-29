"""Shared pytest fixtures."""

import pytest

from aidm_semantic_query.sem_ops.sem_join import core as join_core
from tests.support.fake_clients import FakeClient


@pytest.fixture
def client() -> FakeClient:
    """Return a fake client so tests never call the API."""
    return FakeClient()


@pytest.fixture(autouse=True)
def no_siglip(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must not load the real model; "auto" then means no prefilter."""
    monkeypatch.setattr(join_core, "_load_prefilter", lambda: None)
