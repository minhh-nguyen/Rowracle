# Scripts

One-off utilities that the package does not import. Benchmark queries are in `benchmark/`; importable
logic belongs in `src/aidm_semantic_query/`.

| Script                    | What it does                                                                            |
| ------------------------- | --------------------------------------------------------------------------------------- |
| `tune_labels_per_call.py` | Repeats the q2a or q7 join with several `LABELS_PER_CALL` values; one JSON line per run |
| `usage.sh`                | Prints the remaining monthly API budget (`sh scripts/usage.sh`)                         |

```bash
uv run --env-file .env python -m scripts.tune_labels_per_call --query q7 --sizes 25 100 --output results.jsonl
```

The tuning script sends real requests. Its join conditions are older than the ones in the benchmarks
(its q7 still filters Europe first). It calls `sem_join` with its defaults, so `verify` is on, and with the
`siglip` extra installed the image prefilter is applied to its joins too.
