# Project progress

Updated: 2026-12-27 (branch `feature/relation-join`: `verify=True` as the join default, a relational
join benchmark, docs and run records). Compiled from the code, `git log`,
`benchmark/csv/` and `examples/bench/`. Labels:

- **[code]** read in the code or covered by the offline tests.
- **[run]** measured in a real API run.
- **[estimate]** reasoned, not measured.

See also [features.md](features.md) and [edge-cases.md](edge-cases.md).

## 1. Health check (2026-12-27)

- `uv run python -m pytest`: **222 passed** with the `siglip` extra installed [code].
- All 9 handout benchmarks have run 3 or more times against the real API [run].
- CI on GitHub passed for the last merge into `main` (SigLIP prefilter). The relational join and the new
  `verify` default have not run in CI. CI installs no `siglip` extra, so it skips `test_prefilter.py`.
- `benchmark/run_all.sh` runs every benchmark, 3 rounds by default; checked with `DRY_RUN=1`
  only, not with real requests.

## 2. Assignment requirements (`part-2-instructions.md`)

| Requirement         | State           | Notes                                                                                  |
| ------------------- | --------------- | -------------------------------------------------------------------------------------- |
| Semantic filter     | Done            | `sem_filter` / `SemFilter`, text and image                                             |
| Semantic map        | Done            | `sem_map` / `SemMap`, text and image                                                   |
| Semantic join       | Done            | `sem_join` / `SemJoin`: `nested`, `classify`, `verify`, SigLIP prefilter; no `embedding` |
| Projection          | Done            | `Project`                                                                              |
| Relational filter   | **Partial**     | Only `TableScan(where=...)`; no filter node for intermediate rows                      |
| Relational join     | Done            | `Join` / `SemFrame.join`: inner hash join on one key                                    |
| `GROUP BY`          | **Partial**     | `COUNT(*)` only                                                                        |
| `ORDER BY`          | Done            | One column; fails on `None` values                                                     |
| `COUNT`, `LIMIT`    | Done            |                                                                                        |
| Composable plans    | Done            | Volcano-style nodes                                                                    |
| Python query API    | **Partial**     | `SemFrame`; DataFrame input only; 5 of the 9 benchmarks use it                          |
| Cost/quality policy | **Not started** | One model (`gpt-6-luna`) for everything                                                |

## 3. The 9 handout queries (`docs/SemBench Queries.pdf`)

Means of 3 runs with an empty cache [run]. q2a and q7 were measured later than the others, in the evening
with the current join ([results.md](../examples/bench/results.md)).

| Query       | Plan                                                 | Data                  | Quality                          | Calls | Cost (USD) | Time (s) |
| ----------- | ---------------------------------------------------- | --------------------- | -------------------------------- | ----: | ---------: | -------: |
| Movie Q1    | `SemFrame`: sem_filter → project → limit(5)           | **first 20 reviews**  | P 1.00, R 1.00                   |    20 |    0.00058 |       19 |
| Movie Q3    | `SemFrame`: where → sem_filter                        | 120 `taken_3` reviews | P 0.93, R 0.50, rel. error 0.45  |   120 |    0.00308 |       94 |
| E-comm q1   | TableScan → SemFilter → Project                      | **20-row sample**     | F1 1.00                          |    20 |    0.00068 |       12 |
| E-comm q3   | TableScan → SemMap → Project                         | **20-row sample**     | ARI 1.00                         |    20 |    0.00096 |       23 |
| MMQA q1     | DuckDB view → SemMap (or `SemFrame.join`, same calls) | full                  | P 1.00, R 1.00                   |     1 |    0.00002 |        6 |
| MMQA q2a    | `SemFrame`: sem_join(images) → project                | 100 images            | P 1.00, **R 0.40**               |    13 |    0.00107 |       35 |
| MMQA q7     | `SemFrame`: sem_join(images) → project                | 100 rows, 100 images  | **P 0.65**, R 1.00               |   104 |    0.02301 |       91 |
| Animals Q1  | `SemFrame`: sem_filter(image) → project               | 200 images            | P 0.80, R 0.73, rel. error 0.09  |   200 |    0.01568 |      185 |
| Animals Q10 | TableScan → SemFilter → GroupBy → OrderBy → Limit(1) | 200 images            | **wrong station** in 3 of 3 runs |   200 |    0.01560 |      183 |

Movie Q3 numbers are for the `clearly_positive` wording; the second wording is in `results.md`.

## 4. Join optimizations

Current join conditions, one evening, 3 runs each (label `ablation`) [run].

| Query | SigLIP prefilter | `verify` | Mean precision | Recall | Calls | Cost (USD) | Time (s) |
| ----- | ---------------- | -------- | -------------: | -----: | ----: | ---------: | -------: |
| q2a   | off              | off      |           0.08 |   0.40 |   100 |     0.0108 |       52 |
| q2a   | off              | on       |           0.22 |   0.40 |   108 |     0.0116 |       73 |
| q2a   | on               | off      |           0.56 |   0.40 |    12 |     0.0011 |       29 |
| q2a   | on               | on       |       **1.00** |   0.40 |    13 |     0.0011 |       35 |
| q7    | off              | off      |           0.36 |   1.00 |   200 |     0.0452 |      161 |
| q7    | off              | on       |           0.49 |   1.00 |   215 |     0.0466 |      125 |
| q7    | on               | off      |           0.56 |   1.00 |    96 |     0.0227 |       75 |
| q7    | on               | on       |       **0.65** |   1.00 |   104 |     0.0230 |       91 |

Both optimizations are on by default. The older step from a `SemFilter` over the cross product to the
`classify` join was 600 → 100 calls on q2a and 2500 → 200 on q7 (single runs, older conditions,
[history.md](../examples/bench/history.md)).

Limits of this evidence: two queries, 5 gold pairs each (all of q2a's on one image), K = 5 chosen after the
answers were known.

## 5. Done, in order

1. `LLMClient`, YAML config, logging, the course helper's cache.
2. `sem_filter`, `sem_map` with `{column}` instructions; only named columns reach the model.
3. Volcano nodes; relational predicate pushed down with `TableScan(where=...)`.
4. Retries for malformed answers (`MAX_RETRIES = 5`) and for dropped connections.
5. Image support: `{column:image}`, validation, downscaling to 960 px.
6. `QueryBenchmark`, 9 benchmark scripts, run records in `benchmark/csv/` and overview charts.
7. `GroupBy`, `OrderBy`.
8. Parallel requests (20 at a time) in filter, map, classify and join; a lock per request.
9. `sem_join` / `SemJoin` with deduplication, strategy choice and multi-label classification.
10. Chainable `SemFrame` API (`api/sem_frame.py`), checking column names before any request.
11. `verify` for the join (now on by default).
12. SigLIP image prefilter for joins, automatic, as an optional dependency.
13. Relational hash join: `Join` / `SemFrame.join`.

## 6. Open issues, by priority

### Correctness and results

1. **MMQA q2a recall is 0.40**: with the SQL's wording the model does not accept the Santa Anita Park logo
   for "Oak Tree at Santa Anita Park". A stricter wording gave 1.00. A fix must be generic, not a rewrite
   for this query.
2. **MMQA q7 precision is 0.65**: `q7.json` (gold) asks for European airlines, `q7.sql` and the handout do
   not. Ask the course staff which one counts.
3. **Animals Q1/Q10**: the same three `IMPALA, ZEBRA` images are missed in every run, and false positives
   make Q10 pick the wrong station.
4. **Movie Q3** finds about half of the positive reviews. The likely cause is the wording "clearly
   positive" against the gold label. Experiments (cascade, rubric, rating) are in `results.md`; none is in
   the engine.
5. **Sample-only queries**: Movie Q1, E-comm q1 and q3 do not run on the full tables. The testat needs full
   runs.

### Engine

6. The image prefilter assumes the condition means "the image shows the label": negations and unrelated
   properties can silently lose matches. A label with more than 5 matching images can lose some. Not tested.
7. The prefilter encodes the label texts again for every batch of 16 images, and image vectors are not
   reused between joins [code]. Encoding once should lower the ranking time (about 8 s on q7) [estimate].
8. `SemFrame` takes a DataFrame only (no data loader); ecomm q1, q3 and animals q10 do not use it.
9. No relational filter node, so `where()` cannot follow a join or a semantic operator; `GroupBy` has no
   `SUM`/`AVG`; `sem_score` is an empty stub.
10. Text-to-text joins always use `nested`: cost grows with rows × rows.
11. `sem_map` called directly (not through `SemMap`) is still sequential.

### Cleanup

12. `config.CACHE_DIR` does not point at the cache that is actually used (`utils/openai_cache/`).
13. `scripts/tune_labels_per_call.py` still uses the old join conditions.
14. `sanitize.sh` deletes the whole API cache without asking.
15. Empty placeholders: `plan/executer.py`, `plan/optimizer.py`, `sql/`, `api/loader.py`, `functions/`.
16. `main()` only prints a greeting; `python -m aidm_semantic_query` has no `__main__.py`.
17. The scripts that drew the SigLIP charts and ran the on/off comparisons are not in the repository.

## 7. Suggested next steps

1. Ask about the Europe condition of q7.
2. Data loader for `SemFrame`; this matters most for the held-out queries.
3. Run Movie Q1 and both E-comm queries on larger data, estimating cost first.
4. Relational filter node, then `SUM`/`AVG`.
5. Test the prefilter on a join where it could fail (a negation, many matches per label).
6. Draw the cost-accuracy Pareto plots from section 4 for the testat.
