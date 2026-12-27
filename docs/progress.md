# Project progress

Updated: 2026-12-27 (commit `7a1e218` plus uncommitted `Dataset` checks). Compiled from the code, `git log` and `examples/bench/`. Labels:

- **[code]** read in the code or covered by the offline tests.
- **[run]** measured in a real API run.
- **[estimate]** reasoned, not measured.

See also [features.md](features.md) and [edge-cases.md](edge-cases.md).

## 1. Health check (2026-12-27)

- `uv run python -m pytest`: **189 passed** [code].
- All 9 benchmarks ran 3 times each against the real API without errors [run].
- CI on GitHub passed for `59df6f8` [run].

## 2. Assignment requirements (`part-2-instructions.md`)

| Requirement         | State           | Notes                                                                                   |
| ------------------- | --------------- | --------------------------------------------------------------------------------------- |
| Semantic filter     | Done            | `sem_filter` / `SemFilter`, text and image                                              |
| Semantic map        | Done            | `sem_map` / `SemMap`, text and image                                                    |
| Semantic join       | Done            | `sem_join` / `SemJoin`: `nested` and `classify` strategies; `embedding` not implemented |
| Projection          | Done            | `Project`                                                                               |
| Relational filter   | **Partial**     | Only `TableScan(where=...)`; no filter node for intermediate rows                       |
| Relational join     | **Partial**     | No join node; benchmarks join in a DuckDB view before the scan                          |
| `GROUP BY`          | **Partial**     | `COUNT(*)` only                                                                         |
| `ORDER BY`          | Done            | One column; fails on `None` values                                                      |
| `COUNT`, `LIMIT`    | Done            |                                                                                         |
| Composable plans    | Done            | Volcano-style nodes                                                                     |
| Python query API    | **Partial**     | `Dataset` over the plan nodes; DataFrame input only; benchmarks do not use it yet       |
| Cost/quality policy | **Not started** | One model (`gpt-6-luna`) for everything                                                 |

## 3. The 9 handout queries (`docs/SemBench Queries.pdf`)

Means of 3 runs with an empty cache; every run is in
[results.md](../examples/bench/results.md) [run].

| Query       | Plan                                                 | Data                  | Quality                          | Calls | Cost (USD) | Time (s) |
| ----------- | ---------------------------------------------------- | --------------------- | -------------------------------- | ----: | ---------: | -------: |
| Movie Q1    | TableScan → SemFilter → Project → Limit(5)           | **first 20 reviews**  | P 1.00, R 1.00                   |    20 |    0.00058 |      8.3 |
| Movie Q3    | TableScan(where) → SemFilter → Count                 | 120 `taken_3` reviews | 7 of 14, relative error 0.50     |   120 |    0.00303 |     65.2 |
| E-comm q1   | TableScan → SemFilter → Project                      | **20-row sample**     | F1 1.00                          |    20 |    0.00068 |     15.3 |
| E-comm q3   | TableScan → SemMap → Project                         | **20-row sample**     | ARI 1.00                         |    20 |    0.00094 |      8.3 |
| MMQA q1     | DuckDB view (join + filter) → SemMap → Project       | full                  | P 1.00, R 1.00                   |     1 |    0.00002 |      7.2 |
| MMQA q2a    | SemJoin(images, `ap_warrior`), AUTO → classify       | 100 images            | P 0.50, R 1.00                   |   100 |    0.00945 |     59.7 |
| MMQA q7     | SemFilter(Europe) → SemJoin(airlines, images)        | 100 rows, 100 images  | P 0.94, R 1.00                   |   200 |    0.02035 |    131.5 |
| Animals Q1  | TableScan → SemFilter(image)                         | 200 images            | P 0.79, R 0.73, rel. error 0.21  |   200 |    0.01579 |    160.7 |
| Animals Q10 | TableScan → SemFilter → GroupBy → OrderBy → Limit(1) | 200 images            | **wrong station** in 3 of 3 runs |   200 |    0.01576 |    161.2 |

## 4. Join optimization, before and after

| Query | Plan                                        | Precision | Recall | Calls | Cost (USD) |
| ----- | ------------------------------------------- | --------: | -----: | ----: | ---------: |
| q2a   | `SemFilter` over the cross product          |      0.23 |   1.00 |   600 |     0.0321 |
| q2a   | single-label `Join` (rejected: lost recall) |      0.33 |   0.40 |   100 |     0.0059 |
| q2a   | `SemJoin` classify, stricter condition      |      0.50 |   1.00 |   100 |     0.0095 |
| q7    | `SemFilter` over the cross product          |      0.50 |   1.00 |  2500 |     0.1299 |
| q7    | `SemJoin` classify                          |      0.94 |   1.00 |   200 |     0.0203 |

The "before" rows are single runs ([history.md](../examples/bench/history.md)). For q2a both the join
strategy and the wording changed, so the precision gain cannot be credited to one of them.

## 5. Done, in order

1. `LLMClient`, YAML config, logging, the course helper's cache.
2. `sem_filter`, `sem_map` with `{column}` instructions; only named columns reach the model.
3. Volcano nodes; relational predicate pushed down with `TableScan(where=...)`.
4. Retries for malformed answers (`MAX_RETRIES = 5`).
5. Image support: `{column:image}`, validation, downscaling to 960 px.
6. `QueryBenchmark` and 9 benchmark scripts with per-query metrics and latency.
7. `GroupBy`, `OrderBy`.
8. Parallel requests (20 at a time): `SemFilter`, `SemMap` (nodes), `sem_filter`, `sem_classify`,
   `sem_join`. About 8x to 10x faster where measured (p2; not a controlled comparison).
9. `sem_classify` and the single-label `Join` node.
10. `sem_join` / `SemJoin` with deduplication, strategy choice and multi-label classification.
11. A lock per request, so two threads never pay for the same request.
12. Operator modules renamed to `filter.py`, `map.py`, `join.py`, `classify.py`, `score.py`.
13. Chainable `Dataset` API (`data/dataset.py`), checking column names before any request.

## 6. Open issues, by priority

### Correctness and results

1. **MMQA q2a precision is 0.50**: half of the returned pairs are wrong (stable over 3 runs).
2. **Animals Q1/Q10**: the same three `IMPALA, ZEBRA` images are missed in every run and there are 0 to 6
   false positives, so Q10 picks the wrong station every time.
3. **Movie Q3** finds 7 of 14 positive reviews in every run. Reasoning effort is not the cause; the likely
   cause is the wording "clearly positive" against the gold label.
   An "overall verdict" wording reaches recall 0.71 but precision drops to 0.56 (F1 0.63 against 0.67),
   so the wording alone does not fix it. A `luna` to `terra` cascade reached F1 0.77 (3 runs) at half the
   cost of `terra` alone, but it used hand-written wordings. The generic version (lenient/strict stance) is
   no better than one `strict` call per row, so no cascade was implemented ([results.md](../examples/bench/results.md)).
4. **Sample-only queries**: Movie Q1, E-comm q1 and q3 do not run on the full tables. The E-comm q1
   sample keeps every gold row, so its precision is optimistic. The testat needs full runs.

### Engine

5. `Dataset` takes a DataFrame only (no data loader), and the benchmarks do not use it yet.
6. No relational filter or join node; `GroupBy` has no `SUM`/`AVG`; `sem_score` is an empty stub.
7. Text-to-text joins always use `nested`: cost grows with rows × rows.
8. `Join` (single-label) is no longer used by any benchmark and duplicates `SemJoin`.
9. `sem_map` called directly (not through `SemMap`) is still sequential.
10. No retry for HTTP errors or timeouts: one failed request aborts the query.
11. With `LABELS_PER_CALL = 100` and `max_tokens: 1024`, the answer for a long label list could be cut
    off, which counts as "no match" after the retries [estimate].

### Cleanup

12. `config.CACHE_DIR` does not point at the cache that is actually used (`utils/openai_cache/`).
13. `scripts/tune_labels_per_call.py` still has the old q2a wording, although it says it matches the benchmark.
14. `sanitize.sh` deletes the whole API cache without asking.
15. Empty placeholders: `plan/executer.py`, `plan/optimizer.py`, `sql/`, `data/loader.py`, `functions/`.
16. `main()` only prints a greeting; `python -m aidm_semantic_query` has no `__main__.py`.

## 7. Suggested next steps

1. Rewrite Movie Q3 and MMQA q7 with `Dataset` (call counts must stay 120 and 200), then build the data
   loader; this matters most for the held-out queries.
2. Run Movie Q1 and both E-comm queries on larger data, estimating cost first.
3. Improve one weak query with before/after numbers: a model cascade for Animals, or `sem_score` with a
   threshold for Movie Q3, tuned on other movies.
4. Separate the two q2a changes (wording, strategy) in an ablation.
5. Draw the cost-accuracy Pareto plots. Measure latency of all compared variants in the same session.
