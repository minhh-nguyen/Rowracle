# Semantic join: what we optimized, and why

One page for the whole story of the join. How the code works is in [features.md](features.md); every measured table is
in [results.md](../examples/bench/results.md). All numbers here are real API runs with `gpt-6-luna`, unless marked
[estimate]. This page replaces the older plans for `image_caption` and for the join selector (in git history before
2026-12-30).

## 1. The problem

A naive semantic join asks the model about every pair: left values x right values. MMQA q7 has 82 airline names and
100 images, so 8,200 requests. Every optimization below reduces requests, or repairs the errors that this causes.

## 2. The building blocks

| Technique        | What it does                                                      | Can lose true pairs? | Can remove wrong pairs? |
| ---------------- | ----------------------------------------------------------------- | -------------------- | ----------------------- |
| Deduplication    | Judges only distinct values of the columns in the condition       | no                   | no                      |
| SigLIP prefilter | A local model keeps the best `top_k` images per label             | **yes**              | yes, by dropping images |
| `classify`       | One request per image, with up to 50 labels to mark true or false | yes                  | -                       |
| `image_caption`  | Names each image once, then compares names with labels as text    | yes                  | -                       |
| `verify`         | Asks again about each pair found, on the original image           | yes, if it is wrong  | **yes**                 |

`AUTO` takes `image_caption`, `top_k` 10 and verify for one text column x one image column.

## 3. What each part adds

**`image_caption` instead of `classify`** (means of 6 runs, 2026-12-28):

| Query | Strategy        | Precision | Recall | Calls | Cost (USD) |
| ----- | --------------- | --------: | -----: | ----: | ---------: |
| q2a   | `classify`      |      1.00 |   0.40 |    14 |     0.0012 |
| q2a   | `image_caption` |      1.00 |   0.90 |   104 |     0.0067 |
| q7    | `classify`      |      0.65 |   1.00 |   104 |     0.0230 |
| q7    | `image_caption` |      1.00 |   0.97 |   111 |     0.0131 |

On q2a it buys recall for more money. On q7 it is better and cheaper.

**SigLIP and `verify`, switched on and off** on the `classify` join (3 runs each, 2026-12-27):

| Query | SigLIP | `verify` | Precision | Recall | Calls | Cost (USD) |
| ----- | ------ | -------- | --------: | -----: | ----: | ---------: |
| q2a   | off    | off      |      0.08 |   0.40 |   100 |     0.0108 |
| q2a   | off    | on       |      0.22 |   0.40 |   108 |     0.0116 |
| q2a   | on     | off      |      0.56 |   0.40 |    12 |     0.0011 |
| q2a   | on     | on       |      1.00 |   0.40 |    13 |     0.0011 |
| q7    | off    | off      |      0.36 |   1.00 |   200 |     0.0452 |
| q7    | off    | on       |      0.49 |   1.00 |   215 |     0.0466 |
| q7    | on     | off      |      0.56 |   1.00 |    96 |     0.0227 |
| q7    | on     | on       |      0.65 |   1.00 |   104 |     0.0230 |

SigLIP cuts the cost and also raises precision, because fewer wrong images reach the model. `verify` raises precision
in all four cases. Neither changed recall here.

## 4. No single setting fits every join

We measured many settings on five joins (1 run each, 2026-12-29). `AUTO` was tuned on the two logo joins and fails on
the others:

| Join         | Condition                          | `AUTO`, F1 | `classify`, SigLIP off, verify, F1 |
| ------------ | ---------------------------------- | ---------: | ---------------------------------: |
| q2a, q7      | logo of a racetrack, of an airline | 1.00, 1.00 |                         0.18, 0.67 |
| color        | main color is {color}              |       0.36 |                               0.92 |
| product type | product of the type {type}         |       0.47 |                               0.85 |
| not color    | main color is **not** {color}      |       0.02 |                               0.99 |

- The caption names the entity ("Puma Speeder"), which says nothing about its color.
- A fixed `top_k` drops true pairs when many images match a label (`classify` on color: recall 0.54 at `top_k` 10,
  0.93 without SigLIP).
- SigLIP ranks "looks like red", so it removes exactly the matches of "is not red".

## 5. The join selector (on by default)

Runs in every `execute()`; `optimize_joins=False` turns it off. Code in `src/rowracle/plan/join_selector.py`. One extra request per text x image join:

```text
condition + statistics of all rows + 5 labels + 2 images   ->   strategy, top_k
fixed rule                                                 ->   verify on after image_caption, off after classify
```

How it got here:

| Step           | What happened                                                      | Lesson                                                                |
| -------------- | ------------------------------------------------------------------ | --------------------------------------------------------------------- |
| Prompt v1      | F1 0.73 on the five joins; it took `classify` for logos too        | The model needs to know when each strategy is weak                    |
| Prompt v2      | F1 0.92 on the same five joins, but written after seeing them      | Looks good, proves nothing                                            |
| Unseen joins   | F1 0.81 on four new joins; a fixed `classify` with verify has 0.90 | A fixed setting won; the selector was off by default until 2026-12-30 |
| Verify by rule | v2 on all nine joins: 0.87 -> 0.91, and cheaper                    | The model skipped verify where it mattered                            |
| Prompt v3      | Adds statistics; with the rule 0.907 -> 0.910 and 9% fewer calls   | Little left to gain, so we stopped                                    |

All nine joins together:

| How the settings are chosen                                                                          | Mean F1 | Cost (USD) | Calls |
| ---------------------------------------------------------------------------------------------------- | ------: | ---------: | ----: |
| **LLM selector, v3 + verify rule** (the code today)                                                  |   0.910 |      0.116 | 1,138 |
| LLM selector, v3, the model chooses verify                                                           |   0.919 |      0.143 | 1,403 |
| Fixed rule: logos `image_caption` (`top_k` 5, verify), all others `classify` (SigLIP off, no verify) |   0.912 |      0.095 |   692 |
| `classify`, SigLIP off, verify, for every join                                                       |    0.80 |      0.219 | 1,637 |
| `AUTO`                                                                                               |   0.606 |      0.165 | 2,356 |

On the handout queries (6 runs, 2026-12-30) it changes only q2a and q7:

| Query | Settings     |   F1 | Calls | Cost (USD) |
| ----- | ------------ | ---: | ----: | ---------: |
| q2a   | LLM selector | 0.92 |    33 |     0.0026 |
| q2a   | `AUTO`       | 0.93 |    95 |     0.0063 |
| q7    | LLM selector | 1.00 |    79 |     0.0097 |
| q7    | `AUTO`       | 0.98 |   118 |     0.0148 |

It chose `image_caption` with `top_k` 5 in all 6 runs where the choice was recorded (the first 3 rounds), so a fixed `top_k` 5 would probably do the same here. That
control has not been run through the same benchmark; a separate sweep has `top_k` 5 at F1 1.00 for 0.0021 USD on q2a.

## 6. Tried and dropped

- **SigLIP pair filter for image x image joins.** On E-commerce q9 samples with 100 images, `top_k` 10 kept only 0.66 to
  0.78 of the true pairs, so these joins ask about every pair again
  ([details](../examples/bench/results.md#image-x-image-join-siglip-top-20-then-nested-2026-12-29)).
- **CLIP instead of SigLIP** in the selector: no useful difference.
- **No verify at all**: with v3, mean F1 0.86 instead of 0.91.

## 7. What is new, and what is not

| Part                                                                                                                                             | Prior work                                                                                                |
| ------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------- |
| An LLM reads the condition, schema, statistics and sample values, then decides whether to rewrite the join as a classification (text and images) | [Snowflake Cortex AISQL](https://arxiv.org/abs/2511.07663), section 5.3                                   |
| An LLM advisor picks the join strategy per query (classifier or cluster join); no image joins found                                              | [SemJoin](https://arxiv.org/abs/2606.29532)                                                               |
| Predict the answer without seeing the other side's values, then match                                                                            | [LOTUS](https://arxiv.org/abs/2407.11418) `project-sim-filter`; the projection step of SemJoin is similar |
| Choose a plan from a sample labelled by a strong model                                                                                           | [LOTUS](https://arxiv.org/abs/2407.11418), [Abacus](https://arxiv.org/abs/2505.14661)                     |

So "an LLM chooses how to run the join" is **not** new. Our selector gets nearly the same inputs as the Cortex one.

Not found (search of 2026-12-30):

- choosing between asking **with** the label list (`classify`) and **without** it (`image_caption`) for **text x image**
  joins. Cortex chooses between the classification rewrite and the pairwise join;
- choosing that strategy **together** with the prefilter depth (`top_k`);
- measurements that the two ways of asking fail in opposite places (logos and colors).

Say "we did not find it", not "nobody did it". The search was not complete:
[Farsight](https://arxiv.org/abs/2612.38503), [SWAN-AISQL](https://arxiv.org/abs/2612.10198) and
[JEVDB](https://arxiv.org/abs/2610.02046) were only partly read in full text (the rest through an automatic summary),
and Palimpzest, Abacus and ThalamusDB were not read again.

## 8. Limits

- All nine joins were seen before v3 and the verify rule were written. There is no unseen test of the current selector.
- q2a and q7 have 5 gold pairs each, and the caption prompt was tuned on them.
- Seven of the nine joins use the same product images.
- The fixed rule needs a person to say which joins are about logos. The selector does not, and that is its only
  advantage over the rule.

## 9. Questions to expect

- **Why an LLM and not an if-else on "name or attribute"?** The rule is as good and cheaper on our joins, but someone has
  to classify each condition by hand. The selector reads the condition itself.
- **What happens when it is wrong?** The query still runs, with lower quality or a higher cost. An unusable answer keeps
  `AUTO`. The selector request costs about 0.0006 USD.
- **Why is verify not its choice?** The model skipped it where precision was low. The rule is cheaper, not more accurate,
  with the current prompt.
- **How does it differ from SemJoin and Cortex?** Letting an LLM choose is their idea. We add a second way of asking
  about an image (without the label list), choose the prefilter depth at the same time, and measure when each way
  fails.
