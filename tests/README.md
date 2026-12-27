# Tests

All tests are offline: they use `FakeClient` (`client/fake_client.py`) and spend no budget.
What each file checks is listed in [../docs/features.md](../docs/features.md).

```bash
uv run python -m pytest                        # all tests
uv run python -m pytest tests/test_sem_map.py  # one file
uv run python -m pytest -k limit               # tests whose name contains "limit"
```
