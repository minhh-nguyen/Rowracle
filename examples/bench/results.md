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

This command reuses the project's API cache. For comparable numbers the cache must be empty for each
query and run.

## MMQA q2a: re-asking the returned pairs (2026-12-27)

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

## Movie Q1 with the Dataset API (2026-12-27)

`benchmark.movie_q1` rewritten with the chainable `Dataset` API: `sem_filter` -> `project` -> `limit(5)`.
One run on branch `feature/cascade-optimize` (commit `a79cb80` plus the uncommitted rewrite). The cache was
not necessarily empty, so the time is not comparable with the table above.

| Returned `reviewId`                         |    P |    R | Calls | Prompt tok. | Completion tok. | Cost (USD) | Time (s) |
| ------------------------------------------- | ---: | ---: | ----: | ----------: | --------------: | ---------: | -------: |
| 2655994, 2610735, 2519431, 2617930, 2607017 | 1.00 | 1.00 |    20 |       1,961 |             856 |   0.000624 |     23.5 |

Quality, calls and prompt tokens are the same as in the hand-built plan (P 1.00, R 1.00, 20 calls,
1,961 prompt tokens).

## Animals Q1 with the Dataset API (2026-12-27)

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

| Query       | Metric     | Current | `temp0` | Unstable rows, current / `temp0` | Cost (USD), current / `temp0` |
| ----------- | ---------- | ------: | ------: | -------------------------------- | ----------------------------- |
| movie_q1    | F1         |    1.00 |    1.00 | 0/5 / 0/5                        | 0.00059 / 0.00024             |
| movie_q3    | F1         |    0.65 |    0.65 | 5/12 / 1/7                       | 0.0031 / 0.0014               |
| movie_q3    | rel. error |    0.38 |    0.52 |                                  |                               |
| ecomm_q1    | F1         |    1.00 |    1.00 | 0/7 / 0/7                        | 0.00070 / 0.00060             |
| ecomm_q3    | ARI        |    1.00 |    1.00 | 0/20 / 0/20                      | 0.00093 / 0.00072             |
| mmqa_q1     | F1         |    1.00 |    1.00 | 0/1 / 0/1                        | 0.00002 / 0.00002             |
| mmqa_q2a    | P / R      | 0.50 / 1.00 | 1.00 / **0.40** | 0/10 / 0/2            | 0.0094 / 0.0063               |
| mmqa_q7     | F1         |    0.94 |    1.00 | 3/8 / 0/5                        | 0.0202 / 0.0097               |
| animals_q1  | F1         |    0.75 |    0.84 | 3/12 / 0/8                       | 0.0158 / 0.0138               |
| animals_q1  | rel. error |    0.12 |    0.27 |                                  |                               |
| animals_q10 | correct    |  1 of 3 |  0 of 3 | 3/3 / 0/1                        | 0.0158 / 0.0138               |

One pass over the 9 queries: **$0.066 current, $0.046 `temp0`** (30% less), with about the same time
(560 s).

- **`temp0` is much more stable:** 1 unstable row across all queries against 14. It is still not fully
  deterministic (movie_q3).
- **It is cheaper**, most on mmqa_q7 (half).
- **It is more reluctant to say yes:** precision goes up, but q2a loses 3 of its 5 gold pairs in every run,
  the count metrics of movie_q3 and animals_q1 get worse and animals_q10 is never right. `verify` cannot
  bring back a pair the join missed.
- Not made the default. It is a candidate setting for a low-cost or reproducible policy.
