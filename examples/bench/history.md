# Benchmark history

Earlier measurements, kept for before/after comparisons. They come from different days and code versions,
mostly one run each, so they are **not controlled A/B tests**. Current numbers are in
[results.md](results.md).

## Phase 1: sequential requests (2026-12-21/22)

| Query       | Result                             | Time (s)    | Calls | Cost (USD) |
| ----------- | ---------------------------------- | ----------: | ----: | ---------: |
| movie_q1    | P 1.00, R 1.00                     |        15.4 |    20 |     0.0006 |
| movie_q3    | 7 of 14                            |        68.1 |   120 |     0.0030 |
| ecomm_q1    | F1 1.00                            |        11.5 |    20 |     0.0007 |
| ecomm_q3    | ARI 1.00                           |       187.3 |    20 |     0.0010 |
| mmqa_q1     | P 1.00, R 1.00                     |         8.1 |     1 |    0.00003 |
| mmqa_q2a    | P 0.23, R 1.00 (pairwise join)     | not printed |   600 |     0.0321 |
| mmqa_q7     | P 0.50, R 1.00 (pairwise join)     | not printed |  2500 |     0.1299 |
| animals_q1  | 11 of 11; 8 TP, 3 FP, 3 FN         |       148.6 |   200 |     0.0163 |
| animals_q10 | wrong (`Mombasa/Station_B`)        | 5.5 (cache) |   200 |     0.0163 |

Some of these times come from cache hits.

## Phase 2: parallel requests and single-label join (2026-12-25)

Empty cache, one run.

| Query     | Result          | Time (s) | Calls | Cost (USD) |
| --------- | --------------- | -------: | ----: | ---------: |
| movie_q1  | P 1.00, R 1.00  |      1.8 |    20 |     0.0006 |
| movie_q3  | 7 of 14         |      7.5 |   120 |     0.0031 |
| ecomm_q1  | F1 1.00         |      1.1 |    20 |     0.0007 |
| ecomm_q3  | ARI not printed |      1.2 |    20 |     0.0010 |
| mmqa_q1   | P 1.00, R 1.00  |      0.9 |     1 |    0.00002 |
| mmqa_q2a  | P 0.33, R 0.40  |      9.8 |   100 |     0.0059 |
| mmqa_q7   | P 1.00, R 1.00  |     18.2 |   200 |     0.0096 |

Other runs that day: q2a P 0.04 and P 0.22 (R 0.40); q7 P 0.45 and P 1.00 (R 1.00).

## Phase 3: `SemJoin` (2026-12-25/26)

| Query | Variant                                  | Precision | Recall | Time (s) | Calls | Cost (USD) |
| ----- | ---------------------------------------- | --------: | -----: | -------: | ----: | ---------: |
| q2a   | nested, no deduplication                 |      0.17 |   1.00 |    223.5 |  1300 |     0.0680 |
| q2a   | nested, deduplication, lock per request  |      0.22 |   1.00 |     59.5 |   600 |     0.0315 |
| q7    | nested, first try                        |      0.56 |   1.00 |    280.6 |  3100 |     0.1549 |
| q7    | classify, `LABELS_PER_CALL` 50, run 1    |      0.71 |   1.00 |     25.9 |   200 |     0.0203 |
| q7    | classify, `LABELS_PER_CALL` 50, run 2    |      1.00 |   1.00 |     40.1 |   200 |     0.0201 |
| q7    | classify, `LABELS_PER_CALL` 100, run 1   |      1.00 |   1.00 |     48.4 |   200 |     0.0207 |
| q7    | classify, `LABELS_PER_CALL` 100, run 2   |      1.00 |   1.00 |     36.2 |   200 |     0.0182 |

## Image size and wording (Animals, 200 images)

Gold is 11 zebra images. "v2" is "Does this image show a zebra animal?", "v3" is
"Is there a zebra in this image?".

| Images sent | Wording | TP | FP | FN | Precision | Recall |
| ----------- | ------- | -: | -: | -: | --------: | -----: |
| full size   | first   |  8 |  1 |  3 |      0.89 |   0.73 |
| 960 px      | first   |  8 |  1 |  3 |      0.89 |   0.73 |
| full size   | v2      |  8 |  2 |  3 |      0.80 |   0.73 |
| 960 px      | v2      |  8 |  2 |  3 |      0.80 |   0.73 |
| full size   | v3      |  8 |  2 |  3 |      0.80 |   0.73 |
| 960 px      | v3      |  8 |  4 |  3 |      0.67 |   0.73 |

- Throughput, 40 rows, 10 workers: full size 0.53 calls/s, 960 px 0.82, 640 px 0.94 (one more FP).
- Workers, 40 rows: 5 → 0.41 calls/s, 10 → 0.60, 20 → 0.56.
- MMQA logos, "Is this image an airline logo?": 960 px and full size agree on 100 of 100 images, but only
  9 images are larger than 960 px, so this shows nothing.

## Movie Q3: reasoning effort (2026-12-21)

5 runs per setting over the 120 `taken_3` reviews (gold 14).

| Effort              | Predicted, mean (min-max) | TP mean | FP mean | Cost per run (USD) |
| ------------------- | ------------------------- | ------: | ------: | -----------------: |
| by text length      | 8.2 (7-10)                |     7.2 |     0.6 |             0.0032 |
| `none`              | 7.2 (6-9)                 |     6.2 |     0.8 |             0.0014 |

The gap is within the noise; effort is not why half of the positive reviews are missed.

## Phase 4: `verify=True`, before the image prefilter (2026-12-27)

The q2a and q7 rows that [results.md](results.md) listed as current until the SigLIP prefilter. Commit
`427f77b`, 3 runs each, empty caches. **The conditions differ from today's:** q2a used a stricter wording,
and q7 filtered European airlines first (`SemFilter` → `SemJoin`).

| Query    | Run | Result         | Time (s) | Calls | Prompt tok. | Completion tok. | Cost (USD) |
| -------- | --: | -------------- | -------: | ----: | ----------: | --------------: | ---------: |
| mmqa_q2a |   1 | P 1.00, R 1.00 |     57.0 |   104 |      41,517 |          10,266 |   0.009285 |
| mmqa_q2a |   2 | P 1.00, R 1.00 |     68.4 |   104 |      41,415 |          10,547 |   0.009415 |
| mmqa_q2a |   3 | P 1.00, R 1.00 |     56.7 |   104 |      41,415 |          10,886 |   0.009584 |
| mmqa_q7  |   1 | P 1.00, R 1.00 |    184.6 |   205 |      59,973 |          30,150 |   0.021125 |
| mmqa_q7  |   2 | P 1.00, R 1.00 |    146.8 |   206 |      59,230 |          31,736 |   0.021843 |
| mmqa_q7  |   3 | P 1.00, R 1.00 |    170.5 |   206 |      59,046 |          28,704 |   0.020308 |

