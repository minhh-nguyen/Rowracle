# Scripts

One-off, runnable utilities that are **not** imported by the package: data
migrations, index rebuilds, ad-hoc experiments.

Benchmark queries are not here: they live in `benchmark/` at the repository root.

Run them with:

```bash
uv run --env-file .env python scripts/<script>.py
```

Keep importable business logic in `src/aidm_semantic_query/` and make scripts
thin wrappers around it.

## Scripts

- `tune_labels_per_call.py`: repeats the q2a or q7 join with different `LABELS_PER_CALL` values and writes
  one JSON line per run. It sends real requests and spends budget. Its q2a wording is older than the one in
  `benchmark/mmqa_q2a.py`.
- `usage.sh`: prints the remaining monthly API budget.
