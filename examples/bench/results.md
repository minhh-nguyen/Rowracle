# Benchmark results (current)

Real API runs with `gpt-6-luna` (temperature 1, `max_tokens` 4096, up to 20 concurrent requests). Each run
uses its own process and a new, empty API cache, so every request is sent. `time` covers `run_plan` only
(not data loading). Cost is computed from response `usage` unless a section states list-price tokens;
server-side prompt caching is not controlled. Older phases are in [history.md](history.md).

## Current results (2026-12-29, 6 runs per plan)

Two sessions of `bash benchmark/run_all.sh`, about 09:55 and 10:15, 3 rounds each, empty API cache per run,
`gpt-6-luna`, branch `optimize/batching`. Source: the unlabelled rows of `benchmark/csv/` from 2026-12-29 09:50
on. Since the previous results the engine stops early under `LIMIT` and caps concurrent requests at 20 for
the whole process. Movie Q3 judged 10 reviews per request in the first session and 5 in the second, so it has
3 runs per batch size.

![Precision, recall, F1, cost and time per query](../../benchmark/plot/overview.png)

| Query                                  | Quality                         | Calls | Cost (USD) | Time (s), mean [range] |
| -------------------------------------- | ------------------------------- | ----: | ---------: | ---------------------: |
| movie_q1                               | P 1.00, R 1.00                  |    15 |    0.00043 |            9 [5 to 17] |
| movie_q3 (batch 5)                     | P 0.90, R 0.62, rel. error 0.31 |    24 |    0.00163 |            8 [7 to 10] |
| movie_q3 (`overall_verdict`, batch 5)  | P 0.60, R 0.71, rel. error 0.19 |    24 |    0.00217 |           10 [8 to 11] |
| movie_q3 (batch 10)                    | P 0.78, R 0.60, rel. error 0.24 |    12 |    0.00132 |             6 [5 to 8] |
| movie_q3 (`overall_verdict`, batch 10) | P 0.67, R 0.71, rel. error 0.07 |    12 |    0.00176 |          14 [11 to 19] |
| ecomm_q1 (20-row sample)               | F1 1.00                         |    20 |    0.00069 |             5 [3 to 9] |
| ecomm_q3 (20-row sample)               | ARI 1.00                        |    20 |    0.00092 |            5 [3 to 10] |
| mmqa_q1                                | P 1.00, R 1.00                  |     1 |    0.00002 |            3 [1 to 10] |
| mmqa_q2a                               | P 1.00, R 0.90 (one run 0.40)   |    95 |    0.00626 |          44 [33 to 58] |
| mmqa_q7                                | P 0.97, R 1.00 (one run P 0.83) |   118 |    0.01478 |          55 [35 to 81] |
| animals_q1                             | P 0.73, R 0.73, rel. error 0.06 |   200 |    0.01578 |         79 [58 to 104] |
| animals_q10                            | right station in 3 of 6 runs    |   200 |    0.01575 |         84 [72 to 105] |

- **Animals Q10:** 4 of 12 together with the 6 runs of 2026-12-28 (same plan and model).
- **E-commerce Q1 sample:** all 7 gold rows plus 13 random others, so 35% of the rows match, against 7 of about
  44,500 in the full table. F1 1.00 here says little about the full query.
- **Quality:** no plan is clearly worse than before except Movie Q3 precision in the literal wording (batch
  size, see below). Image join recall and the Animals Q10 score move between sessions with the same code.
- **Cost:** lower for Movie Q1 (early stop) and Movie Q3 (batching); about the same elsewhere.
- **Time:** higher than on 2026-12-28 for many plans, also for `animals_q1`, whose calls and cost did not
  change. These runs cannot separate a slower proxy from the new concurrency cap.
- **Movie Q1:** `LIMIT 5` now sends 5 requests and then 10 more, so it saves 5 calls but waits for two rounds.
- **Animals Q1:** recall is 0.73 in all 6 runs. In the first run all three missed images were labelled
  `IMPALA, ZEBRA`; why is not known.
- **Movie Q3 `overall_verdict`:** a low rel. error comes partly from false positives cancelling misses.

### Movie Q3 by batch size

All runs from 2026-12-28 21:00 on. Batch 1 and 10 include 3 runs each that were interleaved in one session.
Batch 5 is 3 runs started in parallel (label `batch5_parallel`, 6 requests in flight per process) and the 3
runs of the second session. Time is left out because the parallel runs are not comparable.

| Wording            | Batch | Runs | Precision | Recall |   F1 | Kept (gold 14) | Cost (USD) |
| ------------------ | ----: | ---: | --------: | -----: | ---: | -------------: | ---------: |
| `clearly_positive` |     1 |    9 |      0.99 |   0.53 | 0.69 |            7.6 |    0.00313 |
| `clearly_positive` |     5 |    6 |      0.90 |   0.61 | 0.72 |            9.5 |    0.00162 |
| `clearly_positive` |    10 |    7 |      0.80 |   0.60 | 0.69 |           10.6 |    0.00136 |
| `overall_verdict`  |     1 |    9 |      0.62 |   0.71 | 0.66 |           16.3 |    0.00352 |
| `overall_verdict`  |     5 |    6 |      0.61 |   0.71 | 0.66 |           16.5 |    0.00212 |
| `overall_verdict`  |    10 |    7 |      0.65 |   0.71 | 0.68 |           15.4 |    0.00168 |

With the literal wording a larger batch keeps more reviews: precision falls, recall rises and F1 stays about
the same. `overall_verdict` hardly moves. Both used `reasoning_effort = low`, so effort does not explain it.
The cause is not known. Limits: one movie, 14 positive reviews.

`benchmark/movie_q3.py` uses `BATCH_SIZE = 10`: it is the cheapest of the three and has the lowest count error
on the literal wording. Batch 5 is the choice when precision matters more (0.90 against 0.80).

### Against the published SemBench results

![Quality, cost and time against LOTUS, Palimpzest, ThalamusDB and BigQuery](../../benchmark/plot/prior_work.png)

Theirs: means of the published repeats with `gemini-2.5-flash` (`SemBench/files/<scenario>/metrics/`), at the
scale factor used here. Ours: the runs above (Movie Q3 at batch 10, 3 runs). Drawn by `python -m benchmark.plot.compare_prior`.

| Query (metric)          | This engine | LOTUS | Palimpzest | ThalamusDB | BigQuery |
| ----------------------- | ----------: | ----: | ---------: | ---------: | -------: |
| Movie Q3 (rel. error)   |        0.24 |  0.57 |       0.57 |       0.36 |     0.57 |
| MMQA Q1 (F1)            |        1.00 |  1.00 |       1.00 |          - |     1.00 |
| MMQA Q2a (F1)           |        0.93 |  0.91 |       0.91 |       0.57 |     0.00 |
| MMQA Q7 (F1)            |        0.98 |  0.83 |       0.50 |       0.67 |     0.00 |
| Animals Q1 (rel. error) |        0.06 |  0.27 |       0.27 |       0.27 |     0.27 |
| Animals Q10 (score)     |        0.50 |  1.00 |       0.00 |       0.00 |     0.17 |

- **Different models:** ours is `gpt-6-luna`, theirs `gemini-2.5-flash`. A gap can come from the model as well as
  from the engine, also in quality, so this table does not show that the engine is better.
- **Left out:** Movie Q1 (first 20 reviews), E-commerce Q1 (20 rows that include all 7 gold rows) and E-commerce
  Q3 (20-row sample, and another quality metric). They did not run on the data of the published runs.
- **MMQA Q2a and Q7** were used to tune the join, and each has 5 gold pairs. Our q7 has no Europe filter.
- **Animals Q1:** a low count error can hide errors that cancel out (P 0.73, R 0.73).

## Join optimizer on the nine handout queries (2026-12-30)

The LLM selector with the verify rule (`execute(optimize_joins=True)`, prompt v3), 6 rounds in two sessions of 3
(about 01:40 and 02:25), empty API cache per run, `gpt-6-luna`. The first session ran the code of commit `bf3b073`
plus the `OPTIMIZE_JOINS` switch; the second ran the working tree in which the optimizer is on by default. Total 0.295
USD. Source: the rows with label `join_optimizer` in `benchmark/csv/`. The default is the 6 runs of 2026-12-29 (Movie
Q3: 3 runs). The cost and calls include the selector request.

```bash
RUN_LABEL=join_optimizer bash benchmark/run_all.sh 3
uv run python -m benchmark.plot.compare_optimizer   # draws the chart, no API request
```

![The optimizer, the default and the published systems on nine queries](../../benchmark/plot/join_optimizer.png)

**The optimizer changes two of the nine queries**, the text x image joins. In the first session it chose
`image_caption`, `top_k` 5 in all 6 runs of these two queries (the rule then turns verify on); the choices of the second
session were not recorded. The default is `image_caption`, `top_k` 10, verify.

| Query    | Plan          | F1, mean [range]    | Calls | Cost (USD) | Time (s) |
| -------- | ------------- | ------------------- | ----: | ---------: | -------: |
| mmqa_q2a | LLM optimizer | 0.92 [0.75 to 1.00] |    33 |    0.00261 |       27 |
| mmqa_q2a | default       | 0.93 [0.57 to 1.00] |    95 |    0.00626 |       44 |
| mmqa_q7  | LLM optimizer | 1.00 [1.00 to 1.00] |    79 |    0.00968 |       37 |
| mmqa_q7  | default       | 0.98 [0.91 to 1.00] |   118 |    0.01478 |       55 |

All nine queries against the published systems (`gemini-2.5-flash`). Quality is F1, unless named:

| Query                   | LLM optimizer | Default | LOTUS | Palimpzest | ThalamusDB | BigQuery |
| ----------------------- | ------------: | ------: | ----: | ---------: | ---------: | -------: |
| Movie Q3 (rel. error)   |          0.24 |    0.24 |  0.57 |       0.57 |       0.36 |     0.57 |
| MMQA Q1                 |          1.00 |    1.00 |  1.00 |       1.00 |          - |     1.00 |
| MMQA Q2a                |          0.92 |    0.93 |  0.91 |       0.91 |       0.57 |     0.00 |
| MMQA Q7                 |          1.00 |    0.98 |  0.83 |       0.50 |       0.67 |     0.00 |
| Animals Q1 (rel. error) |          0.06 |    0.06 |  0.27 |       0.27 |       0.27 |     0.27 |
| Animals Q10 (score)     |          0.00 |    0.50 |  1.00 |       0.00 |       0.00 |     0.17 |
| Movie Q1 \*             |          1.00 |    1.00 |  1.00 |       1.00 |       0.95 |     1.00 |
| E-commerce Q1 \*        |          1.00 |    1.00 |  1.00 |       1.00 |       1.00 |     0.59 |
| E-commerce Q3 (ARI) \*  |          1.00 |    1.00 |  0.97 |       0.98 |          - |     0.97 |

\* Not comparable: ours ran on 20 rows, the published systems on the full SemBench sample.

- **Cost:** 58% lower on Q2a and 34% lower on Q7 than the default, at about the same F1. Over one round of all nine
  queries it is about 16% lower (0.048 against 0.057 USD), because seven plans do not change.
- **Time:** not evidence for the optimizer. Queries with an unchanged plan were also faster in these sessions
  (Animals Q1: 58 s against 79 s), and the second session was slower than the first (Q7: 45 s against 29 s).
- **Not shown to need an LLM:** the recorded choice was the same in all 6 runs, so a fixed `top_k` 5 would do the same here
  without the selector request. The case for the selector rests on joins that need `classify`
  ([verify by rule](#verify-by-rule-instead-of-by-the-model-2026-12-30)).
- **Animals Q10** was wrong in all 6 runs, while the default is right in 3 of 6. Its plan has no join, so the optimizer
  does not run on it; why the two differ has not been checked. Treat the query as unstable.
- **Limits:** 6 runs; Q2a and Q7 have 5 gold pairs each and were used to tune the join and the selector prompt. The
  selector always sees the same sample (seed 0). Q7 has no Europe filter. The models and prices differ from the
  published runs, so a gap can come from the model as well as from the engine.

## Three SemBench queries outside the handout (2026-12-30)

A check of how general the engine is: one run script, 3 rounds, empty API cache per run, `gpt-6-luna`, branch
`join-optimizer`. No prompt was tuned after seeing results. Source: the rows with label `other_queries` in
`benchmark/csv/movie_q9.csv`, `ecomm_q6.csv` and `ecomm_q7.csv`.

```bash
bash benchmark/other-queries/run_other.sh                      # real API requests
uv run python -m benchmark.other-queries.plot_quality_cost     # draws the chart, no API request
```

![Quality, cost and time of the three queries](../../benchmark/other-queries/quality-cost.png)

| Query     | Type                            | Data                         | Quality, mean [range]                  | Calls | Cost (USD) | Time (s) |
| --------- | ------------------------------- | ---------------------------- | -------------------------------------- | ----: | ---------: | -------: |
| Movie Q9  | score 1 to 5, as `sem_map`      | all 256 rows of the query    | Spearman 0.77 [0.76 to 0.79]           |   256 |     0.0130 |       57 |
| E-comm q6 | classify images, as `sem_map`   | 50 products, 10 per category | ARI 0.78 [0.77 to 0.78], accuracy 0.90 |    50 |     0.0055 |       16 |
| E-comm q7 | text x text self-join, `nested` | 24 products, 48 gold pairs   | P 0.79, R 0.98, F1 0.87 [0.85 to 0.89] |   576 |     0.0313 |       61 |

Means of the published repeats that succeeded (`gemini-2.5-flash`, `SemBench/files/<scenario>/metrics/`):

| Query (metric)                                      | This engine | LOTUS | Palimpzest | ThalamusDB | BigQuery | Same data? |
| --------------------------------------------------- | ----------: | ----: | ---------: | ---------: | -------: | ---------- |
| Movie Q9 (Spearman)                                 |        0.77 |  0.75 |       0.78 |          - |     0.78 | yes        |
| E-comm q6 (ARI), `sf250`                            |        0.78 |  0.82 |       0.82 |          - |     0.82 | no         |
| E-comm q6 (ARI), `across_system_2.5flash_1` to `_5` |        0.78 |  0.89 |       0.89 |          - |     0.88 | no         |
| E-comm q7 (F1), `sf250`                             |        0.87 |  0.60 |       0.88 |       0.77 |     0.97 | no         |
| E-comm q7 (F1), `across_system_2.5flash_1` to `_5`  |        0.87 |  0.75 |       0.92 |       0.51 |     0.83 | no         |

- **What it shows:** three unknown queries ran without a change to the engine. On Movie Q9, the only fair comparison, the
  quality is at the level of the other systems and the cost is not clearly lower (LOTUS 0.018, BigQuery 0.011 USD). The
  models differ.
- **What it does not show:** the effect of our optimizations. The join selector and SigLIP only run on text x image
  joins, so neither ran here, and `batch_size` was left at 1.
- **E-comm q7 is the weakest.** The gold answer pairs every product with itself. Without these easy pairs F1 is 0.77 [0.74
  to 0.79]. It accepts too many pairs; which ones was not recorded. `nested` asks about every pair, so all 8,095
  products of the query would need about 65 million requests [estimate].
- **E-comm q6:** 5 of 50 images are wrong in every run: 2 `Innerwear` images answered as `Topwear`, 3 `Socks` as
  `Innerwear` or `Bottomwear`. All runs use the same 50 images, so the small range shows a stable model, not a precise
  estimate. The categories are balanced, unlike in the full table.
- **`sem_map` does not deduplicate.** The Movie Q9 rows are 128 distinct reviews, each twice. The engine makes 256 calls;
  the API cache answered half of them, but `calls` and the cost above count all 256. `sem_join` already deduplicates.
- **Missing in the engine:** `sem_score`, a `Rowracle` method for `sem_classify`, and a self-join without renaming the columns.

## Previous results (2026-12-28, 6 runs per plan)

Two sessions of `bash benchmark/run_all.sh`, at about 21:00 and 23:00, 3 rounds each, empty API cache per run,
`gpt-6-luna`. The second session ran after predicate pushdown was merged; call counts of these plans did not
change. Source: the unlabelled rows of `benchmark/csv/` from 2026-12-28 21:00 on.

| Query                        | Quality                         | Calls | Cost (USD) | Time (s) |
| ---------------------------- | ------------------------------- | ----: | ---------: | -------: |
| movie_q1                     | P 1.00, R 1.00                  |    20 |    0.00059 |        4 |
| movie_q3                     | P 1.00, R 0.54, rel. error 0.46 |   120 |    0.00316 |       21 |
| movie_q3 (`overall_verdict`) | P 0.60, R 0.71, rel. error 0.20 |   120 |    0.00353 |       23 |
| ecomm_q1 (20-row sample)     | F1 1.00                         |    20 |    0.00069 |        4 |
| ecomm_q3 (20-row sample)     | ARI 1.00                        |    20 |    0.00094 |        3 |
| mmqa_q1                      | P 1.00, R 1.00                  |     1 |    0.00002 |        1 |
| mmqa_q2a                     | P 1.00, R 0.90 (one run 0.40)   |   104 |    0.00666 |       38 |
| mmqa_q7                      | P 1.00, R 0.97 (one run 0.80)   |   111 |    0.01310 |       37 |
| animals_q1                   | P 0.75, R 0.73, rel. error 0.06 |   200 |    0.01563 |       64 |
| animals_q10                  | right station in 1 of 6 runs    |   200 |    0.01571 |       68 |

### Session against session

| Query                        | 21:00 quality | 23:00 quality | 21:00 time (s) | 23:00 time (s) |
| ---------------------------- | ------------- | ------------- | -------------: | -------------: |
| movie_q3 rel. error          | 0.45          | 0.48          |             17 |             26 |
| movie_q3 (`overall_verdict`) | 0.17          | 0.24          |             17 |             29 |
| mmqa_q2a recall              | 1.00          | 0.80          |             28 |             48 |
| mmqa_q7 recall               | 0.93          | 1.00          |             30 |             43 |
| animals_q1 rel. error        | 0.03          | 0.09          |             61 |             67 |
| animals_q10 correct runs     | 0 of 3        | 1 of 3        |             63 |             74 |

Movie Q1, E-commerce and MMQA Q1 scored 1.00 in both sessions. The quality differences are within the range of
single runs, so none is evidence of a change in the engine. Time is different: the second session was clearly
slower (q2a, q7, Movie Q3) with about the same calls, which points to the proxy.

### Evaluation

- **Stable:** Movie Q1, E-commerce Q1 and Q3, MMQA Q1 (1.00 in all 6 runs). Three of them use a small sample
  or one call, so they say little.
- **Image joins:** precision 1.00 in all 12 runs. Recall is not stable: one q2a run found 2 of 5 pairs and one
  q7 run 4 of 5. The run records keep only the scores, so the failing step (caption, match or verify) is not
  known. Both queries were also used to tune `image_caption`.
- **Movie Q3:** the literal wording returned no wrong review in these runs but misses about half. The second wording
  halves the count error and loses precision, so its better number is partly errors cancelling out.
- **Animals Q1:** rel. error 0.06 looks good, but F1 is 0.74: false positives replace the zebra images that
  are missed.
- **Animals Q10:** the weakest query. It is an arg-max over counts, so a few false positives change the answer.

## Summary of 2026-12-27 (mean of 3 runs)

Measured 2026-12-27 on commit `427f77b` plus the rename of `check_image_columns` in `animals_q10.py`
(**3 runs per query**, `verify=True` in `mmqa_q2a` and `mmqa_q7`; the two join rows were re-measured later
that day with SigLIP, see [Semantic join](#semantic-join-siglip-prefilter-and-verify-2026-12-27)).

| Query                        | Data                          | Quality                                  | Calls | Cost (USD) | Time (s) | Previous (`e963191`)              |
| ---------------------------- | ----------------------------- | ---------------------------------------- | ----: | ---------: | -------: | --------------------------------- |
| movie_q1                     | first 20 reviews              | P 1.00, R 1.00                           |    20 |    0.00058 |     18.6 | P 1.00, R 1.00                    |
| movie_q3                     | 120 `taken_3` reviews         | P 0.93, R 0.50, F1 0.65, rel. error 0.45 |   120 |    0.00308 |     94.0 | 7 of 14                           |
| movie_q3 (`overall_verdict`) | 120 `taken_3` reviews         | P 0.68, R 0.76, F1 0.72, rel. error 0.12 |   120 |    0.00354 |    117.5 | -                                 |
| ecomm_q1                     | 20-row sample                 | F1 1.00                                  |    20 |    0.00068 |     12.4 | F1 1.00                           |
| ecomm_q3                     | 20-row sample                 | ARI 1.00                                 |    20 |    0.00096 |     22.9 | ARI 1.00                          |
| mmqa_q1                      | full (1 row after the filter) | P 1.00, R 1.00                           |     1 |    0.00002 |      6.0 | P 1.00, R 1.00                    |
| mmqa_q2a                     | 100 images, SigLIP + `verify` | P 1.00, R 0.40                           |    13 |    0.00107 |     35.5 | P 1.00, R 1.00 (stricter wording) |
| mmqa_q7                      | 100 × 100, SigLIP + `verify`  | P 0.65, R 1.00                           |   104 |    0.02301 |     90.7 | P 1.00, R 1.00 (Europe filter)    |
| animals_q1                   | 200 images                    | P 0.80, R 0.73, F1 0.76, rel. error 0.09 |   200 |    0.01568 |    185.1 | F1 0.75, rel. error 0.21          |
| animals_q10                  | 200 images                    | wrong station in 3 of 3                  |   200 |    0.01560 |    183.0 | wrong station                     |

One full pass over the 9 queries costs about **$0.061** (without the second Movie Q3 wording; the rows
come from two sessions).

## Every run

| Query                        | Run | Result                           | Time (s) | Calls | Prompt tok. | Completion tok. | Cost (USD) |
| ---------------------------- | --: | -------------------------------- | -------: | ----: | ----------: | --------------: | ---------: |
| movie_q1                     |   1 | P 1.00, R 1.00                   |     16.1 |    20 |       1,961 |             864 |   0.000628 |
| movie_q1                     |   2 | P 1.00, R 1.00                   |     15.3 |    20 |       1,961 |             712 |   0.000552 |
| movie_q1                     |   3 | P 1.00, R 1.00                   |     24.3 |    20 |       1,961 |             751 |   0.000572 |
| movie_q3                     |   1 | 7 of 14; P 1.00, R 0.50          |     97.1 |   120 |      11,119 |           3,984 |   0.003104 |
| movie_q3                     |   2 | 9 of 14; P 0.78, R 0.50          |    105.6 |   120 |      11,119 |           4,101 |   0.003162 |
| movie_q3                     |   3 | 7 of 14; P 1.00, R 0.50          |     79.3 |   120 |      11,119 |           3,736 |   0.002980 |
| movie_q3 (`overall_verdict`) |   1 | 15 of 14; P 0.67, R 0.71         |    111.0 |   120 |      12,199 |           4,705 |   0.003572 |
| movie_q3 (`overall_verdict`) |   2 | 16 of 14; P 0.69, R 0.79         |    136.6 |   120 |      12,199 |           4,766 |   0.003603 |
| movie_q3 (`overall_verdict`) |   3 | 16 of 14; P 0.69, R 0.79         |    104.9 |   120 |      12,199 |           4,478 |   0.003459 |
| ecomm_q1                     |   1 | F1 1.00                          |     17.0 |    20 |       5,624 |             242 |   0.000683 |
| ecomm_q1                     |   2 | F1 1.00                          |      2.8 |    20 |       5,624 |             227 |   0.000676 |
| ecomm_q1                     |   3 | F1 1.00                          |     17.4 |    20 |       5,624 |             251 |   0.000688 |
| ecomm_q3                     |   1 | ARI 1.00                         |     25.0 |    20 |       6,226 |             659 |   0.000952 |
| ecomm_q3                     |   2 | ARI 1.00                         |     27.2 |    20 |       6,226 |             661 |   0.000953 |
| ecomm_q3                     |   3 | ARI 1.00                         |     16.4 |    21 |       6,498 |             678 |   0.000989 |
| mmqa_q1                      |   1 | P 1.00, R 1.00                   |      1.3 |     1 |         154 |              10 |   0.000020 |
| mmqa_q1                      |   2 | P 1.00, R 1.00                   |      1.4 |     1 |         154 |              10 |   0.000020 |
| mmqa_q1                      |   3 | P 1.00, R 1.00                   |     15.2 |     1 |         154 |              10 |   0.000020 |
| animals_q1                   |   1 | count 10 of 11; 8 TP, 2 FP, 3 FN |    179.9 |   200 |     133,488 |           4,711 |   0.015704 |
| animals_q1                   |   2 | count 10 of 11; 8 TP, 2 FP, 3 FN |    202.8 |   200 |     133,488 |           4,772 |   0.015735 |
| animals_q1                   |   3 | count 10 of 11; 8 TP, 2 FP, 3 FN |    172.7 |   200 |     133,488 |           4,521 |   0.015609 |
| animals_q10                  |   1 | `Nairobi/Station_A`              |    196.2 |   200 |     133,488 |           4,105 |   0.015401 |
| animals_q10                  |   2 | `Nairobi/Station_A`              |    186.5 |   200 |     133,488 |           4,920 |   0.015809 |
| animals_q10                  |   3 | `Nairobi/Station_A`              |    166.3 |   200 |     133,488 |           4,502 |   0.015600 |

The runs of mmqa_q2a and mmqa_q7 are listed under [Semantic join](#semantic-join-siglip-prefilter-and-verify-2026-12-27);
their earlier rows are in [history.md](history.md).

The Animals Q10 gold answer is a tie: `Eldoret/Station_A` and `Kisumu/Station_A`.

## What the runs show

- **The two joins** are covered in their own section below.
- **Movie Q3:** `overall_verdict` had a higher F1 and a much better count than `clearly_positive` in this
  session. In earlier sessions its F1 was 0.63 to 0.67, so the gain varies from session to session.
- **Animals Q1 and Q10 are still the weak queries:** 3 zebra images are missed in every run (see
  [animals-misses.md](animals-misses.md)) and Q10 returns a wrong station.
- **Latency is noisy.** mmqa_q1, a single request, took 1.3 to 15.2 s. Compare times only between runs
  made at the same time.

## Semantic join: SigLIP prefilter and `verify` (2026-12-27)

The current `sem_join` with each of its two optimizations on and off: a local SigLIP model that keeps the
top 5 images per label before the LLM (prefilter), and asking every returned pair again (`verify`). Current
join conditions: q2a uses the wording of the SQL, q7 has no Europe filter (as in `q7.sql`). Model
`gpt-6-luna`, temperature 1, a new empty cache for every run, 3 runs per configuration, Apple M5. All 24
runs are from one evening (first the 12 without `verify`, then the 12 with it). `time` includes loading
SigLIP and ranking the images. Gold answers have 5 pairs per query. Rows in `benchmark/csv/` have the label
`ablation`; the wrappers that switched SigLIP and `verify` off are not in the repository.

| Query | SigLIP | `verify` | Precision (3 runs) | Mean P | Recall |   F1 | Calls | Cost (USD) | Time s (min-max) | Peak memory (GB) |
| ----- | ------ | -------- | ------------------ | -----: | -----: | ---: | ----: | ---------: | ---------------- | ---------------: |
| q2a   | off    | off      | 0.07, 0.10, 0.08   |   0.08 |   0.40 | 0.14 |   100 |     0.0108 | 52 (44-60)       |             0.23 |
| q2a   | off    | on       | 0.17, 0.29, 0.20   |   0.22 |   0.40 | 0.28 |   108 |     0.0116 | 73 (72-74)       |             0.23 |
| q2a   | on     | off      | 0.33, 1.00, 0.33   |   0.56 |   0.40 | 0.43 |    12 |     0.0011 | 29 (23-40)       |             1.45 |
| q2a   | on     | on       | 1.00, 1.00, 1.00   |   1.00 |   0.40 | 0.57 |    13 |     0.0011 | 35 (24-45)       |             1.45 |
| q7    | off    | off      | 0.36, 0.42, 0.31   |   0.36 |   1.00 | 0.53 |   200 |     0.0452 | 161 (128-202)    |             0.23 |
| q7    | off    | on       | 0.56, 0.50, 0.42   |   0.49 |   1.00 | 0.66 |   215 |     0.0466 | 125 (121-132)    |             0.23 |
| q7    | on     | off      | 0.56, 0.50, 0.62   |   0.56 |   1.00 | 0.72 |    96 |     0.0227 | 75 (69-78)       |             1.69 |
| q7    | on     | on       | 0.71, 0.62, 0.62   |   0.65 |   1.00 | 0.79 |   104 |     0.0230 | 91 (73-102)      |             1.69 |

- **SigLIP** cuts calls and cost by 8 to 10 times on q2a and by half on q7, and raises precision, with the
  same recall. Its price is local: about 1.2 to 1.5 GB more peak memory.
- **`verify`** raises precision in both queries, with and without SigLIP, and lost no gold pair in these
  runs. With SigLIP it costs on average 1 extra call on q2a and 8 on q7. The extra calls equal the number of matched pairs, so a join
  with many matches would pay much more.
- **Both together** are best on every quality number. On q2a `verify` also makes the result stable.
- **q2a recall is 0.40 in every configuration.** The condition from the SQL does not make the model accept
  the Santa Anita Park logo for "Oak Tree at Santa Anita Park" (3 of the 5 gold pairs). With the stricter
  wording used before, recall was 1.00 (table below).
- **q7 precision** is low mostly by construction: `q7.json` asks for airlines that fly to Europe, the SQL
  does not, so logos of other airlines count as false positives. The pairs were not checked one by one.
- **Time** differs between sessions for the same configuration (q7 with both: 63 s earlier, 91 s here).
  Compare times only inside one session, and do not read small differences as real.
- One q7 run without SigLIP and `verify` stopped on a read timeout of the proxy and was repeated.

### Every run

| Query    | SigLIP | `verify` | Run | Result         | Time (s) | Calls | Prompt tok. | Completion tok. | Cost (USD) |
| -------- | ------ | -------- | --: | -------------- | -------: | ----: | ----------: | --------------: | ---------: |
| mmqa_q2a | off    | off      |   1 | P 0.07, R 0.40 |     52.5 |   100 |      38,865 |          14,232 |   0.011002 |
| mmqa_q2a | off    | off      |   2 | P 0.10, R 0.40 |     43.6 |   100 |      38,865 |          14,657 |   0.011215 |
| mmqa_q2a | off    | off      |   3 | P 0.08, R 0.40 |     60.0 |   100 |      38,865 |          12,692 |   0.010232 |
| mmqa_q2a | off    | on       |   1 | P 0.17, R 0.40 |     72.9 |   109 |      40,562 |          14,294 |   0.011203 |
| mmqa_q2a | off    | on       |   2 | P 0.29, R 0.40 |     74.3 |   109 |      40,607 |          15,634 |   0.011878 |
| mmqa_q2a | off    | on       |   3 | P 0.20, R 0.40 |     71.5 |   107 |      40,345 |          15,612 |   0.011841 |
| mmqa_q2a | on     | off      |   1 | P 0.33, R 0.40 |     39.6 |    12 |       4,490 |           1,484 |   0.001191 |
| mmqa_q2a | on     | off      |   2 | P 1.00, R 0.40 |     23.5 |    12 |       4,490 |           1,345 |   0.001122 |
| mmqa_q2a | on     | off      |   3 | P 0.33, R 0.40 |     23.5 |    12 |       4,490 |           1,247 |   0.001072 |
| mmqa_q2a | on     | on       |   1 | P 1.00, R 0.40 |     23.9 |    13 |       4,598 |           1,252 |   0.001086 |
| mmqa_q2a | on     | on       |   2 | P 1.00, R 0.40 |     37.0 |    13 |       4,598 |           1,241 |   0.001080 |
| mmqa_q2a | on     | on       |   3 | P 1.00, R 0.40 |     45.4 |    13 |       4,598 |           1,155 |   0.001037 |
| mmqa_q7  | off    | off      |   1 | P 0.36, R 1.00 |    201.7 |   200 |     107,430 |          73,293 |   0.047658 |
| mmqa_q7  | off    | off      |   2 | P 0.42, R 1.00 |    152.9 |   200 |     107,430 |          67,873 |   0.043712 |
| mmqa_q7  | off    | off      |   3 | P 0.31, R 1.00 |    127.6 |   200 |     107,430 |          69,008 |   0.044279 |
| mmqa_q7  | off    | on       |   1 | P 0.56, R 1.00 |    131.9 |   212 |     110,474 |          73,372 |   0.046766 |
| mmqa_q7  | off    | on       |   2 | P 0.50, R 1.00 |    123.5 |   215 |     111,185 |          70,314 |   0.045308 |
| mmqa_q7  | off    | on       |   3 | P 0.42, R 1.00 |    121.1 |   217 |     111,442 |          75,325 |   0.047839 |
| mmqa_q7  | on     | off      |   1 | P 0.56, R 1.00 |     69.4 |    96 |      51,780 |          33,604 |   0.021789 |
| mmqa_q7  | on     | off      |   2 | P 0.50, R 1.00 |     77.0 |    96 |      51,780 |          37,628 |   0.023801 |
| mmqa_q7  | on     | off      |   3 | P 0.62, R 1.00 |     77.9 |    96 |      51,780 |          35,253 |   0.022614 |
| mmqa_q7  | on     | on       |   1 | P 0.71, R 1.00 |    102.2 |   103 |      53,526 |          35,350 |   0.022837 |
| mmqa_q7  | on     | on       |   2 | P 0.62, R 1.00 |     96.8 |   106 |      53,832 |          36,678 |   0.023531 |
| mmqa_q7  | on     | on       |   3 | P 0.62, R 1.00 |     73.0 |   104 |      53,672 |          34,947 |   0.022650 |

### Earlier sessions, same day

Both optimizations off against `verify` + SigLIP, current conditions (label `final_k5`, 3 runs each). It
repeats the result above:

| Query | SigLIP (`verify` on) | Precision | Recall | Calls | Cost (USD) | Time (s) |
| ----- | -------------------- | --------: | -----: | ----: | ---------: | -------: |
| q2a   | off                  |      0.28 |   0.40 |   108 |     0.0118 |       56 |
| q2a   | on                   |      1.00 |   0.40 |    14 |     0.0012 |       18 |
| q7    | off                  |      0.42 |   1.00 |   216 |     0.0466 |      111 |
| q7    | on                   |      0.65 |   1.00 |   104 |     0.0230 |       63 |

The previous conditions (stricter q2a wording, q7 with a `SemFilter` for European airlines), `verify` on,
label `prefilter-check`:

| Query | SigLIP | Precision | Recall | Calls | Cost (USD) | Time (s) |
| ----- | ------ | --------: | -----: | ----: | ---------: | -------: |
| q2a   | off    |      1.00 |   1.00 |   104 |     0.0095 |       51 |
| q2a   | on     |      1.00 |   1.00 |    14 |     0.0011 |       27 |
| q7    | off    |      0.94 |   1.00 |   206 |     0.0210 |      148 |
| q7    | on     |      1.00 |   0.93 |   127 |     0.0078 |      120 |

The q7 recall of 0.93 is one run with 0.80. SigLIP was not the cause: it ranks every gold logo first under
its own airline (next table).

### Choice of K, offline (no API request)

Which images does the top K keep? Ranking time is for all 100 images; the model loads in about 1.3 s.

| Query (labels) |   K | Images kept (of 100) | Gold pairs whose image is kept | Gold logo within the top K of its own label | Ranking (s) |
| -------------- | --: | -------------------: | ------------------------------ | ------------------------------------------- | ----------: |
| q2a (6)        |   1 |                    3 | 5/5                            | 3/5                                         |         4.9 |
| q2a (6)        |   3 |                    5 | 5/5                            | 5/5                                         |         3.4 |
| q2a (6)        |   5 |                   12 | 5/5                            | 5/5                                         |         3.7 |
| q2a (6)        |  10 |                   29 | 5/5                            | 5/5                                         |         3.5 |
| q7 (82)        |   1 |                   18 | 5/5                            | 5/5                                         |         7.9 |
| q7 (82)        |   3 |                   38 | 5/5                            | 5/5                                         |         8.1 |
| q7 (82)        |   5 |                   48 | 5/5                            | 5/5                                         |         8.1 |
| q7 (82)        |  10 |                   68 | 5/5                            | 5/5                                         |         8.0 |

- On these two queries a smaller K (3) would keep every gold image with fewer LLM calls. K = 5 was chosen
  after the answers were known, and it was **not** tuned on held-out data.
- **The evidence is narrow:** all 5 gold pairs of q2a are on **one** image, and q7 has 5 gold images. All
  are clean logos.
- One run of each query with K = 10 (label `final`) needed 34 calls (q2a) and 148 calls (q7).

### SigLIP on an image filter (Animals Q1): an experiment, not in the engine

The engine prefilters joins only. This run used a one-off script: SigLIP keeps the 20 images closest to
"zebra", and only they are asked. Gold count 11, 3 runs each, label `prefilter-check`.

| Plan           | Predicted  | Precision | Recall |   F1 | Rel. error | Calls | Cost (USD) | Time (s) |
| -------------- | ---------- | --------: | -----: | ---: | ---------: | ----: | ---------: | -------: |
| filter all 200 | 10, 10, 11 |      0.78 |   0.73 | 0.75 |       0.06 |   200 |     0.0158 |      205 |
| SigLIP top 20  | 9, 9, 9    |      0.89 |   0.73 | 0.80 |       0.18 |    20 |     0.0015 |       32 |

- 10 times cheaper and higher precision, but **worse on the metric SemBench uses for this query** (relative
  error of the count).
- A top-K cut does not suit a counting query: it needs an upper bound on the number of matches in advance.
  The 3 zebras it drops are the 3 the LLM misses as well.

## Image x image join: SigLIP top 20, then `nested` (2026-12-29)

This prefilter was removed afterwards: image × image joins run `nested` on every pair. Plain `nested` was not run
on these samples, except on 20 images, where the prefilter kept every pair.

SemBench E-commerce q9 (not one of the 9 handout queries): pairs of distinct products with the same category and
dominant color. Random samples of the q9 selection (1,551 images), condition "`{a:image}` and `{b:image}` depict
objects of the same category and the same dominant surface color". Gold pairs come from `articleType` and
`baseColour`. `gpt-6-luna`, 1 run each, pairs of an image with itself not scored.

| Images | Gold pairs | Precision | Recall |   F1 | Calls | Cost (USD) | Time (s) |
| -----: | ---------: | --------: | -----: | ---: | ----: | ---------: | -------: |
|     20 |         16 |      0.80 |   1.00 | 0.89 |   400 |      0.024 |       81 |
|    100 |        314 |      0.65 |   0.68 | 0.66 | 2,774 |      0.637 |      632 |

With 20 images the prefilter keeps every pair; part of those answers came from the API cache, so their cost and
time are not comparable.

Recall of the prefilter alone (real SigLIP, no API request, range over 3 random samples). The LLM never sees a
dropped pair, so this bounds the recall of the join:

| Images | Recall, top 5 | Recall, top 10 | Pairs asked, top 10 | Recall, top 20 |
| -----: | ------------: | -------------: | ------------------: | -------------: |
|     20 |     0.75-1.00 |      0.75-1.00 |             260-290 |           1.00 |
|    100 |     0.48-0.62 |      0.66-0.78 |         1,488-1,506 |      0.80-0.94 |
|    300 |     0.26-0.27 |      0.38-0.44 |         4,748-4,870 |      0.53-0.60 |

Limits: one query, one run per sample, `top_k` was 20 for the runs above. The scripts that made these numbers
are not in the repository, so no row for them is in `benchmark/csv/`.

## Relational join (MMQA q1)

The scripts `mmqa_q1_reljoin.py`, `join_grid.py`, `join_selector.py` and `join_unseen.py` named below were later
removed from `benchmark/`; they are in commit `bcf3cfe`.

`benchmark.mmqa_q1_reljoin` replaces the DuckDB view of q1 with `SemData.join`. It sends the same single
request.

| Plan                       | Runs | Precision | Recall | Calls | Cost (USD) | Time (s)        |
| -------------------------- | ---: | --------: | -----: | ----: | ---------: | --------------- |
| DuckDB view (`mmqa_q1`)    |    6 |      1.00 |   1.00 |     1 |    0.00002 | 1.3 to 19.4     |
| `Join` (`mmqa_q1_reljoin`) |    3 |      1.00 |   1.00 |     1 |    0.00002 | 12.9, 1.5, 14.1 |

The relational join changes neither quality nor cost here; it moves the join into the plan. Time is the wait
for one request.

## Movie Q3: two wordings (2026-12-27)

`benchmark.movie_q3` now runs both wordings of `INSTRUCTIONS`. One run each, empty cache, same session.

| Wording            | Predicted (gold 14) | Rel. error | Precision | Recall |   F1 | Calls | Cost (USD) | Time (s) |
| ------------------ | ------------------: | ---------: | --------: | -----: | ---: | ----: | ---------: | -------: |
| `clearly_positive` |                   7 |       0.50 |      1.00 |   0.50 | 0.67 |   120 |    0.00305 |     49.4 |
| `overall_verdict`  |                  18 |       0.29 |      0.56 |   0.71 | 0.63 |   120 |    0.00362 |     66.0 |

The new wording gives a better count but 8 false positives, and F1 is not better. On the two movies
used to choose it (94 reviews of `joker_2019` and `star_wars_the_rise_of_skywalker`, one run) it had
precision 1.00 and recall 0.91, against 1.00 and 0.68 for the old one. That gain did not carry over to
`taken_3`, where most reviews are negative.

## Movie Q3: models and a cascade (2026-12-27)

Means of 3 runs, every filter on an empty cache, same session. Gold count 14. Arbiter wording for the
cascade (`overall_verdict`) was fixed before the first cascade run.

| Plan                        | Predicted (3 runs) | Precision | Recall |               F1 | Rel. error | Cost (USD) | Time (s) |
| --------------------------- | ------------------ | --------: | -----: | ---------------: | ---------: | ---------: | -------: |
| `luna`, `clearly_positive`  | 7, 9, 10           |      0.86 |   0.52 | 0.65 (0.61-0.67) |       0.38 |     0.0031 |       57 |
| `luna`, `overall_verdict`   | 15, 16, 16         |      0.64 |   0.71 | 0.67 (0.67-0.69) |       0.12 |     0.0034 |       84 |
| `terra`, `clearly_positive` | 7, 6, 7            |      1.00 |   0.48 | 0.64 (0.60-0.67) |       0.52 |     0.0184 |       10 |
| `terra`, `overall_verdict`  | 10, 10, 13         |      0.86 |   0.67 | 0.75 (0.74-0.75) |       0.21 |     0.0209 |       10 |
| Cascade                     | 12, 13, 11         |      0.84 |   0.71 | 0.77 (0.74-0.80) |       0.14 |     0.0098 |      143 |

Cascade: `luna` runs both wordings; where they agree the answer is kept, and `terra` judges the rest
(8 to 11 reviews). Its time is the three steps run one after another.

- The cascade costs about half as much as `terra` on every review, with a similar F1 (the ranges
  overlap). It is much slower.
- `luna` with `clearly_positive` gave 7, 9 and 10 here, so the "7 of 14 every time" above does not
  always hold.
- The cascade is not part of the engine; it was measured with a one-off script outside the repository.

## Movie Q3: cascade, second measurement (2026-12-27)

Same cascade as above (wordings unchanged), 3 new runs on empty caches, after the engine was refactored.

| Run      | Predicted | Precision | Recall |   F1 | Rel. error | `terra` rows | Cost (USD) |
| -------- | --------: | --------: | -----: | ---: | ---------: | -----------: | ---------: |
| 1        |        11 |      0.91 |   0.71 | 0.80 |       0.21 |           10 |     0.0096 |
| 2        |        11 |      0.91 |   0.71 | 0.80 |       0.21 |           10 |     0.0100 |
| 3        |        11 |      0.91 |   0.71 | 0.80 |       0.21 |           11 |     0.0110 |
| **Mean** |        11 |      0.91 |   0.71 | 0.80 |       0.21 |              |     0.0102 |

- F1 is higher than in the first measurement (0.77) although the wordings did not change. The two
  sessions are not directly comparable, so read the difference as run-to-run or session noise.
- Against `terra` on every review with `overall_verdict` (F1 0.75, $0.0209, first session) the cascade is
  at least as good at about half the cost. That `terra` baseline was not re-run.
- Measured on one query only. The cascade is still a one-off script, not part of the engine.
- Q3 is a count query, so SemBench scores it by relative error, not F1. On that metric the cascade (0.21)
  does not beat plain `luna` with `overall_verdict` (0.12 in the first session, 0.24 in the benchmark runs of
  this day, per run 0.36, 0.21, 0.14) at a third of the cost.

## Movie Q3: rubric and few-shot examples from `terra`: no gain (2026-12-27)

`terra` is called once with the `clearly_positive` instruction and 8 unlabelled reviews of `taken_3`
(seed 0) and writes a rubric plus 4 examples (under 250 words). `luna` then judges every review with the
rubric in front of the same instruction. The meta prompt is generic and was fixed before the first run.
3 runs, empty caches.

| Plan                           | Predicted | Precision | Recall |               F1 | Rel. error | Cost (USD) |
| ------------------------------ | --------- | --------: | -----: | ---------------: | ---------: | ---------: |
| `luna`, `clearly_positive`     |           |      0.96 |   0.52 |             0.68 |       0.45 |     0.0031 |
| Rubric + examples, then `luna` | 9, 8, 6   |      0.96 |   0.52 | 0.68 (0.60-0.73) |       0.45 |     0.0069 |

The first row is the plain instruction from the benchmark runs of the same day.

- The means are equal and the cost is 2.2 times higher.
- All three rubrics send mixed or balanced reviews to False. That follows the instruction ("clearly
  positive") faithfully, while the gold label is the critic's verdict. A rubric written from the
  instruction alone cannot know this.
- The rubric differs between runs, which adds variance (recall 0.43 to 0.57).
- Measured on one query. It was a one-off script, not part of the engine.

## Movie Q3: `sem_filter` policies tests (2026-12-27)

`clearly_positive` wording, `luna` judges every row, `terra` re-judges the doubted rows. Three runs; within
a run the three policies share one empty cache, so they start from the same `luna` answers. Means:

| Policy      | Predicted | Precision | Recall | F1   | Relative error | Cost (USD) | Calls |
| ----------- | --------- | --------- | ------ | ---- | -------------- | ---------- | ----- |
| `COST`      | 7.3       | 1.00      | 0.52   | 0.69 | 0.48           | 0.0031     | 120   |
| `PRECISION` | 6         | 1.00      | 0.43   | 0.60 | 0.57           | 0.0046     | 127   |
| `RECALL`    | 8.7       | 1.00      | 0.62   | 0.76 | 0.38           | 0.0195     | 233   |

- `PRECISION` cannot help here: `luna` already had precision 1.00, so `terra` only removed correct rows.
- `RECALL` adds 1 to 2 true rows for 6.4 times the cost, since `luna` rejects about 113 of 120 rows.
- Latency was not measured (cached first-stage answers).

## Movie Q3: rating 1 to 5 instead of True / False (2026-12-27)

`luna` rates every review from 1 (clearly not) to 5 (clearly yes) for the claim "The movie review is
positive", so "clearly" becomes a threshold. The split of the instruction was done by hand. The plan was
chosen on `joker_2019` and `star_wars_the_rise_of_skywalker` (94 reviews, one run) by the rule fixed
beforehand: highest recall with precision at least 0.9. Then 3 runs on `taken_3`, empty caches.

| Plan                                      | Predicted  | Precision | Recall | F1   | Rel. error | Cost (USD) |
| ----------------------------------------- | ---------- | --------- | ------ | ---- | ---------- | ---------- |
| `luna`, `clearly_positive` (same session) | 7, 9, 7    | 0.96      | 0.52   | 0.68 | 0.45       | 0.0030     |
| Rating = 5                                | 7, 6, 7    | 0.86      | 0.40   | 0.55 | 0.52       | 0.0035     |
| Rating >= 4 (**chosen on dev**)           | 13, 12, 16 | 0.74      | 0.71   | 0.73 | 0.12       | 0.0035     |
| Rating 5, `terra` re-checks the 4s        | 12, 11, 13 | 0.84      | 0.71   | 0.77 | 0.14       | 0.0054     |

Dev results: rating = 5 had precision 1.00 and recall 0.55, rating >= 4 had 1.00 and 0.88, the `terra`
re-check 1.00 and 0.86.

- The precision floor did not transfer: the chosen plan had 1.00 on dev and 0.74 on `taken_3`. A likely
  cause (not tested) is the class balance: 60% of the dev reviews are positive against 12% of `taken_3`,
  so the same false positive rate costs far more precision there.
- The chosen plan has the lowest count error of these plans at about the cost of the plain filter. False
  positives and misses offset each other in that number.
- Against the hand-written cascade (P 0.91, R 0.71, F1 0.80, rel. error 0.21, $0.0102), the `terra`
  re-check costs half as much, with lower precision.
- Rating took 44 to 50 s per run for 120 reviews. One query only; a one-off script.

## Animals Q1: rating 1 to 5 with a `terra` re-check (2026-12-27)

Same rating prompt as on Movie Q3, unchanged. The main plan (rating 5, `terra` re-checks the 4s) was fixed
before the run. 3 runs, empty caches, 200 images, gold count 11. Means:

| Plan                                          | Predicted  | Precision | Recall |   F1 | Rel. error | Cost (USD) |
| --------------------------------------------- | ---------- | --------: | -----: | ---: | ---------: | ---------: |
| `luna`, True / False (same run)               | 9, 11, 9   |      0.84 |   0.73 | 0.78 |       0.12 |     0.0157 |
| Rating = 5                                    | 8, 8, 8    |      1.00 |   0.73 | 0.84 |       0.27 |     0.0179 |
| Rating >= 4                                   | 11, 12, 13 |      0.67 |   0.73 | 0.70 |       0.09 |     0.0179 |
| Rating 5, `terra` re-checks the 4s (**main**) | 8, 9, 10   |      0.90 |   0.73 | 0.80 |       0.18 |     0.0210 |

- The main plan does not transfer well: F1 rises by about one image, the count error is worse than the plain
  filter, and it costs 34% more.
- No true zebra was rated 4 (rating >= 4 has the same recall as rating = 5), so every image `terra` accepted
  was a false positive.
- Every plan misses the same number of zebras (recall 0.73); see [animals-misses.md](animals-misses.md).
- Rating = 5 had precision 1.00 in all 3 runs here, but lost precision and recall on Movie Q3 (0.86, 0.40).
  No single threshold was good on both queries.

## Generic stance cascade: not worth it (2026-12-27)

Same instruction as the benchmark, plus one generic sentence in the system prompt: `lenient` ("Answer
True if the claim holds at least partly or with reservations.") or `strict` ("Answer True only if the
claim clearly holds."). Cascade: `luna` lenient, then `luna` strict on the accepted rows, then `terra`
(no stance) on the rows where they differ. Means of 3 runs, empty caches.

| Query      | Plan          |   F1 | Precision / recall | Rel. error | Cost (USD) | Time (s) |
| ---------- | ------------- | ---: | ------------------ | ---------: | ---------: | -------: |
| Movie Q3   | `luna`        | 0.62 | 0.88 / 0.48        |       0.45 |     0.0030 |       74 |
| Movie Q3   | `terra`       | 0.68 | 1.00 / 0.52        |       0.48 |     0.0187 |        9 |
| Movie Q3   | `luna` strict | 0.69 |                    |       0.40 |     0.0032 |          |
| Movie Q3   | cascade       | 0.69 | 1.00 / 0.52        |       0.48 |     0.0042 |      131 |
| Animals Q1 | `luna`        | 0.72 | 0.71 / 0.73        |       0.03 |     0.0157 |      191 |
| Animals Q1 | `terra`       | 0.58 | 0.48 / 0.73        |       0.52 |     0.1543 |       46 |
| Animals Q1 | `luna` strict | 0.81 |                    |       0.21 |     0.0158 |          |
| Animals Q1 | cascade       | 0.78 | 0.84 / 0.73        |       0.12 |     0.0213 |      219 |

- **One `strict` call per row is as good as the cascade or better, and cheaper**, so the cascade was not
  implemented. The `luna` strict and lenient rows were scored from the cached answers of the same runs.
- `lenient` alone scored lower (F1 0.66 and 0.67), so the gain comes from the `strict` sentence.
- By Animals Q1's own metric (relative error on the count), plain `luna` is still best: its false
  positives offset its misses.
- `terra` is worse than `luna` on Animals Q1 (8 to 10 false positives).
- Tried on these two queries only.

## Generic `strict` stance on the queries that filter or join (2026-12-27)

`strict` adds "Answer True only if the claim clearly holds." to the filter prompt, and "Answer true for a
candidate only if the claim clearly holds." to the join classify prompt. 3 runs each, empty caches.
`ecomm_q3` and `mmqa_q1` only use `SemMap`, so their requests do not change and they were not run.

| Query       | Metric     | Current (3 runs)   | `strict` (3 runs) |
| ----------- | ---------- | ------------------ | ----------------- |
| movie_q1    | F1         | 1.00, 1.00, 1.00   | 1.00, 1.00, 1.00  |
| ecomm_q1    | F1         | 1.00, 1.00, 1.00   | 1.00, 1.00, 1.00  |
| movie_q3    | F1         | 0.61, 0.64, 0.64   | 0.73, 0.67, 0.67  |
| movie_q3    | rel. error | 0.36, 0.43, 0.43   | 0.43, 0.50, 0.50  |
| animals_q1  | F1         | 0.70, 0.80, failed | 0.84, 0.80, 0.80  |
| animals_q1  | rel. error | 0.09, 0.18, failed | 0.27, 0.18, 0.18  |
| animals_q10 | correct    | 1 of 3             | 0 of 3            |
| mmqa_q2a    | F1         | 0.83, 0.67, 1.00   | 0.33, 1.00, 0.83  |
| mmqa_q7     | F1         | failed, 0.91, 0.83 | 1.00, 0.91, 0.91  |

Cost and calls are about the same for both.

- **`strict` is not made the default.** It removes false positives (F1 up on movie_q3, animals_q1 and
  mmqa_q7), but the count metrics of movie_q3 and animals_q1 get worse and animals_q10 is never right.
- Run-to-run variation is large, above all for mmqa_q2a, so 3 runs do not settle that query.
- Two runs failed. mmqa_q7: the proxy returned HTTP 400 "max_tokens or model output limit was reached",
  which aborts the whole query. animals_q1: connection reset by the server.

## How to reproduce

```bash
uv run --env-file .env python -m benchmark.<name>
```

A benchmark run uses a new, empty API cache, so every request is sent and paid. `USE_CACHE=1` reads the
project cache instead; do not compare times of such runs.

## MMQA q2a: re-asking the returned pairs (2026-12-27)

This and the next two sections used the previous join conditions and no image prefilter.

The classify join (`gpt-6-luna`) runs as usual, then each returned pair is asked again on its own with
`sem_filter` and the same condition. Three runs, each with an empty cache; `terra` and `luna` verify the
same pairs.

| Run | Join: pairs, P / R | Verified by `terra`: P / R | Verified by `luna`: P / R | Join cost (USD) | `terra` / `luna` verify cost (USD) |
| --: | ------------------ | -------------------------- | ------------------------- | --------------: | ---------------------------------- |
|   1 | 5, 1.00 / 1.00     | 1.00 / 1.00                | 1.00 / 1.00               |          0.0092 | 0.0011 / 0.0001                    |
|   2 | 10, 0.50 / 1.00    | 1.00 / 1.00                | 1.00 / 1.00               |          0.0094 | 0.0039 / 0.0005                    |
|   3 | 10, 0.50 / 1.00    | 1.00 / 1.00                | 1.00 / 1.00               |          0.0093 | 0.0041 / 0.0003                    |

- `luna` rejects the wrong pairs as well as `terra` does, so no stronger model is needed here. A likely
  cause (not tested) is that a single yes/no question is judged more carefully than a candidate list.
- The evidence is narrow: the wrong pairs are one image (`0dde99d6...png`) with two track names.
- Verify costs are what the client counts. It also counts cache hits, and the 10 pairs hold only 4
  distinct (track, image) questions, so the real cost is lower. An implementation should deduplicate.
- Run 1 of the join returned no wrong pair, so q2a precision is not always 0.50.

## MMQA q7: the same verify step (2026-12-27)

`SemFilter(Europe)` then the classify join as usual, then each returned pair asked again with `luna`.
Three runs, each with an empty cache. The gold answer has 5 pairs.

| Run | Join: pairs, P / R | After verify: pairs, P / R | True pairs removed | Join cost / time | Verify cost / time |
| --: | ------------------ | -------------------------- | -----------------: | ---------------- | ------------------ |
|   1 | 6, 0.83 / 1.00     | 5, 1.00 / 1.00             |                  0 | $0.0210 / 88 s   | $0.0003 / 7 s      |
|   2 | 5, 1.00 / 1.00     | 5, 1.00 / 1.00             |                  0 | $0.0215 / 93 s   | $0.0002 / 2 s      |
|   3 | 5, 1.00 / 1.00     | 5, 1.00 / 1.00             |                  0 | $0.0208 / 107 s  | $0.0003 / 16 s     |

Over q2a and q7 (6 runs) the verify step removed every wrong pair and no true pair, for 1% to 5% of the
join cost. Limits: only two distinct wrong images were seen, both gold sets have 5 pairs, and the step
cannot add a pair that the join missed.

## `verify` on and off, same session (2026-12-27)

All 9 queries with the benchmark code (`verify=True` in the two joins), and mmqa_q2a and mmqa_q7 again with
`verify=False`. 3 runs each, empty cache per run; the two settings are independent runs, so their joins can
differ. The `verify=False` runs came from a one-off wrapper and are not in `benchmark/csv/`.

| Query    | `verify` | Precision (3 runs) | Mean | Recall | Calls | Time (s) | Cost (USD) |
| -------- | -------- | ------------------ | ---- | ------ | ----- | -------- | ---------- |
| mmqa_q2a | off      | 0.50, 0.50, 0.71   | 0.57 | 1.00   | 100   | 47       | 0.0091     |
| mmqa_q2a | on       | 1.00, 1.00, 0.63   | 0.88 | 1.00   | 103   | 51       | 0.0096     |
| mmqa_q7  | off      | 0.63, 1.00, 1.00   | 0.88 | 1.00   | 200   | 160      | 0.0205     |
| mmqa_q7  | on       | 1.00, 1.00, 1.00   | 1.00 | 1.00   | 205   | 200      | 0.0202     |

- `verify` raises precision without losing recall, but it is not certain: in the third mmqa_q2a run it
  confirmed all the wrong pairs.
- The other 7 queries have no join, so `verify` cannot change them.
- The time difference on mmqa_q7 is larger than the earlier measured verify step (2 to 16 s) and is
  likely latency noise (not tested).

## Self-disagreement cascade: not worth it (2026-12-27)

`luna` answers the same filter twice (two empty caches); only rows where the answers differ go to
`terra`. Unlike the cascade above, it needs no second wording. Means of 3 runs.

| Query      | Plan        |   F1 | Rel. error | Cost (USD) | Time (s) |
| ---------- | ----------- | ---: | ---------: | ---------: | -------: |
| Movie Q3   | `luna` once | 0.63 |       0.40 |     0.0031 |       48 |
| Movie Q3   | cascade     | 0.65 |       0.45 |     0.0063 |      109 |
| Animals Q1 | `luna` once | 0.74 |       0.03 |     0.0160 |       82 |
| Animals Q1 | cascade     | 0.75 |       0.06 |     0.0343 |      158 |

- Only 0 to 4 rows per run differ between the two answers. `terra` judged 8 of those 10 rows correctly.
- Of the 42 errors of the first `luna` pass (6 runs together), only 5 (12%) were on such rows. The other
  88% were answered wrongly both times, so `terra` never saw them.
- The cascade costs about twice as much for no clear gain, so it was not implemented. For these two
  queries, asking the same question again is not a useful uncertainty signal.

## Movie Q1 with the SemData API (2026-12-27)

`benchmark.movie_q1` rewritten with the chainable `SemData` API: `sem_filter` -> `project` -> `limit(5)`.
One run on branch `feature/cascade-optimize` (commit `a79cb80` plus the uncommitted rewrite). The cache was
not necessarily empty, so the time is not comparable with the table above.

| Returned `reviewId`                         |    P |    R | Calls | Prompt tok. | Completion tok. | Cost (USD) | Time (s) |
| ------------------------------------------- | ---: | ---: | ----: | ----------: | --------------: | ---------: | -------: |
| 2655994, 2610735, 2519431, 2617930, 2607017 | 1.00 | 1.00 |    20 |       1,961 |             856 |   0.000624 |     23.5 |

Quality, calls and prompt tokens are the same as in the hand-built plan (P 1.00, R 1.00, 20 calls,
1,961 prompt tokens).

## Animals Q1 with the SemData API (2026-12-27)

`benchmark.animals_q1` rewritten: `sem_filter` -> `project("ImagePath")`. One run on branch
`feature/cascade-optimize` (commit `a79cb80` plus the uncommitted rewrite).

| Predicted (gold 11) | Rel. error | TP / FP / FN |    P |    R |   F1 | Calls | Prompt tok. | Completion tok. | Cost (USD) | Time (s) |
| ------------------: | ---------: | ------------ | ---: | ---: | ---: | ----: | ----------: | --------------: | ---------: | -------: |
|                  12 |       0.09 | 8 / 4 / 3    | 0.67 | 0.73 | 0.70 |   200 |     133,488 |           5,445 |   0.016071 |    193.9 |

- Same prompt tokens as the hand-built plan (133,488), so the requests have the same size.
- The 3 false negatives are again the three images in [animals-misses.md](animals-misses.md).
- False positives (4): `2021-12-23-18-25-55` (`WATERBUCK`), `2021-12-24-07-31-15` (`IMPALA`),
  `2021-12-08-15-11-58` and `2021-10-21-17-46-24` (both `WARTHOG`).

## Temperature 0 with no reasoning (2026-12-27)

`gpt-6-luna` accepts `temperature` 0 only with `reasoning_effort="none"`, so both change together and
their effects cannot be separated. "Current" is temperature 1 with effort chosen by prompt length.
All 9 queries, 3 runs per setting, empty caches, same session. Quality is the mean of 3 runs.
"Unstable rows" counts result rows that appear in some runs but not in all, over all rows seen.

| Query       | Metric     |     Current |         `temp0` | Unstable rows, current / `temp0` | Cost (USD), current / `temp0` |
| ----------- | ---------- | ----------: | --------------: | -------------------------------- | ----------------------------- |
| movie_q1    | F1         |        1.00 |            1.00 | 0/5 / 0/5                        | 0.00059 / 0.00024             |
| movie_q3    | F1         |        0.65 |            0.65 | 5/12 / 1/7                       | 0.0031 / 0.0014               |
| movie_q3    | rel. error |        0.38 |            0.52 |                                  |                               |
| ecomm_q1    | F1         |        1.00 |            1.00 | 0/7 / 0/7                        | 0.00070 / 0.00060             |
| ecomm_q3    | ARI        |        1.00 |            1.00 | 0/20 / 0/20                      | 0.00093 / 0.00072             |
| mmqa_q1     | F1         |        1.00 |            1.00 | 0/1 / 0/1                        | 0.00002 / 0.00002             |
| mmqa_q2a    | P / R      | 0.50 / 1.00 | 1.00 / **0.40** | 0/10 / 0/2                       | 0.0094 / 0.0063               |
| mmqa_q7     | F1         |        0.94 |            1.00 | 3/8 / 0/5                        | 0.0202 / 0.0097               |
| animals_q1  | F1         |        0.75 |            0.84 | 3/12 / 0/8                       | 0.0158 / 0.0138               |
| animals_q1  | rel. error |        0.12 |            0.27 |                                  |                               |
| animals_q10 | correct    |      1 of 3 |          0 of 3 | 3/3 / 0/1                        | 0.0158 / 0.0138               |

One pass over the 9 queries: **$0.066 current, $0.046 `temp0`** (30% less), with about the same time
(560 s).

- **`temp0` is much more stable:** 1 unstable row across all queries against 14. It is still not fully
  deterministic (movie_q3).
- **It is cheaper**, most on mmqa_q7 (half).
- **It is more reluctant to say yes:** precision goes up, but q2a loses 3 of its 5 gold pairs in every run,
  the count metrics of movie_q3 and animals_q1 get worse and animals_q10 is never right. `verify` cannot
  bring back a pair the join missed.
- Not made the default. It is a candidate setting for a low-cost or reproducible policy.

## MMQA q2a: three generic fixes for the missed pairs: no gain (2026-12-28)

The join misses 3 of the 5 gold pairs of q2a: the model does not accept the "Santa Anita Park" logo for
"Oak Tree at Santa Anita Park". Three generic changes were tried, on q2a and on q7 as a control. Commit
`592dcb4`, `gpt-6-luna`, `verify` and SigLIP on, a new empty cache per run. All three were one-off scripts
outside the repository; `src/` was not changed. The baseline is the 3 runs of the unchanged join from the
same day.

1. **Canonical names:** one request per 40 labels asks for the common canonical name of each label. A label
   whose name changed is joined under both names, so no original candidate is lost.
2. **Resolve within the column** (after the `resolve` operator of DocETL): one request groups the column
   values that would give the same answer, and a match is shared inside a group. It changes no join request,
   so it was applied to the baseline results (5 requests per query).
3. **Matching rule in the prompt**, added to both the classify and the `verify` prompt: "Match by the entity
   shown, not by exact wording: a candidate that names the same entity under a longer or more specific name
   also matches." Before the run the criterion was fixed: keep it only if q2a recall goes up and the
   precision of q2a and q7 does not go down.

| Query | Change                  | Precision (3 runs) | Mean P | Recall (every run) | Mean cost (USD) |
| ----- | ----------------------- | ------------------ | -----: | -----------------: | --------------: |
| q2a   | none (baseline)         | 1.00, 1.00, 1.00   |   1.00 |               0.40 |          0.0011 |
| q2a   | canonical names         | 1.00, 1.00, 1.00   |   1.00 |               0.40 |          0.0016 |
| q2a   | resolve within column   | 1.00, 1.00, 1.00   |   1.00 |               0.40 |         +0.0001 |
| q2a   | matching rule in prompt | 1.00, 1.00, 1.00   |   1.00 |               0.40 |          0.0012 |
| q7    | none (baseline)         | 0.62, 0.62, 0.71   |   0.65 |               1.00 |          0.0236 |
| q7    | canonical names         | 0.62, 0.71, 0.62   |   0.65 |               1.00 |          0.0248 |
| q7    | resolve within column   | 0.62, 0.62, 0.71   |   0.65 |               1.00 |         +0.0003 |
| q7    | matching rule in prompt | 0.50, 0.83, 0.56   |   0.63 |               1.00 |          0.0267 |

- **None is in the engine.** No change recovered a missed pair.
- **Canonical names:** for q2a the model rewrote the label to "Oak Tree Racing Association", the organiser,
  in 2 runs and left it unchanged in 1. For q7 it only changed spellings ("LATAM Brasil" to "LATAM Airlines
  Brasil", "Flynas" to "flynas", "Air Do" to "AIRDO").
- **Resolve:** the model returned no group in any of the 10 requests.
- **Matching rule:** the q7 difference is small against the spread between runs, so it shows no gain rather
  than a clear loss.
- The reading "the model takes the condition literally" is an inference; the model gives no reasons.
- All three ideas came after seeing the q2a failure, and were tried on these two queries only. Not tried: a
  stronger model (`terra`) for the join or for the resolve step.

## MMQA q2a and q7: join strategy, model and extract-then-match (2026-12-28)

Three follow-ups on the missed q2a pairs. All used one-off scripts outside the repository, `src/` was not
changed, every run had a new empty cache, SigLIP was on, and no run logged a warning. q7 has 82 airlines and
48 images after SigLIP.

### Join strategy and model, q2a

| Strategy | Model        | Precision (every run) | Recall (3 runs)  | Calls | Mean cost (USD) | Seconds |
| -------- | ------------ | --------------------: | ---------------- | ----: | --------------: | ------- |
| classify | `gpt-6-luna` |                  1.00 | 0.40, 0.40, 0.40 |    13 |          0.0011 | 11-13   |
| classify | `terra`      |                  1.00 | 0.40, 0.40, 0.40 |    13 |          0.0085 | 7-8     |
| nested   | `gpt-6-luna` |                  1.00 | 1.00, 0.40, 1.00 |    72 |          0.0034 | 13-15   |
| nested   | `terra`      |                  1.00 | 0.40, 1.00, 1.00 |    72 |          0.0279 | 11-12   |

- Nested found all pairs in 4 of 6 runs, classify in none. The stronger model made no difference.
- Classify never proposes "Oak Tree at Santa Anita Park", so `verify` has nothing to keep.
- The three missed rows share one track name, so one answer decides them all and recall jumps between 0.40
  and 1.00.

### Join strategy, q7 (`gpt-6-luna`)

| Strategy | Precision (3 runs) | Recall (3 runs)  | Calls | Mean cost (USD) | Seconds |
| -------- | ------------------ | ---------------- | ----: | --------------: | ------- |
| classify | 0.80, 0.71, 0.62   | 0.80, 1.00, 1.00 |  ~104 |           0.023 | 46-54   |
| nested   | 0.24, 0.24, 0.21   | 1.00, 1.00, 1.00 |  3936 |           0.209 | 435-513 |

- Asked pair by pair, a few images are accepted for many airlines. Nested helps q2a and hurts q7, so
  classify stays the default.

### Extract-then-match (`gpt-6-luna`)

A `sem_map` reads the organisation shown by each logo, with no candidates (or `unknown`), then a text
`sem_filter` asks for every (label, distinct name) pair whether it is that organisation's logo. The idea is
close to the `project-sim-filter` join of LOTUS (arXiv 2407.11418), which compares embeddings instead. The
criterion was fixed before the run: keep it only if mean precision and recall on both queries are not below
classify and one is higher.

| Query | Precision (3 runs) | Recall (every run) | Calls     | Mean cost (USD) | Seconds |
| ----- | ------------------ | -----------------: | --------- | --------------: | ------- |
| q2a   | 1.00, 1.00, 1.00   |               1.00 | 36        |          0.0015 | 8-13    |
| q7    | 0.62, 0.56, 0.33   |               1.00 | 2344-2508 |           0.068 | 205-223 |

- **Rejected by the criterion:** q2a is solved, but mean q7 precision falls from 0.71 to 0.50.
- Reading the images worked: all 5 gold pairs of q7 were found in every run. The false positives come from
  the match step, which pairs airlines with other text read from an image ("V", "View from the Top").

### Match step without the LLM, on the names already read

The names read in the 3 runs above were matched again without new chat requests: by cosine similarity of
embeddings (thresholds 0.50 to 0.90 in steps of 0.05), and by a string rule that accepts a pair when every
word of the read name is a word of the label, ignoring case. Embedding 131 texts with both models cost
0.00007 USD.

| Match step                  | q2a precision / recall | q7 precision / recall |
| --------------------------- | ---------------------- | --------------------- |
| LLM per pair (above)        | 1.00 / 1.00            | 0.33-0.62 / 1.00      |
| `3-small` >= 0.65           | 1.00 / 1.00            | 0.44 / 0.80           |
| `3-small` >= 0.80           | 1.00 / 0.40            | 1.00 / 0.60           |
| `3-large` >= 0.70 or 0.75   | 1.00 / 1.00            | 1.00 / 0.60           |
| every word of name in label | 1.00 / 1.00            | 1.00 / 1.00           |

- **No embedding threshold keeps both precision and recall at 1.00 on q7.** The best setting, `3-large` at
  0.70, solves q2a but loses 2 of the 5 q7 pairs.
- **The string rule is perfect on these names, but this is not evidence that it generalises.** It was chosen
  after seeing the names, the gold set is 10 pairs, and it cannot match abbreviations, translations or a
  brand name that differs from the label. A one-word name such as "Airlines" would match every airline. It
  needs a test on queries that were not used to choose it.

### Verify on the image, one word against chain-of-thought

The 21 distinct pairs accepted by the 3 extract-then-match runs (7 correct, 14 wrong) were asked again on the
original image: once with the one-word True/False prompt of `sem_filter`, once asking for a JSON object that
first says what the image shows (`logo_seen`) and then `match`. `gpt-6-luna`, effort low, 3 runs per arm.

| Verify           | Correct pairs kept | Wrong pairs accepted | q7 precision / recall after verify | Cost, 21 pairs (USD) |
| ---------------- | ------------------ | -------------------- | ---------------------------------- | -------------------: |
| one word         | 7/7 in every run   | 1 in one run of 3    | 0.83-1.00 / 1.00                   |               0.0009 |
| chain-of-thought | 7/7 in every run   | 0                    | 1.00 / 1.00                        |               0.0016 |

- The verify step itself removes the false positives of the name match. Chain-of-thought adds almost nothing
  here and costs about 1.7 times more. It was not tried inside the nested join.
- These pairs came from earlier failures and do not include the image that fails below.

### Whole plan with SigLIP top 10: pandas merge against `SemData`

Extract, match and one-word verify in one run, SigLIP `top_k=10` (29 images for q2a, 68 for q7),
`gpt-6-luna`, effort fixed to low for every request. **One run per cell.** The `merge` variant calls the
operators directly, drops images read as `unknown` and joins with pandas. The `SemData` variant is
`from_frame().sem_map()`, then `sem_join()` and `sem_filter()`, which cannot drop `unknown` because `where()`
only works before the first operator. Both used one-off scripts, `src/` was not changed, no run logged a
warning.

| Variant | Query | Precision | Recall | Calls | Cost (USD) | Seconds |
| ------- | ----- | --------: | -----: | ----: | ---------: | ------: |
| merge   | q2a   |      1.00 |   1.00 |   140 |     0.0052 |      16 |
| merge   | q7    |      1.00 |   1.00 |  3685 |     0.0962 |     241 |
| SemData | q2a   |      1.00 |   1.00 |   142 |     0.0056 |      20 |
| SemData | q7    |      0.56 |   1.00 |  3782 |     0.1052 |     269 |

- Before verify, the `merge` variant had precision 0.83 on q2a and 0.56 on q7.
- **All 4 wrong q7 pairs of the `SemData` run are on one image, a dolphin clip art** (`0ac83693...jpg`). The 3
  earlier runs read it as `unknown`. The likely cause is that `unknown` reached the match step as a name and
  verify then accepted the image. This is an inference: the run did not save the names or the step outputs.
- **Verify does not protect against this image**, which the nested join also accepted for many airlines. A
  relational filter that works after `sem_map` is needed for this plan.
- Cost is about 4 times and time about 5 times that of classify on q7, almost all of it in the match step.
- Top 10 showed no gain over top 5 on these two queries: recall was already 1.00 with top 5.

### Two more repeats of the `merge` variant

Same setup as above (top 10, effort low, `unknown` dropped), so 3 runs in total. No run logged a warning.

| Run | q2a precision / recall | q7 precision before verify | q7 precision / recall | q7 cost (USD) | q7 seconds |
| --- | ---------------------- | -------------------------: | --------------------- | ------------: | ---------: |
| 1   | 1.00 / 1.00            |                       0.56 | 1.00 / 1.00           |         0.096 |        241 |
| 2   | 1.00 / 1.00            |                       0.25 | 1.00 / 1.00           |         0.105 |        250 |
| 3   | 1.00 / 1.00            |                       0.45 | 1.00 / 1.00           |         0.099 |        246 |

- **Against classify** (3 runs): q2a recall 0.40 to 1.00 at about 5 times the cost (0.0011 to 0.0051 USD);
  q7 precision / recall 0.71 / 0.93 to 1.00 / 1.00 at about 4 times the cost and 5 times the time.
- In the 2 runs that saved the names, the dolphin image was read as `unknown` and never reached the match
  step.
- **Not evidence that the plan generalises:** it was designed from the failures on these two queries and has
  not been tried on any other. It is a candidate for a high-accuracy policy, not for the default.

## `image_caption` join in the engine: batched match and a stricter caption (2026-12-28)

`sem_join` strategy `image_caption`: caption each SigLIP survivor (`top_k=10`) once, match captions with
labels as text, verify on the image. All runs: `gpt-6-luna`, empty API cache, means of the runs.

| Query | Plan                             | Runs | Precision |   Recall | Calls | Cost (USD) | Seconds |
| ----- | -------------------------------- | ---: | --------: | -------: | ----: | ---------: | ------: |
| q2a   | classify (2026-12-27)            |    3 |      1.00 |     0.40 |    14 |     0.0012 |      18 |
| q2a   | caption, match pair by pair      |    7 |      1.00 |     0.94 |   149 |     0.0093 |      30 |
| q2a   | caption, match always batched    |    3 |      1.00 |     0.40 |    51 |     0.0053 |      25 |
| q2a   | **strict caption, hybrid match** |    3 |  **1.00** | **1.00** |   106 |     0.0066 |      25 |
| q7    | classify (2026-12-27)            |    3 |      0.65 |     1.00 |   104 |     0.0230 |      63 |
| q7    | caption, match pair by pair      |    3 |      0.50 |     1.00 |  4047 |     0.1375 |     313 |
| q7    | caption, match always batched    |    3 |      0.83 |     1.00 |   178 |     0.0283 |      45 |
| q7    | **strict caption, hybrid match** |    3 |  **1.00** | **1.00** |   104 |     0.0116 |      26 |

Seconds from different days are not comparable: the latency of unchanged queries also dropped several times.

- **Pair by pair** is what recovers q2a (the logo of "Santa Anita Park" also counts for "Oak Tree at Santa
  Anita Park"). Batched, the model returns only the exact name, as classify does.
- **Batched** (50 labels per request, `join_classify` on the captions) is what keeps q7 cheap: pair by pair
  it sent about 4000 requests, because every image that is not an airline logo still got a name.
- **Strict caption.** One added sentence: answer `unknown` if the image is not the kind of thing the statement
  asks about, or no text or well-known mark identifies it. In a caption-only comparison (1 run) named images
  fell from 47 to 21 of 68 on q7 and from 22 to 12 of 29 on q2a, and all 6 gold images kept their name.
- **Hybrid rule:** pair by pair up to 500 (label, caption) pairs, batched above. q2a had 66-84 pairs, q7
  1066-1558. All 6 hybrid runs returned exactly the gold pairs; rows are labelled `caption_hybrid` in
  `benchmark/csv/`.
- **Not evidence of generalisation.** The caption sentence and the threshold of 500 were chosen after looking
  at the failures of exactly these two queries. No other query was tried. A logo-free image (an animal, a
  damaged product) may be turned into `unknown` by the strict sentence.

## Reason-then-verdict in `sem_filter`: no gain (2026-12-29)

Idea: ask for `{"reason": "<one sentence>", "verdict": true/false}` instead of one word, so that the model
weighs both sides of a review before it decides. `gpt-6-luna`, 3 runs per configuration, an empty cache for
each. The draft was not added to the engine.

Kept only if all of these held (fixed before the first run): recall on `clearly_positive` up by at least
2 of 14 gold reviews with precision at least 0.85, and no lower F1 on Animals Q1.

| Query                        | Mode     | Predicted  | Precision | Recall |   F1 | Rel. error | Calls | Completion tok. | Cost (USD) |
| ---------------------------- | -------- | ---------- | --------: | -----: | ---: | ---------: | ----: | --------------: | ---------: |
| Movie Q3, `clearly_positive` | direct   | 8, 7, 7    |      1.00 |   0.52 | 0.69 |       0.48 |   120 |           3,887 |     0.0031 |
|                              | reasoned | 6, 7, 7    |      1.00 |   0.48 | 0.64 |       0.52 |   120 |           7,888 |     0.0054 |
| Movie Q3, `overall_verdict`  | direct   | 17, 18, 16 |      0.59 |   0.71 | 0.65 |       0.21 |   120 |           4,905 |     0.0037 |
|                              | reasoned | 13, 18, 15 |      0.66 |   0.71 | 0.69 |       0.14 |   120 |           8,648 |     0.0059 |
| Animals Q1 (gold 11)         | direct   | 11, 10, 10 |      0.78 |   0.73 | 0.75 |       0.06 |   200 |           4,515 |     0.0156 |
|                              | reasoned | 10, 13, 10 |      0.74 |   0.73 | 0.73 |       0.12 |   202 |           9,746 |     0.0190 |

Values other than `Predicted` are means of the 3 runs.

- **Rejected:** recall on `clearly_positive` fell, and F1 on Animals Q1 fell slightly. Cost rose by about
  60-75% on Q3 and 22% on Animals Q1.
- The reasons of the rejected gold reviews show that the model reads them correctly and then applies
  "clearly" strictly, for example "calls it the weakest of the trilogy, so it is not clearly positive".
  The misses come from the wording, not from a lack of reasoning.
- `overall_verdict` gained some precision with the same 10 true positives, but the predicted count varied
  from 13 to 18 between runs, so 3 runs do not show a real improvement.
- Four of the 14 gold reviews were kept by no configuration in any run (`2241817`, `2241826`, `2748201`,
  `2527493`). With these two wordings, recall 0.71 was the observed ceiling.
- Direct calls already send `reasoning_effort` `low` for instructions of this length, which may be why an
  explicit reason adds little (not tested).

## Batched `sem_filter`: several rows per request (2026-12-29)

One request judges `batch_size` rows and returns a JSON object that maps each item number to true or false.
`gpt-6-luna`, `reasoning_effort` `low` for every request (by text length, long batches would get `medium`),
3 runs, an empty cache for each. Run 1 keeps the CSV order, runs 2 and 3 shuffle it. The draft was not added
to the engine.

A batch size was to be kept if it cost at most half of `batch_size` 1 and lost at most 0.03 F1 on both
wordings (fixed before the first run). `taken_3` is Movie Q3 (14 positive of 120); `joker_2019` checks a
mostly positive movie (34 positive of 52). Means of 3 runs:

| Movie        | Wording            | Batch | Precision | Recall |   F1 | Rel. error | Calls | Cost vs. batch 1 |
| ------------ | ------------------ | ----: | --------: | -----: | ---: | ---------: | ----: | ---------------: |
| `taken_3`    | `clearly_positive` |     1 |      0.96 |   0.50 | 0.66 |       0.48 |   120 |             100% |
|              |                    |     5 |      0.93 |   0.64 | 0.76 |       0.31 |    24 |              54% |
|              |                    |    10 |      0.93 |   0.62 | 0.74 |       0.33 |    12 |              47% |
|              |                    |    20 |      0.89 |   0.57 | 0.70 |       0.36 |     6 |              38% |
| `taken_3`    | `overall_verdict`  |     1 |      0.63 |   0.71 | 0.67 |       0.14 |   120 |             100% |
|              |                    |     5 |      0.62 |   0.71 | 0.66 |       0.17 |    24 |              58% |
|              |                    |    10 |      0.65 |   0.71 | 0.68 |       0.10 |    12 |              50% |
|              |                    |    20 |      0.72 |   0.71 | 0.71 |       0.05 |     6 |              44% |
| `joker_2019` | `clearly_positive` |     1 |      1.00 |   0.66 | 0.79 |       0.34 |    52 |             100% |
|              |                    |     5 |      1.00 |   0.75 | 0.85 |       0.25 |    11 |              65% |
|              |                    |    10 |      1.00 |   0.73 | 0.84 |       0.27 |     6 |              49% |
|              |                    |    20 |      1.00 |   0.72 | 0.83 |       0.28 |     3 |              46% |
| `joker_2019` | `overall_verdict`  |     1 |      1.00 |   0.89 | 0.94 |       0.11 |    52 |             100% |
|              |                    |     5 |      1.00 |   0.86 | 0.93 |       0.14 |    11 |              69% |
|              |                    |    10 |      1.00 |   0.84 | 0.91 |       0.16 |     6 |              55% |
|              |                    |    20 |      1.00 |   0.81 | 0.90 |       0.19 |     3 |              49% |

- **Cost:** on `taken_3`, batch sizes 10 and 20 met both conditions. On `joker_2019`, size 10 missed the cost
  bar on `overall_verdict` (55%) and size 20 lost 0.05 F1 there. At size 10, prompt tokens fell by about 55%.
- **Recall:** batching moves the threshold of the model, but not in one direction: more rows were accepted
  with `clearly_positive`, fewer with `overall_verdict` on `joker_2019`. The gain of 2 of 14 gold reviews at
  size 5 on `taken_3` met the bar exactly. This does not show that the model compares the rows with each other.
- **Latency:** no clear gain. Batch size 1 already sends 20 requests in parallel, and the times varied a lot.
- No batch returned unusable JSON. Total cost of all 48 runs: about $0.07.
- **Not tested:** images, joins, other models, and `LIMIT` plans, where batching reduces the saving from
  stopping early.

## Batched `sem_filter` on images (2026-12-29)

Animals Q1 (200 images, gold 11), `gpt-6-luna`, `reasoning_effort` `low`, 3 runs, an empty cache for each;
runs 2 and 3 shuffle the images. Every image directly follows its item label.

A batch size was to be kept if it cost at most half of `batch_size` 1 and lost at most 0.03 F1 (fixed before
the first run).

| Batch | Predicted  | Precision | Recall |   F1 | Rel. error | Calls | Prompt tok. | Cost (USD) |
| ----: | ---------- | --------: | -----: | ---: | ---------: | ----: | ----------: | ---------: |
|     1 | 10, 9, 14  |      0.75 |   0.73 | 0.73 |       0.18 |   200 |     133,488 |     0.0159 |
|     5 | 11, 12, 11 |      0.71 |   0.73 | 0.72 |       0.03 |    40 |     124,968 |     0.0183 |
|    10 | 9, 9, 9    |      0.89 |   0.73 | 0.80 |       0.18 |    20 |     123,328 |     0.0170 |

- **Quality did not drop:** recall is the same at every size, and size 10 had the highest F1.
- **No saving:** images are most of the prompt, so batching cuts prompt tokens by only about 8%, and the cost
  was 7-15% higher (cause not checked). Both sizes fail the cost bar.
- The engine accepts image columns with `batch_size` above 1, but the default stays 1.
- One query and one model only.

## Movie Q3 through the engine with `batch_size` 10 (2026-12-29)

`python -m benchmark.movie_q3`, `SemQ` plan, `gpt-6-luna`, empty cache, **one run per wording**.
The batch 1 column is the range of earlier runs without verification in `benchmark/csv/movie_q3.csv`
(2026-12-28), so it was not measured side by side.

| Wording          | Batch | Precision |    Recall | Predicted | Calls | Prompt tok. |    Cost (USD) | Time (s) |
| ---------------- | ----: | --------: | --------: | --------: | ----: | ----------: | ------------: | -------: |
| clearly_positive |     1 |      1.00 | 0.50-0.64 |       7-9 |   120 |      11,119 | 0.0030-0.0034 |    10-32 |
| clearly_positive |    10 |      0.82 |      0.64 |        11 |    12 |       5,465 |        0.0014 |      5.2 |
| overall_verdict  |     1 | 0.56-0.67 |      0.71 |     15-18 |   120 |      12,199 | 0.0033-0.0038 |    14-33 |
| overall_verdict  |    10 |      0.63 |      0.71 |        16 |    12 |       5,573 |        0.0014 |      4.9 |

Cost fell to about 45% of batch 1. F1 stays inside the batch 1 range for both wordings; `clearly_positive`
traded precision for recall. One run cannot separate that from noise, and proxy load changes the times a lot.

## Movie Q3: `batch_size` 1 and 10 interleaved (2026-12-29)

`SemQ` plan, `gpt-6-luna`, empty cache for every run, 3 runs per cell, the two sizes alternating in one
session (label `batch_interleaved` in `benchmark/csv/movie_q3.csv`). Gold count 14. Values are means,
ranges in brackets. These supersede the single run above.

| Wording          | Batch | Precision        | Recall           |   F1 | Rel. error | Calls | Cost (USD) | Time (s)         |
| ---------------- | ----: | ---------------- | ---------------- | ---: | ---------: | ----: | ---------: | ---------------- |
| clearly_positive |     1 | 0.96 (0.88-1.00) | 0.52 (0.50-0.57) | 0.68 |       0.45 |   120 |     0.0031 | 25.2 (12.2-49.6) |
| clearly_positive |    10 | 0.81 (0.80-0.82) | 0.60 (0.57-0.64) | 0.68 |       0.26 |    12 |     0.0014 | 5.7 (5.4-6.2)    |
| overall_verdict  |     1 | 0.66 (0.59-0.71) | 0.71             | 0.68 |       0.10 |   120 |     0.0035 | 25.7 (17.9-34.1) |
| overall_verdict  |    10 | 0.64 (0.63-0.67) | 0.71             | 0.67 |       0.12 |    12 |     0.0017 | 8.9 (7.3-10.9)   |

- **Cost:** 45% (`clearly_positive`) and 48% (`overall_verdict`) of batch 1.
- **Time:** every batch 10 run was faster than every batch 1 run; batch 1 times vary a lot with proxy load.
- **Quality:** F1 is unchanged within noise. With `clearly_positive` the model accepts about 3 more reviews:
  recall rises a little, precision falls, and the count error improves because batch 1 undercounts.
- One query and one model only.

## Batched `sem_map`: Ecomm Q3 (2026-12-29)

Brand extraction on 200 products (40 most frequent brands, 5 rows each, shuffled), `SemMap` node, `gpt-6-luna`,
empty cache, 3 runs per size, sizes alternating in one session (label `map_batch_interleaved` in
`benchmark/csv/ecomm_q3.csv`). This sample is larger than the 20 rows of the regular benchmark, which already
reaches ARI 1.00. Exact = predicted brand equals `brandName`, ignoring case. Means, ranges in brackets.

| Batch |                 ARI | Exact | Calls | Prompt tok. | Completion tok. | Cost (USD) | Time (s)         |
| ----: | ------------------: | ----: | ----: | ----------: | --------------: | ---------: | ---------------- |
|     1 | 0.993 (0.988-0.995) | 0.993 |   200 |      56,288 |           7,101 |     0.0090 | 31.5 (23.9-38.9) |
|    10 | 0.989 (0.987-0.992) | 0.982 |    20 |      44,788 |           2,236 |     0.0067 | 5.5 (4.5-6.0)    |

The bar was the one used for `sem_filter`: at most 50% of the cost and at most 0.03 lower quality.

- **Cost: bar missed.** Batch 10 costs 75% of batch 1. The product descriptions are most of the prompt, so
  sharing the instruction saves only 20% of the prompt tokens.
- **Quality: bar met.** ARI fell by 0.004 and exact matches by 0.012. Most batch errors are one pattern in every
  run: "UCB" instead of "United Colors of Benetton", which batch 1 always spelled out.
- **Time:** every batch 10 run was faster than every batch 1 run.
- No batch needed a retry or the row-by-row fallback.
- **Not a pure batching effect:** batch 1 picks its reasoning effort by prompt length (`medium` for 127 of the 200
  rows), batches always use `low`. Part of the saved completion tokens and time can come from that.
- One query, short outputs and text only; long outputs and images are not measured.

## Cost-quality Pareto sweep (2026-12-29)

`benchmark/plot/pareto_sweep.py`, raw runs in `benchmark/csv/pareto.csv`, one empty local cache per run,
3 runs per setup (4 for q2a `default`). Quality is the mean, with min-max when it varies. **Cost is tokens at
uncached list price**: the provider caches prompts, so the billed cost of a repeated run is lower and depends
on what ran before (E-comm q3 `terra` batch 10: $0.066 in run 1, $0.013 to $0.014 in runs 2 and 3, same tokens).
The `cost_usd` column of the CSV holds the billed value.

| Query      | Setup              |             Quality | Calls | Cost (USD) | Time (s) |
| ---------- | ------------------ | ------------------: | ----: | ---------: | -------: |
| Movie Q3   | luna b1            | F1 0.65 (0.61-0.67) |   120 |     0.0031 |       15 |
|            | luna b5            | F1 0.72 (0.70-0.75) |    24 |     0.0016 |        4 |
|            | luna b10           |             F1 0.67 |    12 |     0.0014 |        4 |
|            | luna b20           | F1 0.70 (0.70-0.72) |     6 |     0.0013 |        3 |
|            | terra b1           | F1 0.67 (0.60-0.73) |   120 |     0.0178 |       15 |
|            | terra b10          |             F1 0.73 |    12 |     0.0093 |        2 |
|            | sol b1             | F1 0.76 (0.73-0.78) |   120 |     0.0311 |       15 |
|            | sol b10            | F1 0.71 (0.67-0.73) |    12 |     0.0167 |        2 |
| E-comm q3  | luna b1            |           ARI 0.994 |   200 |     0.0091 |       39 |
| (200 rows) | luna b10           |           ARI 0.995 |    20 |     0.0056 |        4 |
|            | terra b10          |           ARI 1.000 |    20 |     0.0548 |        4 |
|            | sol b10            |           ARI 1.000 |    20 |     0.1095 |        3 |
| MMQA q2a   | default (top_k 10) |             F1 1.00 |   108 |     0.0068 |       30 |
|            | top_k 5            |             F1 1.00 |    32 |     0.0021 |       21 |
|            | top_k 20           | F1 0.92 (0.75-1.00) |   181 |     0.0114 |       42 |
|            | no SigLIP          |             F1 1.00 |   299 |     0.0187 |       48 |
|            | no verify          | F1 0.94 (0.91-1.00) |   105 |     0.0066 |       20 |
|            | nested, no SigLIP  | F1 0.29 (0.24-0.40) |   600 |     0.0315 |       61 |
|            | terra              |             F1 1.00 |    75 |     0.0294 |       14 |
| MMQA q7    | default (top_k 10) |             F1 1.00 |   112 |     0.0129 |       23 |
|            | top_k 5            |             F1 1.00 |    84 |     0.0103 |       23 |
|            | top_k 20           |             F1 1.00 |   160 |     0.0197 |       32 |
|            | no SigLIP          |             F1 1.00 |   162 |     0.0197 |       31 |
|            | no verify          | F1 0.94 (0.83-1.00) |   110 |     0.0143 |       25 |
|            | terra              |             F1 1.00 |    88 |     0.0695 |       21 |

- **Ablation on q2a:** `image_caption` instead of `nested` raises F1 from 0.29 to 1.00 at 60% of the cost;
  SigLIP then cuts the cost to about a third (top_k 10) or a ninth (top_k 5). On q7 SigLIP saves 35% and 48%.
- **Stronger models:** `terra` and `sol` add little quality for 5 to 24 times the cost.
- **Limits:** 3 runs, and the Movie Q3 ranges overlap. Movie Q3 is plotted by F1 although SemBench scores this
  count by relative error. Both joins were also used to tune the prompts and `top_k`, so `top_k` 5 is not shown
  to generalise. q2a has 5 gold pairs. No stronger model was run on the `nested` join. `seconds` of a few runs
  around 10:46-10:48 are inflated because two sweeps ran at once.

## Join settings grid: no single setting fits every join (2026-12-29)

The grid measures many settings on each join. Its purpose is to choose settings **per join**, not to find one for all.

`benchmark/join_grid.py`, raw rows in `benchmark/csv/join_grid.csv`. `gpt-6-luna`, **1 run per setting**. Three joins
are built from E-commerce product images (seed 0, images drawn without looking at the matches); q2a and q7 are the
handout queries. Cost is tokens at uncached list price. No times: the settings share cached answers.

| Join         | Condition                          | Labels x images | Gold pairs |
| ------------ | ---------------------------------- | --------------- | ---------: |
| color        | main color is {color}              | 8 x 100         |        100 |
| product type | product of the type {product_type} | 20 x 40         |         40 |
| not color    | main color is **not** {color}      | 4 x 100         |        366 |
| q2a          | logo of the racetrack              | full query      |          5 |
| q7           | logo of the airline                | full query      |          5 |

F1 per setting (cost is the sum over the joins that ran):

| Strategy        | `top_k` | Verify | color | product type | not color |  q2a |      q7 | Mean F1 | Cost (USD) |
| --------------- | ------: | ------ | ----: | -----------: | --------: | ---: | ------: | ------: | ---------: |
| `nested`        |      10 | -      |  0.64 |         0.68 |      0.46 | 0.31 | not run |       - |      0.147 |
| `image_caption` |       5 | off    |  0.12 |         0.21 |      0.00 | 0.91 |    1.00 |    0.45 |      0.043 |
| `image_caption` |       5 | on     |  0.21 |         0.42 |      0.00 | 1.00 |    1.00 |    0.53 |      0.060 |
| `image_caption` |      10 | off    |  0.16 |         0.24 |      0.02 | 0.91 |    1.00 |    0.46 |      0.064 |
| `image_caption` |      10 | on     |  0.36 |         0.47 |      0.02 | 1.00 |    1.00 |    0.57 |      0.091 |
| `image_caption` |      20 | off    |  0.19 |         0.25 |      0.03 | 0.91 |    1.00 |    0.47 |      0.084 |
| `image_caption` |      20 | on     |  0.51 |         0.49 |      0.03 | 1.00 |    1.00 |    0.61 |      0.123 |
| `image_caption` |     off | off    |  0.20 |         0.25 |      0.05 | 0.91 |    1.00 |    0.48 |      0.118 |
| `image_caption` |     off | on     |  0.65 |         0.49 |      0.05 | 1.00 |    1.00 |    0.64 |      0.171 |
| `classify`      |       5 | off    |  0.52 |         0.76 |      0.28 | 0.57 |    0.62 |    0.55 |      0.038 |
| `classify`      |       5 | on     |  0.52 |         0.81 |      0.28 | 0.57 |    0.71 |    0.58 |      0.053 |
| `classify`      |      10 | off    |  0.69 |         0.79 |      0.46 | 0.17 |    0.53 |    0.53 |      0.057 |
| `classify`      |      10 | on     |  0.68 |         0.84 |      0.46 | 0.24 |    0.71 |    0.59 |      0.081 |
| `classify`      |      20 | off    |  0.81 |         0.80 |      0.65 | 0.15 |    0.53 |    0.59 |      0.076 |
| `classify`      |      20 | on     |  0.81 |         0.85 |      0.65 | 0.21 |    0.71 |    0.65 |      0.110 |
| `classify`      |     off | off    |  0.91 |         0.80 |      0.99 | 0.13 |    0.48 |    0.66 |      0.093 |
| `classify`      |     off | on     |  0.92 |         0.85 |      0.99 | 0.18 |    0.67 |    0.72 |      0.150 |

- `AUTO` (`image_caption`, `top_k` 10, verify) has mean F1 0.57; it is perfect on the two logo joins and poor on the rest.
- `classify` without SigLIP is best on the three attribute joins and poor on q2a.
- For `classify`, a larger `top_k` helps the attribute joins but hurts q2a: more images bring more false pairs.
- With `classify` and SigLIP off, verify helps q7 (0.48 to 0.67), product type and q2a, and changes little on color and
  "not color" at 1.8 and 3.9 times the cost. With `image_caption` it also helps color (0.20 to 0.65, SigLIP off).

Conclusions, limits and next steps: [join-optimization.md](../../docs/join-optimization.md).

### Ways to choose the setting, per join

Each cell is precision / recall / F1. `AUTO` is `image_caption`, `top_k` 10, verify. The best fixed setting is `classify`,
SigLIP off, verify. The one-line rule takes `image_caption` with `top_k` 5 for proper names (q2a, q7) and the best fixed
setting for the others; it was written after seeing the grid. The oracle picks per join, using gold.

| Join                    | `AUTO`             | Best fixed setting | One-line rule      | Oracle             |
| ----------------------- | ------------------ | ------------------ | ------------------ | ------------------ |
| color                   | 0.85 / 0.23 / 0.36 | 0.90 / 0.93 / 0.92 | 0.90 / 0.93 / 0.92 | 0.90 / 0.93 / 0.92 |
| product type            | 0.70 / 0.35 / 0.47 | 0.83 / 0.88 / 0.85 | 0.83 / 0.88 / 0.85 | 0.83 / 0.88 / 0.85 |
| not color               | 1.00 / 0.01 / 0.02 | 0.99 / 0.99 / 0.99 | 0.99 / 0.99 / 0.99 | 0.99 / 0.99 / 0.99 |
| q2a                     | 1.00 / 1.00 / 1.00 | 0.12 / 0.40 / 0.18 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| q7                      | 1.00 / 1.00 / 1.00 | 0.50 / 1.00 / 0.67 | 1.00 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 |
| **Mean F1**             | **0.57**           | **0.72**           | **0.95**           | **0.95**           |
| **Cost, 5 joins (USD)** | 0.091              | 0.150              | 0.104              | 0.064              |

### LLM selector: first trial (2026-12-29)

`benchmark/join_selector.py --prompt v1`, `gpt-6-luna`, effort `high`, one request per join, 5 repeats with different random samples
(5 labels, 5 images). The model never sees the true pairs. F1 and join cost are looked up in the grid; no join ran again.
Raw rows with the reasons: `benchmark/csv/join_selector.csv`.

| How the setting is chosen    | color | product type | not color |  q2a |   q7 |  Mean F1 |                      Cost, 5 joins (USD) |
| ---------------------------- | ----: | -----------: | --------: | ---: | ---: | -------: | ---------------------------------------: |
| `AUTO`                       |  0.36 |         0.47 |      0.02 | 1.00 | 1.00 |     0.57 |                                    0.091 |
| Best fixed setting           |  0.92 |         0.85 |      0.99 | 0.18 | 0.67 |     0.72 |                                    0.150 |
| **LLM selector** (mean of 5) |  0.91 |         0.83 |      0.99 | 0.18 | 0.73 | **0.73** | **0.118** (0.004 of it for the selector) |
| One-line rule                |  0.92 |         0.85 |      0.99 | 1.00 | 1.00 |     0.95 |                                    0.104 |
| Oracle                       |  0.92 |         0.85 |      0.99 | 1.00 | 1.00 |     0.95 |                                    0.064 |

What it chose:

| Join         | Setting                               |  Times | Precision | Recall |   F1 | Join cost (USD) |
| ------------ | ------------------------------------- | -----: | --------: | -----: | ---: | --------------: |
| color        | `classify`, SigLIP off, no verify     | 2 of 5 |      0.89 |   0.94 | 0.91 |          0.0138 |
| color        | `classify`, SigLIP off, verify        | 3 of 5 |      0.90 |   0.93 | 0.92 |          0.0246 |
| product type | `classify`, `top_k` 5, verify         | 2 of 5 |      0.84 |   0.78 | 0.81 |          0.0106 |
| product type | `classify`, SigLIP off, verify        | 3 of 5 |      0.83 |   0.88 | 0.85 |          0.0120 |
| not color    | `classify`, SigLIP off, no verify     | 3 of 5 |      0.99 |   0.99 | 0.99 |          0.0136 |
| not color    | `classify`, SigLIP off, verify        | 2 of 5 |      0.99 |   0.99 | 0.99 |          0.0535 |
| q2a          | `classify`, SigLIP off, verify        | 5 of 5 |      0.12 |   0.40 | 0.18 |          0.0119 |
| q7           | `classify`, SigLIP off, verify        | 4 of 5 |      0.50 |   1.00 | 0.67 |          0.0484 |
| q7           | `image_caption`, `top_k` 5, no verify | 1 of 5 |      1.00 |   1.00 | 1.00 |          0.0117 |

- **It does not beat the one-line rule**: lower F1 and higher cost. It is close to the best fixed setting (0.73 against
  0.72 is within noise), 21% cheaper, mostly because it sometimes skips verify.
- **It chose `classify` in 24 of 25 answers**, also for the logos. Its reason there: logos may be symbols without the
  name, so a caption could miss them. On these joins that is wrong: captions name the brand, while `classify` finds
  only 2 of the 5 pairs of q2a.
- **It avoids `top_k`** (22 of 25 answers switch SigLIP off) "to protect recall", even on q7, where it estimates one match
  per label.
- It handles negation: on "not color" it expects many matches per label, never uses `top_k`, and skips verify in 3 of 5.
- Limits: one model, one prompt, five joins. The prompt lists the weaknesses of `image_caption` in general words, which
  may push the model to `classify`; this was not tested. The answers above must not be used to tune the prompt and then
  be reported on the same five joins.

### LLM selector: prompt v2 (2026-12-29)

Same setup as the first trial (`gpt-6-luna`, effort `high`, 5 samples per join), run with `--prompt v2`. The prompt asks
for the kind of label (name or attribute) first. **It was written after seeing the results on these five joins and states
the one-line rule in words, so this is not evidence that the selector generalises.**

| How the setting is chosen                       | color | product type | not color |  q2a |   q7 |  Mean F1 |                      Cost, 5 joins (USD) |
| ----------------------------------------------- | ----: | -----------: | --------: | ---: | ---: | -------: | ---------------------------------------: |
| LLM selector, v1                                |  0.91 |         0.83 |      0.99 | 0.18 | 0.73 |     0.73 |                                    0.118 |
| **LLM selector, v2**                            |  0.92 |         0.80 |      0.99 | 0.91 | 1.00 | **0.92** | **0.063** (0.004 of it for the selector) |
| One-line rule                                   |  0.92 |         0.85 |      0.99 | 1.00 | 1.00 |     0.95 |                                    0.104 |
| Rule, and no verify if the condition is negated |  0.92 |         0.85 |      0.99 | 1.00 | 1.00 |     0.95 |                                    0.065 |
| Oracle                                          |  0.92 |         0.85 |      0.99 | 1.00 | 1.00 |     0.95 |                                    0.064 |

Both rules were written after seeing the grid.

| Join         | Setting chosen by v2                  |  Times | Precision | Recall |   F1 | Join cost (USD) |
| ------------ | ------------------------------------- | -----: | --------: | -----: | ---: | --------------: |
| color        | `classify`, SigLIP off, no verify     | 1 of 5 |      0.89 |   0.94 | 0.91 |          0.0138 |
| color        | `classify`, SigLIP off, verify        | 4 of 5 |      0.90 |   0.93 | 0.92 |          0.0246 |
| product type | `classify`, `top_k` 5, no verify      | 2 of 5 |      0.74 |   0.78 | 0.76 |          0.0066 |
| product type | `classify`, `top_k` 5, verify         | 1 of 5 |      0.84 |   0.78 | 0.81 |          0.0106 |
| product type | `classify`, SigLIP off, verify        | 2 of 5 |      0.83 |   0.88 | 0.85 |          0.0120 |
| not color    | `classify`, SigLIP off, no verify     | 5 of 5 |      0.99 |   0.99 | 0.99 |          0.0136 |
| q2a          | `image_caption`, `top_k` 5, no verify | 5 of 5 |      0.83 |   1.00 | 0.91 |          0.0023 |
| q7           | `image_caption`, `top_k` 5, no verify | 2 of 5 |      1.00 |   1.00 | 1.00 |          0.0117 |
| q7           | `image_caption`, `top_k` 5, verify    | 3 of 5 |      1.00 |   1.00 | 1.00 |          0.0119 |

- **The strategy is right in 25 of 25 answers** (v1: 16), and so is the kind of label.
- **Against the one-line rule: 39% cheaper, F1 0.03 lower.** Almost all of the saving is one decision, no verify on
  "not color". A rule with that one addition costs the same as v2 and has the higher F1, so on these joins an LLM is not
  needed.
- **It skips verify where verify is nearly free.** On q2a all 5 answers skip it to save 0.0002 USD; this costs precision
  (0.83 instead of 1.00). Verify asks once per pair found: 6 pairs on q2a, 366 on "not color" (0.040 USD).
- **It uses `top_k` 5 on product type in 3 of 5 answers.** This loses recall (0.78 instead of 0.88).
- Next idea: do not let the model guess verify. The number of pairs is known after the first pass, so the engine can
  decide then, from the real cost. Not tested.

### Unseen joins: the LLM selector loses to a fixed setting (2026-12-29)

`benchmark/join_unseen.py`: four joins not used to write prompt v2 (`watch_brand`, `backpack_brand`: names;
`rare_type`, `category`: attributes), 80 images each, 3 runs with separate caches, `gpt-6-luna`. Prompt v2 was frozen
before the runs. The selector's row is the mean over 5 answers per join, each scored by the 3-run mean of its setting,
and includes its own cost. Raw rows: `benchmark/csv/join_unseen.csv`, `benchmark/csv/join_selector.csv`.

| How the setting is chosen      | watch brand | backpack brand | rare type | category |  Mean F1 | Cost, 4 joins (USD) |
| ------------------------------ | ----------: | -------------: | --------: | -------: | -------: | ------------------: |
| **LLM selector, v2**           |        0.59 |           0.86 |      0.83 |     0.95 | **0.81** |           **0.067** |
| `AUTO`                         |        0.89 |           0.76 |      0.57 |     0.40 |     0.65 |               0.074 |
| `classify`, SigLIP off, verify |        0.89 |           0.92 |      0.82 |     0.94 |     0.90 |               0.069 |
| One-line rule                  |        0.82 |           0.51 |      0.82 |     0.94 |     0.77 |               0.061 |
| Rule without SigLIP for names  |        0.86 |           0.92 |      0.82 |     0.94 |     0.89 |               0.090 |
| Oracle                         |        0.90 |           0.92 |      0.86 |     0.94 |     0.91 |               0.039 |

- **The selector is not better than a fixed setting**: `classify`, SigLIP off, verify has a higher F1 (0.90 against 0.81)
  at about the same cost. By the rule of the plan, the selector is not connected to `AUTO`.
- **Verify was skipped where it matters.** On `watch_brand`, 4 of 5 answers took `image_caption` without verify
  (precision 0.38 to 0.44).
- **"Proper name, so `image_caption`" was wrong advice.** `classify` is as good or better on both brand joins. The advice
  came from the two logo joins.
- **The one-line rule fails on `backpack_brand`** (0.51): `top_k` 5 drops pairs when a brand has many images. The selector
  estimated more matches per brand and chose a larger `top_k` or none.
- Over these 96 comparisons, verify lowered F1 in 2 (at most by 0.024) and raised it by more than 0.05 in 35.
- F1 differs between runs by 0.02 (median over settings), at most 0.13. All four joins use the same product data.

### All 84 results

Sorted by F1, then cost. `nested` has no verify step. Checked on 2026-12-29: a replay from the API cache with the network
blocked gave the same 84 rows. This shows that the scoring is reproducible, not how much a new run would vary.

**color** (100 gold pairs)

| Strategy        | `top_k` | Verify | Returned | Precision | Recall |    F1 | Calls | Cost (USD) |
| --------------- | ------: | ------ | -------: | --------: | -----: | ----: | ----: | ---------: |
| `classify`      |     off | on     |      103 |     0.903 |  0.930 | 0.916 |   206 |     0.0246 |
| `classify`      |     off | off    |      106 |     0.887 |  0.940 | 0.913 |   100 |     0.0138 |
| `classify`      |      20 | off    |       82 |     0.902 |  0.740 | 0.813 |    78 |     0.0107 |
| `classify`      |      20 | on     |       80 |     0.912 |  0.730 | 0.811 |   160 |     0.0190 |
| `classify`      |      10 | off    |       60 |     0.917 |  0.550 | 0.688 |    58 |     0.0079 |
| `classify`      |      10 | on     |       59 |     0.915 |  0.540 | 0.679 |   118 |     0.0140 |
| `image_caption` |     off | on     |       62 |     0.855 |  0.530 | 0.654 |   924 |     0.0726 |
| `nested`        |      10 | -      |       70 |     0.771 |  0.540 | 0.635 |   464 |     0.0479 |
| `classify`      |       5 | off    |       38 |     0.947 |  0.360 | 0.522 |    37 |     0.0050 |
| `classify`      |       5 | on     |       38 |     0.947 |  0.360 | 0.522 |    75 |     0.0088 |
| `image_caption` |      20 | on     |       41 |     0.878 |  0.360 | 0.511 |   623 |     0.0491 |
| `image_caption` |      10 | on     |       27 |     0.852 |  0.230 | 0.362 |   402 |     0.0323 |
| `image_caption` |       5 | on     |       14 |     0.857 |  0.120 | 0.210 |   221 |     0.0177 |
| `image_caption` |     off | off    |      429 |     0.126 |  0.540 | 0.204 |   495 |     0.0286 |
| `image_caption` |      20 | off    |      288 |     0.125 |  0.360 | 0.186 |   335 |     0.0198 |
| `image_caption` |      10 | off    |      184 |     0.125 |  0.230 | 0.162 |   218 |     0.0136 |
| `image_caption` |       5 | off    |       96 |     0.125 |  0.120 | 0.122 |   125 |     0.0080 |

**product type** (40 gold pairs)

| Strategy        | `top_k` | Verify | Returned | Precision | Recall |    F1 | Calls | Cost (USD) |
| --------------- | ------: | ------ | -------: | --------: | -----: | ----: | ----: | ---------: |
| `classify`      |      20 | on     |       42 |     0.833 |  0.875 | 0.854 |    87 |     0.0120 |
| `classify`      |     off | on     |       42 |     0.833 |  0.875 | 0.854 |    87 |     0.0120 |
| `classify`      |      10 | on     |       41 |     0.829 |  0.850 | 0.840 |    85 |     0.0117 |
| `classify`      |       5 | on     |       37 |     0.838 |  0.775 | 0.805 |    77 |     0.0106 |
| `classify`      |      20 | off    |       47 |     0.745 |  0.875 | 0.805 |    40 |     0.0075 |
| `classify`      |     off | off    |       47 |     0.745 |  0.875 | 0.805 |    40 |     0.0075 |
| `classify`      |      10 | off    |       46 |     0.739 |  0.850 | 0.791 |    39 |     0.0073 |
| `classify`      |       5 | off    |       42 |     0.738 |  0.775 | 0.756 |    35 |     0.0066 |
| `nested`        |      10 | -      |       69 |     0.536 |  0.925 | 0.679 |   780 |     0.0756 |
| `image_caption` |      20 | on     |       21 |     0.714 |  0.375 | 0.492 |   442 |     0.0275 |
| `image_caption` |     off | on     |       21 |     0.714 |  0.375 | 0.492 |   442 |     0.0275 |
| `image_caption` |      10 | on     |       20 |     0.700 |  0.350 | 0.467 |   439 |     0.0271 |
| `image_caption` |       5 | on     |       17 |     0.706 |  0.300 | 0.421 |   370 |     0.0237 |
| `image_caption` |      20 | off    |       81 |     0.185 |  0.375 | 0.248 |   361 |     0.0196 |
| `image_caption` |     off | off    |       81 |     0.185 |  0.375 | 0.248 |   361 |     0.0196 |
| `image_caption` |      10 | off    |       79 |     0.177 |  0.350 | 0.235 |   360 |     0.0195 |
| `image_caption` |       5 | off    |       74 |     0.162 |  0.300 | 0.210 |   296 |     0.0165 |

**not color** (366 gold pairs)

| Strategy        | `top_k` | Verify | Returned | Precision | Recall |    F1 | Calls | Cost (USD) |
| --------------- | ------: | ------ | -------: | --------: | -----: | ----: | ----: | ---------: |
| `classify`      |     off | on     |      364 |     0.995 |  0.989 | 0.992 |   466 |     0.0535 |
| `classify`      |     off | off    |      366 |     0.989 |  0.989 | 0.989 |   100 |     0.0136 |
| `classify`      |      20 | on     |      179 |     0.994 |  0.486 | 0.653 |   234 |     0.0272 |
| `classify`      |      20 | off    |      181 |     0.983 |  0.486 | 0.651 |    53 |     0.0073 |
| `nested`        |      10 | -      |      110 |     0.991 |  0.298 | 0.458 |   136 |     0.0150 |
| `classify`      |      10 | on     |      110 |     0.991 |  0.298 | 0.458 |   145 |     0.0169 |
| `classify`      |      10 | off    |      111 |     0.982 |  0.298 | 0.457 |    34 |     0.0047 |
| `classify`      |       5 | off    |       60 |     0.983 |  0.161 | 0.277 |    19 |     0.0026 |
| `classify`      |       5 | on     |       60 |     0.983 |  0.161 | 0.277 |    79 |     0.0091 |
| `image_caption` |     off | off    |        9 |     1.000 |  0.025 | 0.048 |   311 |     0.0285 |
| `image_caption` |     off | on     |        9 |     1.000 |  0.025 | 0.048 |   320 |     0.0295 |
| `image_caption` |      20 | off    |        5 |     1.000 |  0.014 | 0.027 |   154 |     0.0136 |
| `image_caption` |      20 | on     |        5 |     1.000 |  0.014 | 0.027 |   159 |     0.0141 |
| `image_caption` |      10 | off    |        3 |     1.000 |  0.008 | 0.016 |    97 |     0.0084 |
| `image_caption` |      10 | on     |        3 |     1.000 |  0.008 | 0.016 |   100 |     0.0087 |
| `image_caption` |       5 | off    |        0 |     0.000 |  0.000 | 0.000 |    53 |     0.0047 |
| `image_caption` |       5 | on     |        0 |     0.000 |  0.000 | 0.000 |    53 |     0.0047 |

**q2a** (5 gold pairs)

| Strategy        | `top_k` | Verify | Returned | Precision | Recall |    F1 | Calls | Cost (USD) |
| --------------- | ------: | ------ | -------: | --------: | -----: | ----: | ----: | ---------: |
| `image_caption` |       5 | on     |        5 |     1.000 |  1.000 | 1.000 |    39 |     0.0025 |
| `image_caption` |      10 | on     |        5 |     1.000 |  1.000 | 1.000 |   104 |     0.0064 |
| `image_caption` |      20 | on     |        5 |     1.000 |  1.000 | 1.000 |   172 |     0.0106 |
| `image_caption` |     off | on     |        5 |     1.000 |  1.000 | 1.000 |   313 |     0.0194 |
| `image_caption` |       5 | off    |        6 |     0.833 |  1.000 | 0.909 |    36 |     0.0023 |
| `image_caption` |      10 | off    |        6 |     0.833 |  1.000 | 0.909 |   101 |     0.0061 |
| `image_caption` |      20 | off    |        6 |     0.833 |  1.000 | 0.909 |   169 |     0.0104 |
| `image_caption` |     off | off    |        6 |     0.833 |  1.000 | 0.909 |   310 |     0.0192 |
| `classify`      |       5 | off    |        2 |     1.000 |  0.400 | 0.571 |    12 |     0.0012 |
| `classify`      |       5 | on     |        2 |     1.000 |  0.400 | 0.571 |    13 |     0.0012 |
| `nested`        |      10 | -      |       27 |     0.185 |  1.000 | 0.312 |   174 |     0.0086 |
| `classify`      |      10 | on     |       12 |     0.167 |  0.400 | 0.235 |    36 |     0.0048 |
| `classify`      |      20 | on     |       14 |     0.143 |  0.400 | 0.210 |    57 |     0.0068 |
| `classify`      |     off | on     |       17 |     0.118 |  0.400 | 0.182 |   110 |     0.0119 |
| `classify`      |      10 | off    |       19 |     0.105 |  0.400 | 0.167 |    29 |     0.0042 |
| `classify`      |      20 | off    |       21 |     0.095 |  0.400 | 0.154 |    49 |     0.0062 |
| `classify`      |     off | off    |       26 |     0.077 |  0.400 | 0.129 |   100 |     0.0110 |

**q7** (5 gold pairs)

| Strategy        | `top_k` | Verify | Returned | Precision | Recall |    F1 | Calls | Cost (USD) |
| --------------- | ------: | ------ | -------: | --------: | -----: | ----: | ----: | ---------: |
| `image_caption` |       5 | off    |        5 |     1.000 |  1.000 | 1.000 |    88 |     0.0117 |
| `image_caption` |       5 | on     |        5 |     1.000 |  1.000 | 1.000 |    93 |     0.0119 |
| `image_caption` |      10 | off    |        5 |     1.000 |  1.000 | 1.000 |   126 |     0.0165 |
| `image_caption` |      10 | on     |        5 |     1.000 |  1.000 | 1.000 |   131 |     0.0167 |
| `image_caption` |      20 | off    |        5 |     1.000 |  1.000 | 1.000 |   166 |     0.0211 |
| `image_caption` |      20 | on     |        5 |     1.000 |  1.000 | 1.000 |   171 |     0.0213 |
| `image_caption` |     off | off    |        5 |     1.000 |  1.000 | 1.000 |   174 |     0.0222 |
| `image_caption` |     off | on     |        5 |     1.000 |  1.000 | 1.000 |   179 |     0.0224 |
| `classify`      |       5 | on     |        9 |     0.556 |  1.000 | 0.714 |   107 |     0.0235 |
| `classify`      |      10 | on     |        9 |     0.556 |  1.000 | 0.714 |   150 |     0.0338 |
| `classify`      |      20 | on     |        9 |     0.556 |  1.000 | 0.714 |   206 |     0.0454 |
| `classify`      |     off | on     |       10 |     0.500 |  1.000 | 0.667 |   216 |     0.0484 |
| `classify`      |       5 | off    |       11 |     0.455 |  1.000 | 0.625 |    96 |     0.0229 |
| `classify`      |      10 | off    |       14 |     0.357 |  1.000 | 0.526 |   136 |     0.0328 |
| `classify`      |      20 | off    |       14 |     0.357 |  1.000 | 0.526 |   192 |     0.0444 |
| `classify`      |     off | off    |       16 |     0.312 |  1.000 | 0.476 |   200 |     0.0473 |

## `classify` against `nested` with SigLIP `top_k` 5 (2026-12-29)

One-off script, `gpt-6-luna`, empty cache, verify on. The CSV is no longer in the repository; numbers are from the
run log. `classify` is the mean of 3 runs, `nested` is **1 run**. Cost is the billed value. E-comm q8 is a reduced
version: 50 products with long descriptions, matched by product name only.

| Query           | Strategy   | Precision | Recall |   F1 | Calls | Cost (USD) | Time (s) |
| --------------- | ---------- | --------: | -----: | ---: | ----: | ---------: | -------: |
| q2a             | `classify` |      1.00 |   0.40 | 0.57 |    13 |     0.0012 |        9 |
| q2a             | `nested`   |      1.00 |   1.00 | 1.00 |    72 |     0.0033 |       12 |
| q7              | `classify` |      0.76 |   1.00 | 0.86 |   105 |      0.023 |       29 |
| q7              | `nested`   |      0.19 |   1.00 | 0.32 | 3,936 |      0.190 |      346 |
| q8, 50 products | `classify` |      0.79 |   0.82 | 0.81 |   101 |      0.028 |       32 |
| q8, 50 products | `nested`   |      0.39 |   0.96 | 0.55 | 2,450 |      0.258 |      542 |

- `nested` on q2a had F1 1.00 here (`top_k` 5) but 0.31 in the grid above (`top_k` 10), 1 run each: more images, or
  run-to-run noise. Not separated.
- SigLIP keeps **images**, not pairs: an image close to one label is still asked about every label. On q8 it dropped
  1 of 50 images. Keeping (label, image) pairs would leave at most 250 of the 2,450 calls [estimate, recall not measured].

## Verify by rule instead of by the model (2026-12-30)

Branch `selector-verify-rule`: the selector chooses strategy and `top_k`; verify runs after `image_caption` only.
Recomputed from the cached choices of prompt v2 and the measured settings; no new API requests. Cost and calls are sums
over the joins and include the selector.

| Setting                         | F1, E-Commerce (4) | F1, grid (5) | F1, mean of 9 |   USD | Calls |
| ------------------------------- | -----------------: | -----------: | ------------: | ----: | ----: |
| **Selector + verify rule**      |           **0.87** |     **0.94** |      **0.91** | 0.124 |  1256 |
| Selector (model chooses verify) |               0.81 |         0.92 |          0.87 | 0.130 |  1321 |
| fixed `classify` + verify       |               0.90 |         0.72 |          0.80 | 0.219 |  1637 |
| `AUTO` (`main`)                 |               0.65 |         0.57 |          0.61 | 0.165 |  2356 |

The rule was written after seeing the results of all 9 joins, so none of them is unseen for it. It still needs a test on
new joins with the setting frozen.

## Statistics in the selector request (prompt v3, 2026-12-30)

The request now holds statistics of all rows (table sizes and column types, label count and lengths, image count; with a
local model also the images kept at `top_k` 5, 10 and 20, the mean best-to-median similarity gap and percentiles of each
image's best similarity), 5 random labels and 2 random images. v2 sent the two row counts, 5 labels and 5 images.
45 selector requests per variant were new (135 in total; `selector-verify-rule` reuses those of `llm-optimizer`). Join
results are looked up in the measured CSVs; no join was rerun. USD and calls are sums over the 9 joins and include the
selector. One selector request costs 0.000618 USD (0.000809 before).

| Branch                 | Prompt | F1, unseen (4) | F1, grid (5) | F1, mean of 9 |   USD | Calls | Verify on, of 45 |
| ---------------------- | ------ | -------------: | -----------: | ------------: | ----: | ----: | ---------------: |
| `llm-optimizer`        | before |          0.809 |        0.924 |         0.873 | 0.130 |  1321 |               18 |
| `llm-optimizer`        | after  |          0.880 |        0.950 |         0.919 | 0.143 |  1403 |               36 |
| `selector-verify-rule` | before |          0.870 |        0.935 |         0.907 | 0.124 |  1256 |               19 |
| `selector-verify-rule` | after  |          0.873 |        0.940 |         0.910 | 0.116 |  1138 |               16 |
| `pure-optimizer`       | before |          0.799 |        0.923 |         0.868 | 0.142 |  1557 |                0 |
| `pure-optimizer`       | after  |          0.789 |        0.923 |         0.863 | 0.140 |  1543 |                0 |
| `pure-optimizer-clip`  | before |          0.796 |        0.918 |         0.864 | 0.110 |  1144 |                0 |
| `pure-optimizer-clip`  | after  |          0.813 |        0.923 |         0.874 | 0.107 |  1027 |                0 |

- In `llm-optimizer` most of the gain goes with the model turning verify on more often (18 to
  36 of 45). `selector-verify-rule` uses the same answers with verify fixed by rule and moves only from
  0.907 to 0.910.
- Two things changed at once (statistics added, 3 images removed), so their effects cannot be separated.
- All 9 joins had been seen before v3 was written, so none of them is unseen for it.
