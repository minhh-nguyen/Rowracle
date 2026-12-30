# Tests

All tests are offline: they use fake clients and spend no budget.

```bash
uv run python -m pytest                           # all tests
uv run python -m pytest tests/sem_ops             # one layer
uv run python -m pytest tests/api/test_rowracle.py  # one file
uv run python -m pytest -k limit                  # tests whose name contains "limit"
```

## Layout

The folders follow `src/rowracle/`; test a behaviour at the layer that owns it.

| Folder              | Tests                                                                          |
| ------------------- | ------------------------------------------------------------------------------ |
| `api/`              | `Rowracle`: column names, `batch_size`, errors raised before any request       |
| `plan/`             | the optimizer and the join selector; `relational/` and `semantic/` plan nodes  |
| `sem_ops/`          | operators on DataFrames: prompts, answer parsing, retries, batching, images    |
| `sem_ops/sem_join/` | one file per join concern: strategy choice, classify, image caption, prefilter |
| `llm/`              | `LLMClient`                                                                    |
| `support/`          | shared fakes, images and tables; no tests                                      |

`test_benchmark.py` covers `benchmark.py`.

## Writing a test

- For a fake model, subclass `FakeClient` and override only `reply()`. `complete()` already records
  the request, the effort and the call count, and is thread-safe.
- Read the prompt with `user_text()` and `column_value()`, not by indexing into the message.
- Rows run in parallel: `ScriptedClient` (answers in order) is only for one request at a time.
- Make image files with `write_png()`. `conftest.py` turns the SigLIP prefilter off; install a
  `FakePrefilter` with `use_prefilter()` when a test needs one.
- Shared code goes to `support/`; never import from another `test_*.py` file.
