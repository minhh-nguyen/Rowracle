# Plan: what to do next

Written 2026-12-30, branch `join-optimizer`. Oral exam (testat): March 2027.
Costs marked [estimate] are not measured. **Every step that calls the API needs the user's permission and the VPN.**

## Where we are

- All 9 handout queries have a plan. The benchmarks of Movie Q1, E-comm q1 and q3 use only 20 rows; q3 also had
  a separate experiment on 200 products.
- The join selector is finished and on by default (`execute(optimize_joins=False)` turns it off). One LLM request picks the strategy
  and `top_k` of a text x image join; verify follows a fixed rule.
- We stop tuning the selector. On the 9 measured joins:

| How the settings are chosen                                                       | Mean F1 | Cost (USD) | Calls |
| --------------------------------------------------------------------------------- | ------: | ---------: | ----: |
| LLM selector, prompt v3 + verify rule                                             |   0.910 |      0.116 | 1,138 |
| Fixed rule: logos `image_caption` (`top_k` 5, verify), everything else `classify` (SigLIP off, no verify) |   0.912 |      0.095 |   692 |
| `AUTO` (fixed)                                                                    |   0.606 |      0.165 | 2,356 |

The fixed-rule row was recomputed from `join_grid.csv` and `join_unseen.csv`; with verify after `classify` it has F1 0.927
for 0.173 USD and 1,443 calls. The rule was written after seeing the results, and a person must say which joins are about logos. No join in this
table is unseen for the selector or for the rule.

## The weak spot

Text x text and image x image joins ask the LLM about **every pair**. Movie Q7 looks for reviews with opposite sentiment:
128 distinct reviews give 16,384 requests, about 0.5 USD [estimate].

**New idea:** ask for the sentiment of each review (128 requests, about 0.003 USD [estimate]), then join on the answers
with pandas, without the LLM. Details, risks and prior work: [extract-join-plan.md](extract-join-plan.md).

## Steps

Two tracks run side by side. Track B serves the 25% of the grade for running queries, so it starts now and does not wait
for track A. Dates are proposals.

### Track A: extract, then hash join

| # | Step | Done when | By | Cost (USD) [estimate] |
| ---: | --- | --- | --- | ---: |
| A1 | **Pilot script**, attributes written by hand, Movie Q7 and E-comm q9, 3 runs, about 4,600 requests | Go on if F1 on all 128 reviews of Q7 is at least 0.80 **and** F1 on the 30 shared reviews is at most 0.05 below `nested`. Otherwise stop track A | 10 Jan | 0.18 |
| A2 | **Read FDJ, iPDB and SemJoin** | It is written down what they already do and what is left as an own idea | 17 Jan | 0 |
| A3 | **Split request**: the LLM finds the attributes from the join condition, or refuses | On conditions it has not seen, it refuses all that cannot be split and splits at least 80% of the others correctly | 24 Jan | 0.03 |
| A4 | **`JoinStrategy.EXTRACT` in `src/`**, opt-in, with offline tests | Tests and type check pass | 31 Jan | 0 |
| A5 | **Benchmark**, 3 runs: Movie Q5-Q7, E-comm q9, and E-comm q7 as the unseen query (`nested` baseline on 24 products: F1 0.87, 576 requests, 0.031 USD) | F1, cost and calls recorded, with a cost-F1 plot | 7 Feb | 0.25 |

### Track B: queries and exam

| # | Step | Done when | By | Cost (USD) [estimate] |
| ---: | --- | --- | --- | ---: |
| B1 | **Held-out queries**: data loader for `Rowracle`, self-join without renaming columns by hand | Rehearsal: Movie Q5, Animals Q3, MMQA q6a and E-comm q2 are written and run within 15 minutes, on small samples | 24 Jan | not estimated |
| B2 | **Clean install**: Dockerfile, install from the ZIP file without the SemBench data | The tests and one query run in a fresh container | 31 Jan | under 0.01 |
| B3 | **Full data** for Movie Q1, E-comm q1 and q3 | Quality and cost recorded. Check the monthly budget first | 14 Feb | about 1.5 (q1) and 2 (q3) per run |
| B4 | **Effect of every optimization**: one table with cost and quality with and without it. Predicate pushdown has only been checked offline | Every optimization has a measured effect | 14 Feb | not estimated |
| B5 | **Required plots**: SemBench quality per query and per scenario; a Pareto plot for Animals (Movie Q3, E-comm q3, MMQA q2a and q7 exist) | All four scenarios are covered | 21 Feb | not estimated |
| B6 | **One final check of the selector** on 2-3 new joins, prompt unchanged, against the fixed rule | Result recorded, whatever it is | 21 Feb | not estimated |
| B7 | **Slides and practice** | Every optimization can be explained and found in the code | 28 Feb | 0 |

The B3 estimate is the measured price per row of the 20-row samples times 44,446 products, without batching.

## Main risks

- **One wrong value spoils every pair of that row.** Simulated on Movie Q7: 5% wrong labels give F1 0.91, 10% give 0.82.
- **30 reviews are few.** With 5% wrong labels, F1 on 30 reviews varies from about 0.81 to 1.00 (simulated, 10th to 90th
  percentile), so A1 also has a limit on all 128.
- **Novelty.** Splitting a join is prior work (FDJ, iPDB), and so is an LLM that picks the join method (SemJoin). The
  possible own part is doing it for images and choosing between all strategies in one optimizer. Read the three papers
  before claiming it (A2).

## Not doing now

- More prompt versions for the selector: little left to gain on these joins.
- A model cascade: four variants were tried. The two general ones were judged not worth it, the hand-written one was
  measured on Movie Q3 only, and a 1-5 rating with a `terra` re-check did not transfer well to Animals Q1.
- `SUM` / `AVG`: not in the list of required operators.
- Reordering semantic filters: among the provided queries with SQL, only E-comm q14 seems to profit.
