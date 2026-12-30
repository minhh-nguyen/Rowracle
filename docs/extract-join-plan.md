# Plan: extract attributes, then hash join

**Status (2026-12-30): plan only, nothing is implemented or measured.** Branch: `join-optimizer` (renamed from
`selector-verify-rule`, whose selector it builds on).

## The problem

Text x text and image x image joins always run `nested`: one request per distinct pair. Many of these conditions only
compare a hidden attribute of the two rows. Movie Q7 asks for pairs of reviews with opposite sentiment:

| Movie Q7, 128 distinct reviews  | Requests |             Cost (USD) |
| ------------------------------- | -------: | ---------------------: |
| `nested`: ask about every pair  |   16,384 |   about 0.5 [estimate] |
| extract: ask about every review |      128 | about 0.003 [estimate] |

The estimates use the measured price of one Movie Q3 request (0.0031 USD for 120). The table has 256 rows for this
movie, but every review appears twice and `sem_join` deduplicates.

## The idea

```text
condition + column types + sample rows
   -> 1 request:   attributes, allowed values, comparison (equal | different), or "cannot be split"
   -> 1 request per distinct row:   the values of these attributes (sem_map)
   -> pandas merge on the values:   no request
```

| Query        | Rows          | Attributes      | Comparison   |
| ------------ | ------------- | --------------- | ------------ |
| Movie Q5     | text x text   | sentiment       | equal        |
| Movie Q6, Q7 | text x text   | sentiment       | different    |
| E-comm q7    | text x text   | category, brand | equal, equal |
| E-comm q9    | image x image | category, color | equal, equal |

`image_caption` is the special case with one attribute, the name of the entity shown.

**It must refuse** conditions that do not split, and then keep `nested`: "review 1 is more positive than review 2",
"the image fits the description" (E-comm q8, q14).

## Main risk: one wrong value loses every pair of that row

Simulated on Movie Q7 with gold labels and random label errors (no request, 5 draws each):

| Wrong labels | F1 of the join |
| -----------: | -------------: |
|           0% |           1.00 |
|           5% |           0.91 |
|          10% |           0.82 |
|          20% |           0.69 |

So the extraction needs at most about 5% errors for F1 0.9. Open values ("tee" against "t-shirt") are the second risk;
a closed list of allowed values is the first countermeasure.

## Steps

Each step ends with a decision. Every step with requests needs the user's permission first. In [plan.md](plan.md), steps
1 to 4 are A1, A3, A4 and A5, and step 5 is part of B1.

### 0. Save the base

Done: the selector work is committed on this branch. The selector is on by default.

### 1. Pilot with hand-written attributes (a script, no change in `src/`)

Does extraction work at all, before a model has to find the attributes?

| Data                          | Method  | Requests, 3 runs | Cost (USD) [estimate] |
| ----------------------------- | ------- | ---------------: | --------------------: |
| Movie Q7, all 128 reviews     | extract |              384 |                  0.01 |
| Movie Q7, 30 of these reviews | nested  |            2,700 |                  0.08 |
| E-comm q9, 100 images         | extract |              300 |                  0.02 |
| E-comm q9, 20 of these images | nested  |            1,200 |                  0.07 |

Both methods are compared on the same rows (30 reviews, 20 images). Report precision, recall, F1, calls, cost, time and
the share of wrong values.

**Go on** if both hold on Movie Q7, **stop** otherwise:

- F1 of extract on all 128 reviews, against the gold labels, is at least 0.80 (about 10% wrong labels).
- F1 of extract is at most 0.05 below `nested` on the same 30 reviews. This alone is too noisy: with 5% wrong labels, F1
  on 30 reviews varies from about 0.81 to 1.00 (simulated, 10th to 90th percentile).

E-comm q9
decides only whether images are included. For orientation, an earlier q9 run on 100 images with a SigLIP pair filter had
F1 0.66 for 0.637 USD (other sample, 1 run).

### 2. The split request (`plan/join_decomposer.py`)

Read FDJ, iPDB and SemJoin first (see the last section).

- Input: condition, column names and types, 5 sample rows per side, seed 0.
- Output (JSON): `can_split`, and per attribute `name`, `description`, `values` (closed list or null), `comparison`.
- An unusable answer or `can_split = false` keeps `nested`.
- Write the prompt on Movie Q7 and E-comm q9 only. Then freeze it and test it on conditions it has not seen, half of
  them ones that must be refused. E-comm q7 is not among them: it stays unseen until step 4. About 36 requests, 0.03 USD [estimate].

**Go on** if it refuses all the conditions that must be refused and splits at least 80% of the others correctly (a model
that always refuses must not pass). Refusing matters more: a wrong split returns wrong rows, a wrong refusal only
costs money.

### 3. The join (`sem_ops/sem_join/extract.py`)

- New `JoinStrategy.EXTRACT` and `join_extract(unique_pairs, ...)`, next to `classify.py` and `image_caption.py`.
- All attributes of a row come from one `sem_map` request. In a self-join each distinct value is asked once, not once
  per side.
- A row with a missing value matches nothing; the number of such rows is logged.
- Verify is off after `extract`: it would ask about every returned pair, about half of the 16,384 pairs of Q7.
- With `optimize_joins=True` (default), `execute()` sends text x image joins to the existing selector, whose frozen prompt v3 does not
  change, and other joins to the split request.
- Offline tests: equal, different, two attributes, missing value, self-join asks once, refusal runs `nested`.

### 4. Benchmark through the engine, 3 runs, empty caches

| Query            | Data                  | Role                                                       |
| ---------------- | --------------------- | ---------------------------------------------------------- |
| Movie Q5, Q6, Q7 | all reviews           | Q7 was used to write the prompt; Q5 and Q6 are close to it |
| E-comm q9        | 300 images            | used to write the prompt                                   |
| **E-comm q7**    | 300 of 8,095 products | **unseen**: do not look at results before step 4           |

About 0.25 USD [estimate]. `nested` is run only on small samples (30 rows). Plot cost against F1 for each query.

### 5. Usability for the testat

A way to rename or prefix the columns of a dataset, because a self-join fails today on equal column names. Early stop
for a join with `LIMIT` is only needed when `nested` is kept: with `extract`, Q5 and Q6 cost the same 128 requests.

## What is new, and what is not

The rewrite is prior work: [FDJ](https://arxiv.org/abs/2512.05399) (PVLDB 2026) and
[iPDB](https://arxiv.org/pdf/2601.16432). An LLM that picks the join method from a sample is prior work too:
[SemJoin](https://www.vldb.org/2026/Workshops/VLDB-Workshops-2026/NOVAS/NOVAS26_18.pdf).

Possible own part: the same split for images, and one optimizer that chooses between splitting, `image_caption`,
`classify` and `nested`. **Not checked yet**: read the three papers before claiming it.
