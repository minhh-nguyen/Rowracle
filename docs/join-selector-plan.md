# Plan: a selector for the semantic join settings

**Status (2026-12-30): tuning has stopped, see [plan.md](plan.md). The engine now sends prompt v3 (statistics of all
rows), and verify follows a fixed rule instead of the model's answer
([features.md](features.md), section 2.4). On the handout queries it cuts the cost of q2a and q7 at about the same F1
([results](../examples/bench/results.md#join-optimizer-on-the-nine-handout-queries-2026-12-30)). The text below is the
plan as written; its prompt v2 numbers describe the older selector.**

**Earlier status (2026-12-29): steps 1, 4, 5 and 6 are done. On unseen joins the selector loses to a fixed setting
([results](../examples/bench/results.md#unseen-joins-the-llm-selector-loses-to-a-fixed-setting-2026-12-29)), so it stays out of `AUTO`.** Before that: step 1 (grid) is done. The selector was tried with `gpt-6-luna`:
prompt v1 has mean F1 0.73, prompt v2 0.92 at 0.063 USD; the one-line rule has 0.95 at 0.104 USD (v2 was tuned on these
joins, [trial](../examples/bench/results.md#llm-selector-first-trial-2026-12-29)).** The engine has it as an opt-in, `execute(optimize_joins=True)` (`src/rowracle/plan/join_selector.py`); it is off by default.
Measured tables: [results.md](../examples/bench/results.md#join-settings-grid-no-single-setting-fits-every-join-2026-12-29).

## The idea

Today `_pick_strategy` (`src/rowracle/sem_ops/sem_join/core.py`) is an if/else on the shape of the join: `AUTO` takes
`image_caption` for every join of one text column with one image column, and the join then uses `top_k = 10` and
`verify = True`. Replace this with one LLM request **per join** that reads the condition and a small sample, and
returns three settings for that join:

```text
condition, row counts, a few labels, a few images  ->  strategy, top_k (or SigLIP off), verify
```

Goal: precision and recall of at least 0.9 at the lowest cost. What the selector can win is mostly **cost**: a one-line
rule already reaches the oracle's F1 on the five joins below. Precision alone is the wrong target: on q2a,
`classify` with `top_k` 5 has precision 1.00 but recall 0.40.

## What the grid showed

Five text x image joins, `gpt-6-luna`, **1 run per setting**. F1:

| How the settings are chosen                            | color | product type | not color |  q2a |   q7 | Mean | Cost, 5 joins (USD) |
| ------------------------------------------------------ | ----: | -----------: | --------: | ---: | ---: | ---: | ------------------: |
| `AUTO` (`image_caption`, `top_k` 10, verify)           |  0.36 |         0.47 |      0.02 | 1.00 | 1.00 | 0.57 |               0.091 |
| Best fixed setting (`classify`, SigLIP off, verify)    |  0.92 |         0.85 |      0.99 | 0.18 | 0.67 | 0.72 |               0.150 |
| LLM selector, prompt v1 (mean of 5 samples)            |  0.91 |         0.83 |      0.99 | 0.18 | 0.73 | 0.73 |               0.118 |
| LLM selector, prompt v2, tuned on these joins          |  0.92 |         0.80 |      0.99 | 0.91 | 1.00 | 0.92 |               0.063 |
| Rule, and no verify if the condition is negated        |  0.92 |         0.85 |      0.99 | 1.00 | 1.00 | 0.95 |               0.065 |
| One-line rule (see below), written after seeing the grid |  0.92 |         0.85 |      0.99 | 1.00 | 1.00 | 0.95 |               0.104 |
| Oracle (best setting for each join, picked using gold) |  0.92 |         0.85 |      0.99 | 1.00 | 1.00 | 0.95 |               0.064 |

The oracle takes the cheapest setting with precision and recall of at least 0.9, or the highest F1 if there is
none. The one-line rule is: a **proper name** takes `image_caption` with `top_k` 5; an **attribute** takes `classify`
without SigLIP; verify is always on.

What this means:

- **The F1 gain (0.72 to 0.95) comes from the strategy alone.** That is the part SemJoin already covers.
- **Against the safe choice (SigLIP off, verify on), choosing `top_k` and verify only lowers the cost.** A wrong choice
  still lowers F1. For names, `top_k` 5 instead of no SigLIP saves 0.028 USD (0.132 to
  0.104). From the rule to the oracle, 0.104 to 0.064 USD (38%), the saving is almost all from one decision: no verify
  on "not color" (0.053 to 0.014 USD).
- The rule saw the answers, so it has an unfair advantage here. Only unseen joins can compare it with a selector.

| Join         | Oracle setting                       | Precision | Recall |
| ------------ | ------------------------------------ | --------: | -----: |
| color        | `classify`, SigLIP off, verify       |      0.90 |   0.93 |
| product type | `classify`, `top_k` 20, verify       |      0.83 |   0.88 |
| not color    | `classify`, SigLIP off, no verify    |      0.99 |   0.99 |
| q2a          | `image_caption`, `top_k` 5, verify   |      1.00 |   1.00 |
| q7           | `image_caption`, `top_k` 5, no verify |      1.00 |   1.00 |

Why `AUTO` fails on the three new joins:

- The caption prompt asks for the name of the entity. It returns "Puma Speeder", not a color, or "unknown".
- A fixed `top_k` drops true pairs when a label has many matching images (color: `classify` recall 0.54 at 10,
  0.93 without SigLIP).
- SigLIP ranks "looks like red", so it removes the matches of "is not red" (recall 0.30 at 10, 0.99 without).

The pattern: **proper names** (whose logo is this) want `image_caption` with a small `top_k`; **attributes**
(color, type) want `classify` with a large `top_k` or no SigLIP. This is a hypothesis from the same five joins.

## Novelty

Checked on 2026-12-29 with a few searches; not a full review.

| Part of the idea                                               | Prior work                                                       |
| -------------------------------------------------------------- | ---------------------------------------------------------------- |
| An LLM reads the predicate and a sample, then picks a strategy | [SemJoin](https://arxiv.org/abs/2606.29532), section 3.1         |
| An LLM decides whether a join is a classification              | Snowflake Cortex AISQL (as described by SemJoin; not read)       |
| Label a sample with a strong model, then choose the plan       | [LOTUS](https://arxiv.org/abs/2407.11418), [Abacus](https://arxiv.org/abs/2505.14661), [CADENZA](https://www.vldb.org/pvldb/vol19/p4634-ha.pdf) |
| Choose a join method without labels, revise it from the output | [MetaJoin](https://arxiv.org/abs/2512.02444) (abstract and introduction read) |
| Spend labels where the candidate models disagree               | Active model selection, e.g. [Online LLM Picker](https://arxiv.org/abs/2610.01592) |

So "ask an LLM for the strategy" is **not new**; cite SemJoin. Not found in these searches: choosing strategy,
prefilter depth and verify **together** for **text x image** joins, and the disagreement variant below for semantic
joins. Say "we did not find it", not "nobody did it". It is a combination of known parts plus a measurement, not a
new method.

The claim to test is therefore: **same quality at lower cost, by choosing `top_k` and verify per join**. The grid does
not show that this choice raises F1.

## Plan

1. **Done: the grid.** `benchmark/join_grid.py`, `benchmark/csv/join_grid.csv` (84 rows).
2. **Control first: a better caption prompt.** Make the caption return what the condition asks about (color, type),
   then rerun `image_caption` on the five joins. This replaces all 40 `image_caption` rows, because the old ones
   describe the old prompt. Estimated cost: 0.17 to 0.45 USD per run. If one fixed setting then reaches a mean F1 of
   about 0.95, no strategy choice is needed: report that, and keep only the choice of `top_k` and verify (cost).
3. **Write the selector** as one function that returns `strategy`, `top_k` and `verify`. Trial version:
   `benchmark/join_selector.py`.
   - Allowed answers: `image_caption` or `classify`; `top_k` 5, 10, 20 or off; verify on or off. `nested` is left out:
     it won no join, and the grid has it only with `top_k` 10 and not on q7, so other answers could not be scored.
   - It rejects an invalid answer and falls back to a fixed setting. Test it offline with `FakeClient`.
   - It gets its own `LLMClient` and an explicit reasoning effort. Without one, the client picks the effort from the
     prompt length, and the selector's cost would be mixed with that of the join.
4. **Done with `luna`: score by lookup** in `join_grid.csv`; no join ran again.
   - v1: right strategy in 16 of 25 answers, mean F1 0.73. It took `classify` for the logos.
   - v2 ([results](../examples/bench/results.md#llm-selector-prompt-v2-2026-12-29)): right strategy in 25 of 25, mean F1 0.92, 0.063 USD.
     It was written after seeing the grid and states the one-line rule in words, so it shows only that the model follows
     the prompt.
   - `sol` is not needed for the strategy. The mistakes left are verify (skipped on q2a, where it costs 0.0002 USD) and
     `top_k` 5 on product type.
   - Open: decide verify in the engine **after** the first pass, when the number of pairs and so the cost is known,
     instead of asking the model to guess it.
5. **Done: test on unseen joins** ([results](../examples/bench/results.md#unseen-joins-the-llm-selector-loses-to-a-fixed-setting-2026-12-29); the selector has mean F1 0.81, a fixed `classify` setting 0.90) (`benchmark/join_unseen.py`). Prompt v2 is frozen (SHA-256 starts with
   `b0ff632b79a1bd89`); it must not change after the results are known. Four joins cross the two things the selector has to
   recognise, 80 images each:

   | Join             | Label     | Labels | True pairs | Images that match no label |
   | ---------------- | --------- | -----: | ---------: | -------------------------: |
   | `watch_brand`    | name      |     12 |         33 |                         47 |
   | `backpack_brand` | name      |      6 |         80 |                          0 |
   | `rare_type`      | attribute |     10 |         21 |                         59 |
   | `category`       | attribute |      4 |         80 |                          0 |

   - The Animals images are not used: their labels cover bursts of photos, and in many of them no animal is visible.
   - Known before the run, from a dry run with perfect answers: `top_k` 5 keeps at most 0.36 of the pairs of
     `backpack_brand`, so the one-line rule must fail there. It keeps 0.88 on `watch_brand`.
   - The labels are those of the shop. A few are wrong (a wallet listed as footwear) and stay as they are; some brand
     logos are hard to see. This limits all settings in the same way.
   - All four joins come from the same product data as three of the five grid joins; images and conditions are new.
   - Cost [estimate]: about 2,200 requests and 0.20 USD per run, 0.6 USD for 3 runs, plus 0.02 USD for the selector.
6. **Compare** on the unseen joins, 3 runs with separate caches: `AUTO`, best fixed setting, selector v2, oracle, and
   three rules, because each is a fair opponent:
   - the one-line rule;
   - the same rule without SigLIP for names (safer, but costs more);
   - the same rule without verify for negated conditions (no effect here: no condition is negated).

   Metrics: precision, recall, F1, cost including selection.
7. **Connect it to `AUTO`** only if, on the unseen joins, it beats the best of these rules: higher F1, or the same F1 at a
   lower total cost. If it does not, use the rule.

Optional, if one request is not reliable enough: run the strategies on about 10 sampled images with **all** labels,
send only the pairs on which they **disagree** to `gpt-6.1-sol`, and estimate F1 from that. Weak points: errors
shared by all strategies stay hidden, 10 images may hold few true pairs, and on a small join (q2a) the sample can cost
more than the join, so it needs a minimum join size.

API runs need the VPN and permission for each experiment.

## Limits of the evidence

- One run per setting; small differences (0.913 against 0.916) mean nothing. `classify` on q7 (`top_k` 5, verify) has
  F1 0.71 here, but about 0.86 over 3 earlier runs.
- The oracle is optimistic: it picks the best of 17 noisy single runs. On color it passes the 0.9 target by 0.003
  (precision 0.903), so another run could change its choice.
- q2a and q7 have 5 gold pairs each, and the caption prompt was tuned on them.
- Gold color and type come from the shop's metadata, so some errors may be label errors.
- `nested` ran only with `top_k` 10 and not on q7, so "best" means best among the settings tried.

## Questions to expect in the testat

- Why an LLM and not one if on "name or attribute"? (step 6 answers it)
- Why not fix the caption prompt? (step 2)
- The rule and the oracle have the same F1, so what does the selector add? (cost, if step 6 confirms it)
- What happens when the selector is wrong, and what does it cost?
- How does this differ from SemJoin?
