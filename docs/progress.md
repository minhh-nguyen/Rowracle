# Project progress

Updated: 2026-12-30 (branch `join-optimizer`: opt-in join selector for text x image joins).
Compiled from the code, `git log`, `benchmark/csv/` and `examples/bench/`. Labels:

- **[code]** read in the code or covered by the offline tests.
- **[run]** measured in a real API run.
- **[estimate]** reasoned, not measured.

See also [features.md](features.md) and [edge-cases.md](edge-cases.md).

## 1. Health check (2026-12-30)

- `uv run python -m pytest`: **294 passed** with the `siglip` extra installed [code]. The flake8 rules that can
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
| Python query API    | **Partial**     | `Rowracle`; DataFrame input only; 5 of the 9 benchmarks use it                      |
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
Animals Q10 was right in 4 of 15 runs when the 6 runs of 2026-12-28 and the 3 of 2026-12-30 are counted too.

Movie Q3 numbers are for the `clearly_positive` wording at `BATCH_SIZE = 10` (3 runs); `overall_verdict` had
rel. error 0.07 in the same runs. Results by batch size (1, 5, 10) are in `examples/bench/results.md`.
Latency depends on the load of the proxy: compare seconds only inside one session.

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

`image_caption` is what `AUTO` picks now for one text column against one image column (means of 6 runs,
2026-12-28) [run]:

| Query | Plan            | Precision | Recall | Calls | Cost (USD) |
| ----- | --------------- | --------: | -----: | ----: | ---------: |
| q2a   | `classify`      |      1.00 |   0.40 |    14 |     0.0012 |
| q2a   | `image_caption` |      1.00 |   0.90 |   104 |     0.0067 |
| q7    | `classify`      |      0.65 |   1.00 |   104 |     0.0230 |
| q7    | `image_caption` |      1.00 |   0.97 |   111 |     0.0131 |

The caption prompt, `top_k = 10` and the limit of 500 pairs were chosen after seeing these two queries,
so this is not evidence of generalisation.

### Join settings grid (2026-12-29): `AUTO` does not generalise

Five text x image joins, 1 run per setting [run]
([results.md](../examples/bench/results.md#join-settings-grid-no-single-setting-fits-every-join-2026-12-29)):

| Settings                                           | Mean F1 | F1 on the 3 new joins | F1 on q2a, q7 | Cost (USD) |
| -------------------------------------------------- | ------: | --------------------- | ------------- | ---------: |
| `AUTO` (`image_caption`, `top_k` 10, verify)       |    0.57 | 0.36, 0.47, 0.02      | 1.00, 1.00    |      0.091 |
| Best fixed setting (`classify`, no SigLIP, verify) |    0.72 | 0.92, 0.85, 0.99      | 0.18, 0.67    |      0.150 |
| LLM selector, prompt v1 (`gpt-6-luna`, 5 samples)  |    0.73 | 0.91, 0.83, 0.99      | 0.18, 0.73    |      0.118 |
| LLM selector, prompt v2, written after seeing v1   |    0.92 | 0.92, 0.80, 0.99      | 0.91, 1.00    |      0.063 |
| One-line rule, written after seeing the grid       |    0.95 | 0.92, 0.85, 0.99      | 1.00, 1.00    |      0.104 |
| Oracle (best setting per join)                     |    0.95 | 0.92, 0.85, 0.99      | 1.00, 1.00    |      0.064 |

The first LLM selector ([trial](../examples/bench/results.md#llm-selector-first-trial-2026-12-29)) loses to the one-line rule: it takes `classify` for the logos too.
[Prompt v2](../examples/bench/results.md#llm-selector-prompt-v2-2026-12-29) always picks the right
strategy and is 39% cheaper than the rule at 0.03 lower F1, but it was tuned on these joins. On four
[unseen joins](../examples/bench/results.md#unseen-joins-the-llm-selector-loses-to-a-fixed-setting-2026-12-29) it loses: mean F1 0.81 against 0.90 for a fixed `classify`
setting (SigLIP off, verify) at about the same cost, so it is not connected to `AUTO`. It is available as an opt-in,
`execute(optimize_joins=True)`, off by default. With the real API it cuts the cost of MMQA q2a by 62% and q7 by
35% at about the same F1; the other seven handout queries have no text x image join
([3 runs](../examples/bench/results.md#join-optimizer-on-the-nine-handout-queries-2026-12-30)). Branch `join-optimizer`
replaces the model's verify choice with a rule
([results](../examples/bench/results.md#verify-by-rule-instead-of-by-the-model-2026-12-30)). Plan and next
steps: [join-selector-plan.md](join-selector-plan.md).

### SigLIP and `verify` on the `classify` join (2026-12-27)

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

Both are on by default. The older step from a `SemFilter` over the cross product to the
`classify` join was 600 → 100 calls on q2a and 2500 → 200 on q7 (single runs, older conditions,
[history.md](../examples/bench/history.md)).

Limits of this evidence: two queries, 5 gold pairs each (all of q2a's on one image), K = 5 chosen after the
answers were known.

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
18. Opt-in join selector (`plan/join_selector.py`, `execute(optimize_joins=True)`): one request per text x image join
    chooses strategy and `top_k`; verify follows a fixed rule.
17. Tried and removed: a SigLIP pair prefilter for image × image joins (`keep_pairs`, in commits `2156649` and
    `3c5fad7`). It saved requests but lost too many true pairs, so these joins run `nested` on every pair again.
    Recall of the filter alone on E-commerce q9 samples (real SigLIP, no API calls, range over
    3 random samples). It is the upper bound for the whole join, because the LLM never sees a
    dropped pair:

    | Images | All pairs | Recall, `top_k=5` | Recall, `top_k=10` | Pairs asked, `top_k=10` | Recall, `top_k=20` |
    | -----: | --------: | ----------------: | -----------------: | ----------------------: | -----------------: |
    |     20 |       400 |         0.75–1.00 |          0.75–1.00 |                 260–290 |               1.00 |
    |    100 |    10,000 |         0.48–0.62 |          0.66–0.78 |             1,488–1,506 |          0.80–0.94 |
    |    300 |    90,000 |         0.26–0.27 |          0.38–0.44 |             4,748–4,870 |          0.53–0.60 |

    A score threshold instead of `top_k` kept about 2,600 pairs at 300 images with recall 0.25.
    The engine used 5 at first, then 20 for one test, then 10.

    End to end through `sem_join` with `top_k=20` (not the current 10), then `nested`, seed 0, `gpt-6-luna`, 1 run each, identical
    pairs not scored [run]:

    | Images | Precision | Recall |   F1 | Calls | Cost (USD) | Time (s) |
    | -----: | --------: | -----: | ---: | ----: | ---------: | -------: |
    |     20 |      0.80 |   1.00 | 0.89 |   400 |      0.024 |       81 |
    |    100 |      0.65 |   0.68 | 0.66 | 2,774 |      0.637 |      632 |

    Part of the 20-image answers came from the API cache, so its cost and time are not comparable.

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
8. `Rowracle` takes a DataFrame only (no data loader); ecomm q1, q3 and animals q10 do not use it.
9. The optimizer only pushes filters down (no reordering, no estimates); `GroupBy` has no `SUM`/`AVG`; `sem_score` is an empty stub.
10. Text-to-text joins always use `nested`: cost grows with rows × rows.
11. All answers of a batch share one output limit (4096 tokens). A batch that hits it falls back to single rows,
    which costs more than no batching; not yet seen in a real run [code].
12. The shared limit of 20 requests has no test in `tests/`, only offline probes.

### Cleanup

13. `config.CACHE_DIR` does not point at the cache that is actually used (`utils/openai_cache/`).
14. `scripts/tune_labels_per_call.py` still uses the old join conditions.
15. `sanitize.sh` deletes the whole API cache without asking.
16. Empty placeholders: `sql/`, `api/loader.py`.
17. `main()` only prints a greeting; `python -m rowracle` has no `__main__.py`.
18. The scripts that drew the SigLIP charts and ran the on/off comparisons are not in the repository.

## 7. Suggested next steps

1. Follow [plan.md](plan.md): stop tuning the join selector; pilot the extract-then-hash-join idea
   ([extract-join-plan.md](extract-join-plan.md)) and prepare the held-out queries. Ask about the Europe condition of q7.
2. Data loader for `Rowracle`; this matters most for the held-out queries.
3. Run Movie Q1 and both E-comm queries on larger data, estimating cost first.
4. Order several semantic filters by sampled selectivity, then `SUM`/`AVG`.
5. Prefilter by (label, image) pair instead of by image, and measure recall and calls.
6. Choose `batch_size` from the length of the instruction and of the rows instead of a fixed number; measure
   `sem_classify` in batches, and `sem_map` with long outputs.
7. Measure predicate pushdown on a query with a filter after a join.
8. Pareto plots: draw Movie Q3 by relative error too (its SemBench metric), add latency, and try a
   luna-to-sol cascade between the cheap and the expensive end.
