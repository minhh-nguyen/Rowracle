# Benchmark results (current)

Measured 2026-12-27 on commit `e963191` with the real API: **3 runs per query**, model `gpt-6-luna`,
temperature 1, `max_tokens` 1024, 20 concurrent requests. Older phases are in [history.md](history.md).

**Method.** Each query ran in its own process with a new, empty API cache, so every request was sent.
Queries ran one after another. `time` covers `run_plan` only (not data loading). Cost is computed from the
`usage` of the responses. Server-side prompt caching, if any, is not controlled.

## Summary (mean of 3 runs)

| Query       | Data                          | Quality                                  | Calls | Cost (USD) | Time (s) |
| ----------- | ----------------------------- | ---------------------------------------- | ----: | ---------: | -------: |
| movie_q1    | first 20 reviews              | P 1.00, R 1.00                           |    20 |    0.00058 |      8.3 |
| movie_q3    | 120 `taken_3` reviews         | relative error 0.50 (7 of 14)            |   120 |    0.00303 |     65.2 |
| ecomm_q1    | 20-row sample                 | P 1.00, R 1.00, F1 1.00                  |    20 |    0.00068 |     15.3 |
| ecomm_q3    | 20-row sample                 | ARI 1.00                                 |    20 |    0.00094 |      8.3 |
| mmqa_q1     | full (1 row after the filter) | P 1.00, R 1.00                           |     1 |    0.00002 |      7.2 |
| mmqa_q2a    | 100 images                    | P 0.50, R 1.00                           |   100 |    0.00945 |     59.7 |
| mmqa_q7     | 100 rows, 100 images          | P 0.94, R 1.00                           |   200 |    0.02035 |    131.5 |
| animals_q1  | 200 images                    | rel. error 0.21; P 0.79, R 0.73, F1 0.75 |   200 |    0.01579 |    160.7 |
| animals_q10 | 200 images                    | P 0.00, R 0.00 (wrong station)           |   200 |    0.01576 |    161.2 |

One full pass over the 9 queries costs about **$0.067**.

## Every run

| Query       | Run | Result                           | Time (s) | Calls | Prompt tok. | Completion tok. | Cost (USD) |
| ----------- | --: | -------------------------------- | -------: | ----: | ----------: | --------------: | ---------: |
| movie_q1    |   1 | P 1.00, R 1.00                   |      8.8 |    20 |       1,961 |             742 |   0.000567 |
| movie_q1    |   2 | P 1.00, R 1.00                   |      7.4 |    20 |       1,961 |             741 |   0.000567 |
| movie_q1    |   3 | P 1.00, R 1.00                   |      8.8 |    20 |       1,961 |             803 |   0.000598 |
| movie_q3    |   1 | 7 of 14, rel. error 0.50         |     46.3 |   120 |      11,119 |           3,625 |   0.002924 |
| movie_q3    |   2 | 7 of 14, rel. error 0.50         |     80.7 |   120 |      11,119 |           3,984 |   0.003104 |
| movie_q3    |   3 | 7 of 14, rel. error 0.50         |     68.6 |   120 |      11,119 |           3,903 |   0.003063 |
| ecomm_q1    |   1 | F1 1.00                          |      6.7 |    20 |       5,624 |             250 |   0.000687 |
| ecomm_q1    |   2 | F1 1.00                          |     21.7 |    20 |       5,624 |             274 |   0.000699 |
| ecomm_q1    |   3 | F1 1.00                          |     17.6 |    20 |       5,624 |             198 |   0.000661 |
| ecomm_q3    |   1 | ARI 1.00                         |     10.3 |    20 |       6,226 |             701 |   0.000973 |
| ecomm_q3    |   2 | ARI 1.00                         |      7.5 |    20 |       6,226 |             622 |   0.000934 |
| ecomm_q3    |   3 | ARI 1.00                         |      7.1 |    20 |       6,226 |             593 |   0.000919 |
| mmqa_q1     |   1 | P 1.00, R 1.00                   |      5.3 |     1 |         154 |              10 |   0.000020 |
| mmqa_q1     |   2 | P 1.00, R 1.00                   |      6.2 |     1 |         154 |              10 |   0.000020 |
| mmqa_q1     |   3 | P 1.00, R 1.00                   |     10.0 |     1 |         154 |              21 |   0.000026 |
| mmqa_q2a    |   1 | P 0.50, R 1.00                   |     47.3 |   100 |      40,865 |          10,691 |   0.009432 |
| mmqa_q2a    |   2 | P 0.50, R 1.00                   |     65.7 |   100 |      40,865 |          11,066 |   0.009620 |
| mmqa_q2a    |   3 | P 0.50, R 1.00                   |     66.0 |   100 |      40,865 |          10,443 |   0.009308 |
| mmqa_q7     |   1 | P 0.83, R 1.00                   |     95.8 |   200 |      55,472 |          26,152 |   0.018623 |
| mmqa_q7     |   2 | P 1.00, R 1.00                   |    160.7 |   200 |      58,172 |          30,733 |   0.021236 |
| mmqa_q7     |   3 | P 1.00, R 1.00                   |    137.9 |   200 |      57,772 |          30,712 |   0.021185 |
| animals_q1  |   1 | count 8 of 11; 8 TP, 0 FP, 3 FN  |    167.7 |   200 |     133,488 |           4,364 |   0.015531 |
| animals_q1  |   2 | count 10 of 11; 8 TP, 2 FP, 3 FN |    150.9 |   200 |     133,488 |           5,078 |   0.015888 |
| animals_q1  |   3 | count 14 of 11; 8 TP, 6 FP, 3 FN |    163.5 |   200 |     133,488 |           5,202 |   0.015950 |
| animals_q10 |   1 | `Mombasa/Station_B`              |    157.6 |   200 |     133,488 |           4,414 |   0.015556 |
| animals_q10 |   2 | `Mombasa/Station_B`              |    151.4 |   200 |     133,488 |           4,950 |   0.015824 |
| animals_q10 |   3 | `Mombasa/Station_B`              |    174.7 |   200 |     133,488 |           5,098 |   0.015898 |

The Animals Q10 gold answer is a tie: `Eldoret/Station_A` and `Kisumu/Station_A`.

## What the runs show

- **Stable:** movie_q1, ecomm_q1, ecomm_q3, mmqa_q1 and mmqa_q2a give the same quality in all 3 runs.
- **Movie Q3 is wrong in a stable way** (7 of 14 every time): a systematic mismatch between
  "clearly positive" and the gold label, not noise.
- **Animals Q1:** the same three `IMPALA, ZEBRA` images are missed in every run; false positives vary
  from 0 to 6. The count alone is misleading (run 2 is off by 1 but has 5 wrong images).
  The three missed images are shown in [animals-misses.md](animals-misses.md).
- **Latency is noisy.** One request (mmqa_q1) took 5.3 to 10.0s; on 2026-12-25 it took 0.9s. Compare
  times only between runs made at the same time.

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

## How to reproduce

```bash
uv run --env-file .env python -m benchmark.<name>
```

This command reuses the project's API cache. For comparable numbers the cache must be empty for each
query and run.
