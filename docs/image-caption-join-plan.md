# Plan: the `image_caption` semantic join strategy

**Status (2026-12-28): implemented and merged.** This is the plan as written; names in the code may differ
(see `sem_ops/sem_join/image_caption.py` and [features.md](features.md)).

Branch `feature/extract-join`. Goal: a third physical join strategy that raises precision and recall on
text-to-image joins (mmqa_q2a, mmqa_q7). `AUTO` picks it for one text column
against one image column, although it costs more than classify.

## What was measured

One-off scripts (3 runs, SigLIP top 10, `gpt-6-luna`, effort low), since deleted, against the current
classify join. Full tables: `examples/bench/results.md`.

| Query | Precision / recall, classify -> script | Cost (USD)       |
| ----- | -------------------------------------- | ---------------- |
| q2a   | 1.00 / 0.40 -> 1.00 / 1.00             | 0.0011 -> 0.0051 |
| q7    | 0.71 / 0.93 -> 1.00 / 1.00             | 0.023 -> 0.100   |

The scripts used prompts written by hand for logos. The engine only gets the user's condition, so it needs
generic prompts (step 3). **The numbers above do not carry over until measured again.**

The idea is close to the `project-sim-filter` join of LOTUS (arXiv 2407.11418).

## The strategy

```text
1. SigLIP prefilter            images -> fewer images
2. caption  (sem_map)          image -> entity name, or "unknown"
3. drop unknown                pandas, no request
4. match    (sem_filter, text) label x distinct entity names
5. verify   (sem_filter, image) only the pairs that passed step 4
```

## Steps

Each step ends with green tests (`uv run python -m pytest`) and can be its own commit.

### 1. Run `sem_map` in parallel (`sem_ops/sem_map.py`)

Same pattern as `sem_filter`: `ThreadPoolExecutor(max_workers=20)` and `executor.map`, which keeps the
input order. Without it, step 2 of the strategy is the slowest part of the join.

Done when: a test with a client that answers slowly for the first row still returns rows in input order.

### 2. Let the join choose the SigLIP `top_k` (`sem_ops/siglip_prefilter.py`)

`keep()` of `SiglipPrefilter` takes an optional `top_k` that overrides
the instance value. One loaded model then serves both strategies (a prefilter per `top_k` would load SigLIP
twice). Classify keeps 5; `image_caption` passes 10, as measured, once it exists (step 4).

Done when: the existing prefilter tests pass and a new test shows that the argument overrides the instance
value.

### 3. Build the two generic prompts (`sem_ops/sem_join/image_caption.py`)

Two pure functions, so they can be tested without a client.

```python
def _image_caption_instruction(condition: str, image_column: str) -> str: ...
def _caption_match_condition(condition: str, image_column: str, name_column: str) -> str: ...
```

- **Caption:** ask what the image shows, as far as it is needed to decide the condition; ask for any text in
  the image; answer `unknown` when unsure; end with `{image_column:image}`. The condition is quoted inside
  the instruction, so its `{column}` placeholders must be replaced by the bare column names first, or
  `sem_map` will look for those columns.
- **Match:** the user's condition with `{image_column:image}` replaced by a text description, for example
  `(description of the image) {name_column}`.

Done when: a test shows the exact two strings for the q2a condition.

### 4. Add the strategy (`sem_ops/sem_join/`)

```python
class JoinStrategy(Enum):
    IMAGE_CAPTION = "image_caption"  # next to the existing members


def _sem_join_image_caption(
    unique_pairs: pd.DataFrame,
    label_column: str,
    image_column: str,
    condition: str,
    client: LLMClient,
) -> pd.DataFrame:
    """Return the rows of ``unique_pairs`` that match, reading each image once."""
    # 1. distinct images -> sem_map -> one name per image
    # 2. drop missing names and "unknown" (any case, surrounding spaces)
    # 3. distinct labels x distinct names -> sem_filter with the match condition
    # 4. join back: (label, name) -> (label, image)
    # 5. return the rows of unique_pairs whose (label, image) survived
```

- It returns rows selected from `unique_pairs`, like `_sem_join_classify`, so dtypes stay and the final
  merge also works when nothing matched.
- Verify is not part of this function: `sem_join` already calls `sem_filter(matched, condition, client)`
  when `verify` is true.
- It needs one text column on one side and exactly one image column on the other; otherwise raise
  `ValueError`, as classify does.
- `_pick_strategy` stays unchanged.

Done when the tests in step 6 pass.

### 5. Expose it (`api/rowracle.py`)

`Rowracle.sem_join(..., strategy: JoinStrategy = JoinStrategy.AUTO)` and pass it to the `SemJoin` node,
which already has the field.

### 6. Tests (`tests/sem_ops/sem_join/test_image_caption.py`)

Subclass `FakeClient` and answer by request type: JSON for the map request, `True`/`False` for filters.

- an image named `unknown` never appears in a match request
- a pair rejected by verify is not returned; `verify=False` sends no image filter request
- two images with the same name cost one match request per label
- no image column raises `ValueError`
- no match at all returns an empty frame with the columns of both tables
- `AUTO` picks `image_caption` for one text column against one image column

### 7. Measure (real API, needs permission and VPN)

Add an `image_caption` variant to `benchmark/mmqa_q2a.py` and `benchmark/mmqa_q7.py`; 3 runs each with an empty
cache. About 0.3 USD.

**Criterion, fixed now:** keep the strategy only if mean precision and mean recall on both queries are not
below classify and at least one is higher. Change the prompts after a failed run only if the report says so.

**Result (2026-12-28): met.** Precision and recall 1.00 on q2a and q7 in 3 runs each, at 0.0066 and 0.012 USD
per run (classify: 1.00 / 0.40 at 0.0012, 0.65 / 1.00 at 0.023). It needed two changes to the steps above:
a stricter caption sentence (`unknown` for images of the wrong kind) and a batched match step above 500
(label, caption) pairs. Details: `examples/bench/results.md`.

### 8. Document

Update `docs/progress.md`, `docs/features.md` and `examples/bench/results.md` with the measured numbers.

## Limits

- The plan was designed from the failures on q2a and q7 and has not been tried on another query.
- The caption sentence and the threshold of 500 pairs were chosen after seeing the q2a and q7 failures.
- Up to 500 pairs the match step is one request per pair; above, one per caption and 50 labels, which is
  stricter (it lost 3 of the 5 q2a pairs when forced there). Embeddings as a blocking step are not tried.
- It applies to text-to-image joins only. Image-to-image joins use `nested` after their own SigLIP prefilter.
