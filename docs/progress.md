# Project progress

Updated: 2026-12-27 (commit `59df6f8`). Compiled from the code, `git log`, `examples/` and an offline
check. Labels:

- **[code]** read in the code or covered by the offline tests.
- **[run]** measured in a real API run recorded under `examples/`.
- **[estimate]** reasoned, not measured.

See also [features.md](features.md) and [edge-cases.md](edge-cases.md).

## 1. Health check (2026-12-27)

- `uv run python -m pytest`: **144 passed** [code].
- All 9 plans in `benchmark/` run to the end with `FakeClient` (no API calls). This shows the plans are
  wired correctly; it says nothing about quality.
- CI on GitHub passes for `59df6f8` [run].
- No real API calls were made for this update.

## 2. Assignment requirements (`part-2-instructions.md`)

| Requirement          | State           | Notes                                                                                        |
| -------------------- | --------------- | -------------------------------------------------------------------------------------------- |
| Semantic filter      | Done            | `sem_filter` / `SemFilter`, text and image                                                   |
| Semantic map         | Done            | `sem_map` / `SemMap`, text and image                                                         |
| Semantic join        | Done            | `sem_join` / `SemJoin`: `nested` and `classify` strategies; `embedding` not implemented      |
| Projection           | Done            | `Project`                                                                                    |
| Relational filter    | **Partial**     | Only `TableScan(where=...)`; no filter node for intermediate rows                            |
| Relational join      | **Partial**     | No join node; benchmarks join in a DuckDB view before the scan                               |
| `GROUP BY`           | **Partial**     | `COUNT(*)` only                                                                              |
| `ORDER BY`           | Done            | One column; fails on `None` values                                                           |
| `COUNT`, `LIMIT`     | Done            |                                                                                              |
| Composable plans     | Done            | Volcano-style nodes                                                                          |
| Python query API     | **Not started** | No chainable dataset API; each query is a hand-written script                                |
| Cost/quality policy  | **Not started** | One model (`gpt-6-luna`) for everything                                                      |

## 3. The 9 handout queries (`docs/SemBench Queries.pdf`)

"p2" is `examples/bench/p2.md`; "baseline" is `examples/RESPONSE.md` (2026-12-21/22). At temperature 1
single runs vary, and most rows are **one run**.

| Query        | Plan                                                                  | Data used                    | Last recorded result [run]                                                                 |
| ------------ | --------------------------------------------------------------------- | ---------------------------- | ------------------------------------------------------------------------------------------ |
| Movie Q1     | TableScan → SemFilter → Project → Limit(5)                            | **first 20 reviews**         | P 1.00, R 1.00; 20 calls, 1.8s, $0.0006 (p2)                                               |
| Movie Q3     | TableScan(where) → SemFilter → Count                                  | all 120 `taken_3` reviews    | 7 of 14, relative error 0.50; 120 calls, 7.5s, $0.0031 (p2)                                |
| E-comm q1    | TableScan → SemFilter → Project                                       | **20-row sample**            | F1 1.00; 20 calls, 1.1s, $0.0007 (p2)                                                      |
| E-comm q3    | TableScan → SemMap → Project                                          | **20-row sample**            | ARI 1.00 (baseline); 20 calls, 1.2s, $0.0010 (p2, ARI not captured)                        |
| MMQA q1      | DuckDB view (join + filter) → SemMap → Project                        | full                         | P 1.00, R 1.00; 1 call, 0.9s (p2)                                                          |
| MMQA q2a     | SemJoin(images, `ap_warrior`), strategy AUTO → classify               | full (100 images)            | **No recorded run of the current plan** (see section 4)                                    |
| MMQA q7      | SemFilter(Europe) → SemJoin(airlines, images), AUTO → classify        | full (100 rows × 100 images) | P 1.00 in 3 of 4 runs (0.71 once), R 1.00; 200 calls, 26-48s, about $0.02 (p2)             |
| Animals Q1   | TableScan → SemFilter(image)                                          | full (200 images)            | count 11 of 11, but P 0.73, R 0.73; 200 calls, 148.6s sequential, $0.0163 (baseline)       |
| Animals Q10  | TableScan → SemFilter → GroupBy → OrderBy → Limit(1)                  | full (200 images)            | **wrong** (`Mombasa/Station_B`); 200 calls, $0.0163 (baseline)                             |

## 4. Join history (the main optimization so far)

| Plan                                                    | Query | Precision    | Recall | Calls | Cost    |
| ------------------------------------------------------- | ----- | ------------ | ------ | ----- | ------- |
| `SemFilter` over the cross product (baseline)           | q2a   | 0.23         | 1.00   | 600   | $0.0321 |
| Single-label `Join` node                                | q2a   | 0.04 to 0.33 | 0.40   | 100   | $0.0059 |
| `SemJoin` nested with deduplication                     | q2a   | 0.22         | 1.00   | 600   | $0.0315 |
| `SemJoin` classify (multi-label), stricter condition    | q2a   | not recorded | -      | -     | -       |
| `SemFilter` over the cross product (baseline)           | q7    | 0.50         | 1.00   | 2500  | $0.1299 |
| `SemJoin` classify, `LABELS_PER_CALL` 50 or 100         | q7    | 0.71 to 1.00 | 1.00   | 200   | ~$0.02  |

Single-label classification lost recall on q2a because one logo can match several track names. The
current `classify` strategy judges every candidate label separately, so an image can match several.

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

## 6. Open issues, by priority

### Correctness and results

1. **MMQA q2a is unmeasured** with the current plan.
2. **Animals Q1/Q10**: the image filter misses 3 images and adds 3, which makes Q10 pick the wrong station.
3. **Movie Q3** finds only half of the positive reviews. The recorded experiment says reasoning effort is
   not the cause; the likely cause is the wording "clearly positive" against the gold label.
4. **Sample-only queries**: Movie Q1, E-comm q1 and q3 do not run on the full tables. The E-comm q1
   sample keeps every gold row, so its precision is optimistic. The testat needs full runs.

### Engine

5. No chainable Python API, so a held-out query needs a new script with manual data loading.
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

1. Run q2a with the current plan at least 3 times and record it (costs budget, needs the VPN).
2. Build the data loader and the chainable Python API; this matters most for the held-out queries.
3. Run Movie Q1 and both E-comm queries on larger data, estimating cost first.
4. Add one quality optimization with before/after numbers: a model cascade for Animals, or
   `sem_score` with a threshold for Movie Q3, tuned on other movies.
5. Draw the cost-accuracy Pareto plots from repeated runs.
