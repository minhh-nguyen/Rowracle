# Project progress

Updated: 2026-12-30 (branch `join-optimizer`: join selector for text x image joins, on by default).
Compiled from the code, `git log`, `benchmark/csv/` and `examples/bench/`. Labels:

- **[code]** read in the code or covered by the offline tests.
- **[run]** measured in a real API run.
- **[estimate]** reasoned, not measured.

See also [features.md](features.md) and [edge-cases.md](edge-cases.md).

## 1. Health check (2026-12-30)

- `uv run python -m pytest`: **298 passed** with the `siglip` extra installed [code]. The flake8 rules that can
  fail CI were last run locally on 2026-12-29 (Python 3.12) and reported nothing. The project needs Python 3.12 or newer [code].
- All 9 handout benchmarks have run 3 or more times against the real API [run].
- CI installs no `siglip` extra, so it skips `test_siglip_prefilter.py`. Predicate pushdown is checked offline only.
- `benchmark/run_all.sh` runs every benchmark, 3 rounds by default.

## 2. Assignment requirements (`part-2-instructions.md`)

| Requirement         | State           | Notes                                                                               |
| ------------------- | --------------- | ----------------------------------------------------------------------------------- |
| Semantic filter     | Done            | `sem_filter` / `SemFilter`, text and image; `batch_size`                            |
| Semantic map        | Done            | `sem_map` / `SemMap`, text and image; `batch_size`                                  |
| Semantic join       | Done            | `nested`, `classify`, `image_caption`, `verify`, SigLIP prefilter; no `embedding`   |
| Projection          | Done            | `Project`                                                                           |
| Relational filter   | Done            | `Filter` / `Rowracle.where`, pushed below semantic operators by `plan/optimizer.py` |
| Relational join     | Done            | `Join` / `Rowracle.join`: inner hash join on one key                                |
| `GROUP BY`          | **Partial**     | `COUNT(*)` only                                                                     |
| `ORDER BY`          | Done            | One column; `None` values come last                                                 |
| `COUNT`, `LIMIT`    | Done            |                                                                                     |
| Composable plans    | Done            | Volcano-style nodes                                                                 |
| Python query API    | **Partial**     | `Rowracle`; DataFrame input only; 6 of the 9 benchmarks use it                      |
| Cost/quality policy | **Not started** | One model (`gpt-6-luna`) for everything                                             |

## 3. The 9 handout queries (`docs/SemBench Queries.pdf`)

Means of 6 runs per plan, two sessions on 2026-12-29 (about 09:55 and 10:15), empty cache [run]
([results.md](../examples/bench/results.md)).

| Query       | Plan                                                  | Data                  | Quality                          | Calls | Cost (USD) | Time (s) |
| ----------- | ----------------------------------------------------- | --------------------- | -------------------------------- | ----: | ---------: | -------: |
| Movie Q1    | `Rowracle`: sem_filter → project → limit(5)           | **first 20 reviews**  | P 1.00, R 1.00                   |    15 |    0.00043 |        9 |
| Movie Q3    | `Rowracle`: where → sem_filter (batch 10)             | 120 `taken_3` reviews | P 0.78, R 0.60, rel. error 0.24  |    12 |    0.00132 |        6 |
| E-comm q1   | TableScan → SemFilter → Project                       | **20-row sample**     | F1 1.00                          |    20 |    0.00069 |        5 |
| E-comm q3   | TableScan → SemMap → Project                          | **20-row sample**     | ARI 1.00                         |    20 |    0.00092 |        5 |
| MMQA q1     | DuckDB view → SemMap (or `Rowracle.join`, same calls) | full                  | P 1.00, R 1.00                   |     1 |    0.00002 |        3 |
| MMQA q2a    | `Rowracle`: sem_join(images) → project                | 100 images            | P 1.00, R 0.90                   |    95 |    0.00626 |       44 |
| MMQA q7     | `Rowracle`: sem_join(images) → project                | 100 rows, 100 images  | P 0.97, R 1.00                   |   118 |    0.01478 |       55 |
| Animals Q1  | `Rowracle`: sem_filter(image) → project               | 200 images            | P 0.73, R 0.73, rel. error 0.06  |   200 |    0.01578 |       79 |
| Animals Q10 | TableScan → SemFilter → GroupBy → OrderBy → Limit(1)  | 200 images            | **right station** in 3 of 6 runs |   200 |    0.01575 |       84 |

The E-comm q1 sample holds all 7 gold rows plus 13 random others, so its F1 says little about the full table.
Animals Q10 was right in 4 of 15 runs when the 6 runs of 2026-12-28 and the 3 of 2026-12-30 are counted too
(on 2026-12-30 its script was moved to `Rowracle`, sending the same requests). The 2026-12-29 `mmqa_q2a` and
`mmqa_q7` rows predate the join selector; with it on by default, calls drop to 33 and 79 (section 4).

Movie Q3 numbers are for the `clearly_positive` wording at `BATCH_SIZE = 10` (3 runs); `overall_verdict` had
rel. error 0.07 in the same runs. Results by batch size (1, 5, 10) are in `examples/bench/results.md`.
Latency depends on the load of the proxy: compare seconds only inside one session.

## 3a. Three queries outside the handout (2026-12-30)

3 runs each, empty cache [run]. Published numbers, errors and limits are in
[results.md](../examples/bench/results.md#three-sembench-queries-outside-the-handout-2026-12-30).

| Query     | Type                  | Data              | Quality                           | Calls | Cost (USD) |
| --------- | --------------------- | ----------------- | --------------------------------- | ----: | ---------: |
| Movie Q9  | score 1 to 5          | full, 256 rows    | Spearman 0.77                     |   256 |     0.0130 |
| E-comm q6 | classify images       | **50-row sample** | ARI 0.78, accuracy 0.90           |    50 |     0.0055 |
| E-comm q7 | text x text self-join | **24-row sample** | F1 0.87 (0.77 without self pairs) |   576 |     0.0313 |

The engine handles unknown queries at a quality close to the published systems, but none of the three uses the join
selector, SigLIP or batching. They say nothing about those optimizations. The largest gap is the text x text join.

## Cost-quality Pareto sweep (2026-12-29)

`benchmark/plot/pareto_sweep.py`, 3 runs per setup, plots in `benchmark/plot/pareto_<query>.png` [run].
Cost is at uncached list price; numbers and limits are in
[results.md](../examples/bench/results.md#cost-quality-pareto-sweep-2026-12-29).

| Query     | Metric | Pareto front                         | Main point                                      |
| --------- | ------ | ------------------------------------ | ----------------------------------------------- |
| Movie Q3  | F1     | luna b20, luna b5, terra b10, sol b1 | F1 0.70 to 0.76 costs about 24 times more       |
| E-comm q3 | ARI    | luna b10, terra b10                  | 0.995 to 1.000 costs about 10 times more        |
| MMQA q2a  | F1     | SigLIP top_k 5                       | nested join: F1 0.29 at 15 times the cost       |
| MMQA q7   | F1     | SigLIP top_k 5                       | terra: same F1, 5 times the cost of the default |

## 4. Join optimizations

The whole story, with the measurements, prior work and limits, is in [join-optimization.md](join-optimization.md). In short:

- `AUTO` takes `image_caption` for one text column x one image column. It is good on the logo joins (q2a, q7) and poor on
  joins about attributes such as color.
- The selector, on by default in `execute()`, picks strategy and `top_k` per join: mean F1 0.910 against 0.606
  for `AUTO` on nine joins, and 58% (q2a) and 34% (q7) lower cost at about the same F1.
- On by default since 2026-12-30. Known limits: a hand-written rule is as good and cheaper, and no join is unseen for
  the current prompt.

## 4a. Batched prompts (2026-12-29)

`gpt-6-luna`, 3 runs per size, empty cache, size 10 against size 1 [run] ([results.md](../examples/bench/results.md)).

| Operator            | Query                       | Quality, 1 → 10        | Calls, 1 → 10 | Cost of size 10 | Time (s), 1 → 10 |
| ------------------- | --------------------------- | ---------------------- | ------------: | --------------: | ---------------: |
| `sem_filter`, text  | Movie Q3 `clearly_positive` | F1 0.68 → 0.68         |      120 → 12 |             45% |       25.2 → 5.7 |
| `sem_filter`, text  | Movie Q3 `overall_verdict`  | F1 0.68 → 0.67         |      120 → 12 |             48% |       25.7 → 8.9 |
| `sem_map`, text     | E-comm q3, 200 products     | ARI 0.993 → 0.989      |      200 → 20 |             75% |       31.5 → 5.5 |
| `sem_filter`, image | Animals Q1                  | F1 0.73 → 0.80 (noisy) |      200 → 20 |            107% |     not reported |

A batch only saves the repeated instruction, so long rows and images gain little. Batch prompting is prior work
(Cheng et al., EMNLP 2023). Batches use effort `low`, while single rows choose it by prompt length, so the
`sem_map` numbers mix both effects.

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
10. Chainable `Rowracle` API (`api/rowracle.py`), checking column names before any request.
11. `verify` for the join (now on by default).
12. SigLIP image prefilter for joins, automatic, as an optional dependency.
13. Relational hash join: `Join` / `Rowracle.join`.
14. `image_caption` join strategy; `sem_map` sends its requests in parallel.
15. `Filter` node and rule-based predicate pushdown (`plan/optimizer.py`), checked offline only.
16. Batched prompts: `batch_size` in `sem_filter`, `sem_map` and `sem_classify`, with one shared runner, retry loop
    and sliding window. Movie Q3 uses size 10; the default is 1.
17. Tried and removed: a SigLIP pair prefilter for image x image joins (`keep_pairs`, in commits `2156649` and
    `3c5fad7`). It saved requests but lost too many true pairs, so these joins run `nested` on every pair again
    ([join-optimization.md](join-optimization.md), [results.md](../examples/bench/results.md#image-x-image-join-siglip-top-20-then-nested-2026-12-29)).
18. Join selector (`plan/join_selector.py`, on by default): one request per text x image join
    chooses strategy and `top_k`; verify follows a fixed rule.
19. `benchmark/animals_q10.py` rewritten with `Rowracle` (6 of the 9 benchmarks now use it).

## 6. Open issues, by priority

### Correctness and results

1. **`AUTO` is wrong for image joins on attributes**: `image_caption` has F1 0.02 to 0.47 on the three joins it was not
   tuned on (color, product type, "not color"), where `classify` reaches 0.85 to 0.99. On q2a, recall also fell to
   0.40 in one of 6 runs.
2. **MMQA q7 gold and SQL disagree**: `q7.json` asks for European airlines, `q7.sql` and the handout do
   not. Recall was 0.80 in one of 6 runs. Ask the course staff which one counts.
3. **Animals Q1/Q10**: the same three `IMPALA, ZEBRA` images are missed in every run, and false positives
   make Q10 pick the wrong station.
4. **Movie Q3** finds about half of the positive reviews. The likely cause is the wording "clearly
   positive" against the gold label. Experiments (cascade, rubric, rating) are in `results.md`; none is in
   the engine.
5. **Sample-only queries**: Movie Q1, E-comm q1 and q3 do not run on the full tables. The testat needs full
   runs.

### Engine

6. The image prefilter assumes the condition means "the image shows the label": negations and unrelated
   properties can silently lose matches. A label with more matching images than `top_k` (10) can lose
   some. Both happen in the grid: with `classify`, `top_k` 10 limits recall to 0.54 on color and 0.30 on "not color",
   against 0.93 and 0.99 without SigLIP. Runs marked `top_k` 5 predate this default.
   - It keeps images, not (label, image) pairs, so `nested` with many labels saves little.
   - Image × image joins have no prefilter, so their cost grows with rows × rows.
7. The prefilter does not reuse image vectors between joins [code].
8. `Rowracle` takes a DataFrame only (no data loader); ecomm q1, q3 and mmqa q1 do not use it.
9. The optimizer pushes filters down, sets the `LIMIT` row goal and hooks the text x image join selector (no reordering, no selectivity estimates); `GroupBy` has no `SUM`/`AVG`; `sem_score` is an empty stub.
10. Text-to-text joins always use `nested`: cost grows with rows × rows. E-comm q7 needs 576 requests for 24 products and
    has the lowest quality of the three extra queries (section 3a). Track A of [plan.md](plan.md) addresses this.
11. All answers of a batch share one output limit (4096 tokens). A batch that hits it falls back to single rows,
    which costs more than no batching; not yet seen in a real run [code].
12. The limit of 20 requests is per process: two benchmarks at the same time can exceed the proxy limit. It has no test in
    `tests/`, only offline probes.
13. An unmarked column that points to a missing image is sent as text, without an error.
14. The provider caches prompts, so a repeated run is billed less even with an empty local cache. Compare cost by tokens at
    list price, as the Pareto plots do.

15. `sem_map` asks about identical rows again: Movie Q9 sends 256 requests for 128 distinct reviews. Only the API cache hides it.
16. `Rowracle` has no method for `sem_classify`, and a self-join needs renamed columns.

### Cleanup

17. `config.CACHE_DIR` does not point at the cache that is actually used (`utils/openai_cache/`).
18. `scripts/tune_labels_per_call.py` still uses the old join conditions.
19. `sanitize.sh` deletes the whole API cache without asking.
20. Empty placeholders: `api/loader.py`, `utils/text.py`.
21. `main()` only prints a greeting; `python -m rowracle` has no `__main__.py`.
22. The scripts that drew the SigLIP charts and ran the on/off comparisons are not in the repository.

## 7. Next steps

The dated plan is [plan.md](plan.md). Ideas that are not in it:

- Prefilter by (label, image) pair instead of by image, and measure recall and calls.
- Choose `batch_size` from the length of the instruction and of the rows instead of a fixed number.
- Draw Movie Q3 by relative error in the Pareto plots, and add latency.
