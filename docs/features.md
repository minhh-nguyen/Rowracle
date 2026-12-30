# Engine features

Describes what the current code does, read from `src/rowracle/` and `benchmark/`. Special
situations (if X then Y) are in [edge-cases.md](edge-cases.md); the status of each query is in [progress.md](progress.md).

## 1. How a query runs

Each query is a **plan**: a chain of nodes, where each node is a generator (`__iter__`) that pulls rows from `child`
when needed and passes rows up to its parent. This is the **Volcano model** (iterator model): rows flow one at a time,
so a node higher up can stop early and the nodes below will not compute any more.

```text
TableScan  →  SemFilter  →  Project  →  Limit        (for example Movie Q1)
 DuckDB       calls LLM     cuts columns  islice
```

The relational part runs on DuckDB (or pandas); the semantic part calls the LLM through `LLMClient`.
The interface is Python: the `Rowracle` class (section 2.1); there is no separate query language.

## 2. Plan operators (`plan/operators/`: `relational/` and `semantic/`)

| Node                                                                             | What it does                                                                                | Notes                                                                                                                                                                |
| -------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `TableScan(connection, table, columns, where="")` | `SELECT columns FROM "table" [WHERE ...]` on DuckDB, returns one dict per row | `where` filters in SQL, before the LLM is called. The optimizer fills it (section 2.3). The string is concatenated straight into the SQL (see edge-cases). |
| `Filter(condition, child)` | Keeps the rows that satisfy a SQL condition | No LLM call. Streams, one DuckDB query per row. |
| `SemFilter(instruction, child, client, batch_size=1)`                                      | Keeps the rows for which the LLM answers True                                               | Parallel (sliding window of 20), see section 3. 1 request per `batch_size` rows (plus retries on malformed answers).                                                               |
| `SemMap(instruction, child, client, output_columns, batch_size=1)`                             | Adds new columns from the LLM's JSON answer                                                 | Parallel (sliding window of 20), see section 3. 1 request per `batch_size` rows (plus retries). Returns the enriched row.                                                          |
| `SemJoin(left_node, right_node, condition, client, strategy=AUTO, verify=True, select_settings=False)` | Yields `{**left, **right}` for every pair that satisfies the condition                      | **Blocking**. Calls `sem_join`, section 4. Column names must differ between the two sides.                                                                           |
| `Join(left_node, right_node, left_on, right_on)`                                 | Relational equi-join: yields `{**left, **right}` where `left[left_on] == right[right_on]`   | Hash join, no LLM call, section 2.2. Blocks on the right side only; streams the left side.                                                                           |
| `Project(columns, child)`                                                        | Keeps only the given columns                                                                |                                                                                                                                                                      |
| `Limit(num_rows, child)`                                                         | Takes at most `num_rows` rows, using `itertools.islice`                                     | Stops pulling rows from `child` after enough rows.                                                                                                                   |
| `Count(child, output_column="count")`                                            | Counts rows, returns 1 row                                                                  | **Blocking**: must read all of `child` before returning.                                                                                                             |
| `GroupBy(group_columns, child, row_count_column="row_count")`                    | Groups rows by `group_columns` and yields one row per group with its row count (`COUNT(*)`) | **Blocking**: uses `collections.Counter`.                                                                                                                            |
| `OrderBy(sort_column, child, descending=False)`                                  | Sorts all rows of `child` by `sort_column`                                                  | **Blocking**: Python `sorted()` (stable: ties keep input order).                                                                                                     |

`sem_score` is an empty stub, and the `embedding` join strategy is not implemented.

### 2.1 `Rowracle` (`api/rowracle.py`)

A frozen dataclass holding a plan node, the client and the output column names. Every method wraps the
node and returns a new `Rowracle`, so nothing runs until `execute()` (lazy evaluation).

```python
result: pd.DataFrame = (
    Rowracle.from_frame(reviews, client)
    .where("id = 'taken_3'")
    .sem_filter("The review is clearly positive: {reviewText}")
    .count("positive_review_cnt")
    .execute()
)
```

- Methods: `from_frame`, `where`, `sem_filter`, `sem_map`, `sem_join`, `join`, `project`, `limit`, `count`,
  `group_by`, `order_by`, `execute`.
- `sem_join(join_data, join_prompt, verify=True, strategy=AUTO)` is the semantic join; `join(other, left_on, right_on)`
  is the relational one.
- `where` adds a `Filter` node and may be called anywhere; `execute()` runs the optimizer (section 2.3).
- Column names in instructions, join prompts and relational arguments are checked while the plan is
  built, so a typo costs no request. `where` column names are checked too, ignoring case.
- An empty result keeps its column names.
- `execute(optimize_joins=True)` lets the model choose the settings of text x image joins (section 2.4).
- Limits: input is a DataFrame only (no file loader); no cost/quality policy.

### 2.2 Relational join (`Join`, `Rowracle.join`)

An inner equi-join, run as a **hash join**: read the right side once into a dictionary `key -> rows`
(build), then stream the left side and look each key up (probe).

```python
roles.where("Role = 'Bob Whitewood'")
.join(texts, left_on="Title", right_on="title")
.sem_map("Extract the director name from the following movie description: {text}",
         {"director": "name of the director"})
.project("director")
.execute()
```

(This is `benchmark/mmqa_q1_reljoin.py`.)

- Cost grows with left rows + right rows, not with their product, and each side is read once, so a
  semantic sub-plan under a join is never re-run.
- Output follows the order of the left side. Because the left side streams, a `Limit` above the join can
  stop early; the right side is always read in full, so put the smaller input on the right.
- A missing key (`None`, `NaN`) matches nothing, as in SQL.
- `Rowracle.join` rejects an unknown key, and a column name that both sides have (unless it is the key,
  `left_on == right_on`, which is then kept once), while the plan is built.
- Not supported: outer joins, several key columns, non-equality conditions.

### 2.3 Predicate pushdown (`plan/optimizer.py`)

`execute()` rewrites the plan before running it, so relational filters run before semantic operators.

| Node under the `Filter`           | Rule                                                        |
| --------------------------------- | ----------------------------------------------------------- |
| `TableScan`                       | merged into `where`                                         |
| `SemFilter`, `OrderBy`, `Project` | pushed below                                                |
| `Filter`                          | pushed below, so a filter that cannot move blocks no other  |
| `SemMap`                          | pushed below unless it reads a column the map creates       |
| `Join`, `SemJoin`                 | pushed into the side that has all the columns it reads      |
| `Limit`, `Count`, `GroupBy`       | stays above, the result would change                        |

Limits: one rule only. No join or filter reordering, no selectivity or cardinality estimates, and a
condition on the key of a `Join` is pushed into one side only.

### Vocabulary

- **Predicate pushdown**: push the filter condition down to the lowest possible layer (SQL) so the LLM only processes the remaining rows.
- **Early stopping**: stop calling the LLM as soon as the node above (for example `Limit`) has enough data.
- **Blocking node**: a node that must read all of its input before returning the first result (`SemJoin`, `Count`, `GroupBy`, `OrderBy`; `Join` blocks on its right input only).

### 2.4 Join settings chosen by the model (`plan/join_selector.py`, opt-in)

```python
result = left.sem_join(images, "Is {Airline} shown? {uri:image}").execute(optimize_joins=True)
```

- `enable_join_selection` marks every `SemJoin` with strategy `AUTO`. The choice is made while the plan runs, when the
  rows of both sides exist.
- It applies to one text column x one image column. The model sees the condition, statistics of both tables (and of the local model, if any), 5 labels and 2 images
  and returns `strategy` (`image_caption` or `classify`) and `top_k` (5, 10, 20 or no SigLIP).
- Verify follows a fixed rule: on after `image_caption`, off after `classify`. The model's `verify` answer is ignored.
- Why a rule, on 9 joins ([results](../examples/bench/results.md)): with the current prompt (v3), letting the model
  choose verify gives mean F1 0.919 for 0.143 USD and 1,403 calls; the rule gives 0.910 for 0.116 USD and 1,138 calls. So
  the rule is cheaper, not more accurate. With the older prompt (v2) it was also more accurate (0.907 against 0.873). The
  rule was written after seeing these joins, so it is not tested on unseen ones.
- It costs one request per join, with reasoning effort `high`. An unusable answer keeps the `AUTO` defaults.
- A strategy chosen by the caller is kept, and `verify=False` stays off.
- On the handout queries it changes only MMQA q2a and q7: it chose `image_caption` with `top_k` 5 in all 6 runs, at
  62% and 35% lower cost than `AUTO` and about the same F1
  ([3 runs](../examples/bench/results.md#join-optimizer-on-the-nine-handout-queries-2026-12-30)).
- **Off by default**: on unseen joins a fixed `classify` setting scored higher ([join-selector-plan.md](join-selector-plan.md)).

## 3. Parallel `SemFilter` and `SemMap` (sliding window)

- At most **20 requests at the same time** in the whole process: a semaphore in `llm/client.py` (`MAX_CONCURRENT_REQUESTS`, equal to the proxy limit) covers chained nodes too. Each node has one `ThreadPoolExecutor` of 20 threads.
- **Sliding window** = always keep a window of 20 requests in flight; when the request at the head of the queue finishes, return its row and
  load a new row. This differs from a _batch barrier_ (wait for the whole batch, even the slowest request, before moving to the next batch).
- Results come back in **exactly the input row order**, no matter which request finishes first (tested by `test_kept_rows_keep_input_order`).
- The DataFrame operators `sem_filter`, `sem_classify` and `sem_join` also send up to 20 requests at
  once, keeping row order. `sem_map` does too.
- A lock per distinct request stops two threads from paying for the same request.
- With `batch_size=1`, exactly one call per row on clean answers (`test_one_call_per_row`).
- Measured gains of parallel requests depend on proxy load: about 8x to 10x on 2026-12-25, much less on
  2026-12-27 (`examples/bench/`). On a 40-row Animals sample 10 workers were already saturated.
- **Row goal** for `Limit`: the optimizer passes `num_rows` down as `row_goal`. The node starts with just enough batches and doubles
  them each round, up to the full window. `LIMIT 5` over 1000 rows that all pass sent 5 rows at size 1 and 10 rows at size 10,
  instead of 24 and 200 before (offline probe). It never changes the result, only how many requests are sent ahead.

## 4. Semantic operators (`sem_ops/`)

### Shared helpers

- `common.py`: `parse_claim` (instruction to claim and image columns), `text_line`, `build_messages` (one row),
  `build_batch_messages` (several rows), `complete_with_retry` (the only retry loop), `parse_items`.
- `batch.py`: `run_parallel` (thread pool) and `run_in_batches` (split, ask, retry, fall back to single rows). A single batch, as
  a plan node sends it, runs without a second pool; only the fallback opens one, to ask about its rows in parallel.
  An operator supplies its prompts, its parser and how to handle one row.
- `plan/operators/semantic/window.py`: `stream_batches`, the sliding window of `SemFilter` and `SemMap`.
- `batch_size=1` sends the one-row prompts, so its requests match older cached and measured ones.

### Instruction syntax

Columns are mentioned in curly braces:

```text
"Is this review clearly positive? Review: {reviewText}"
"Does this image contain a zebra? {ImagePath:image}"
```

- `{column_name}` is a text column; `{column_name:image}` is a column holding an **image file path**.
- Only the mentioned columns are sent to the model. This way label columns (for example `Species`, `brandName`) never leak.
  An instruction may only mention columns that `TableScan` selected.
- `str.format` is not used, so real curly braces such as `{"stars": 5}` in an instruction cause no error.
- In the "claim" sentence sent to the model, `{column}` is replaced by the column name, while `{column:image}` is **removed entirely** (replaced by an empty string),
  so that a column name such as `ImagePath` does not leak into the claim. With two or more image columns
  the claim says `image 1`, `image 2` instead, in the order the instruction names them.

### `sem_filter(df, instruction, client, batch_size=1)`

- For each row: sends the system prompt "Answer with exactly one word: True or False" together with the context and the claim.
- `parse_bool_answer`: takes the answer, `strip().lower()`, drops a trailing period. Returns True for `true`, False for `false`, and None for anything else.
- `complete_bool`: a None answer is sent back with the reminder "Answer with exactly one word: True or False." and retried, at most `1 + MAX_RETRIES` = 6 calls. After that the row is dropped and a warning is logged.
- Returns the rows whose result is True.
- With `batch_size` above 1, one request judges several rows and answers with a JSON object of item number to
  true/false (reasoning effort fixed to `low`). An unusable answer is retried, then the rows of that batch are judged one by one;
  a batch rejected with HTTP 400 goes to single rows directly.
- `Rowracle.sem_filter(instruction, batch_size=...)` passes it to the `SemFilter` node, which groups the child rows into
  batches. The full window holds 20 batches (see the row goal in section 3 for `Limit`).
  Movie Q3 uses `batch_size=10`; the default stays 1.
- Measured at size 10 (`examples/bench/results.md`): Movie Q3 cost 45-48% of size 1 with the same F1; on the images of
  Animals Q1 it saved nothing.

### `sem_map(df, instruction, client, output_columns, batch_size=1)`

- `batch_size` above 1 asks for one JSON object per item. On Ecomm Q3 (200 rows) batch 10 kept the quality and was
  faster, but still cost 75% of batch 1 (`examples/bench/results.md`). The default stays 1.
- `output_columns = {new_column_name: description}`; the model is asked to return **one JSON object** with exactly those keys.
- Strips a ` ```json ` code fence if present (`strip_code_fence`).
- **Retry on broken JSON** (`complete_json`): at most `1 + MAX_RETRIES = 6` calls. On each retry it appends the bad answer
  and the request "Return only a JSON object with the keys [...]" to the conversation, so **each attempt has a different cache key**
  (test: `test_each_retry_request_has_a_new_cache_key`). When the attempts run out and it is still broken, every key gets `None` and the pipeline moves on.
- An output column with the same name as an input column replaces that column. The input data is not modified (`test_sem_map_does_not_modify_input`).

### `sem_classify(df, instruction, labels, client, output_column="label", batch_size=1)`

- `batch_size` above 1 asks for one label per item. Tested offline only: no cost or quality measured yet.
- Assigns each row one label from a list of strings, or `None` if no label fits.
- Asks for `{"label": ...}` through `complete_json`; matching ignores case and outer spaces.
- Up to 20 requests at once; input order and index are preserved.

### `sem_join(left_df, right_df, condition, client, strategy=AUTO, verify=True, use_prefilter=True, top_k=None)`

- The condition must name at least one column of each side; column names must not be shared.
- **Deduplication**: only the distinct values of the columns named in the condition are judged, then the
  answers are merged back onto all original rows.
- `nested`: one True/False request per distinct (left, right) pair, through `sem_filter`.
- `classify`: one side is a single text column (the labels) and the other holds images. Each distinct
  image is asked once, with up to `LABELS_PER_CALL = 50` candidate labels, and answers true or false
  for **each** candidate, so an image can match several labels or none. Longer lists are split. The value
  50 is a guess; other values have not been compared in this version.
- `AUTO` picks `image_caption` for one text column against one image column: caption each image
  once, match captions with labels as text, then verify on the image. Up to 500 (label, caption)
  pairs are matched one by one, more are batched 50 labels per request. Otherwise it picks
  `classify` when it is possible and needs fewer requests, else `nested`.
- `verify=True` (default): every pair that `classify` or `image_caption` returned is asked again on its own with `sem_filter` and the
  same condition. It can only remove pairs. It does nothing for `nested`, which already asks per pair.
  It costs one call per matched pair: cheap when few pairs match, up to about double when most items
  match something. `verify=False` turns it off.
- `embedding` raises `NotImplementedError`.

### Local image prefilter for joins (SigLIP, `sem_ops/siglip_prefilter.py`)

**SigLIP** (`google/siglip-base-patch16-224`) is a model that scores how well a text and an image, or two
images, fit together. It runs on the local machine, so ranking costs no API money. In a text-to-image join,
before the LLM sees anything, `sem_join` ranks all images against each label and keeps the union of the
best **K = 10** per label, for every strategy. All other images are dropped. `top_k` changes K and
`use_prefilter=False` turns the prefilter off; the join selector (section 2.4) uses both.

```text
labels × images  →  SigLIP: top 10 per label  →  caption  →  match as text  →  verify (image_caption)
                                              →  classify / nested  →  verify (classify only)
images × images  →  no prefilter  →  nested on every pair
```

- **Automatic by default.** It is used when one side is exactly one text column and the other side has exactly one
  image column (`{col:image}`), alone or next to text columns. Text joins and image × image joins never load it.
- It runs after the strategy is chosen and before any request, so it also shrinks a forced `nested` join.
- **Optional dependency**: `uv sync --extra siglip` (torch, transformers, sentencepiece,
  protobuf). A plain `uv sync` removes them again. If the model cannot be loaded (`ImportError`,
  `OSError`), a warning is logged and the join runs without the prefilter.
- The model is loaded once per process. The first run downloads it from Hugging Face; after that,
  `export HF_HUB_OFFLINE=1` stops it from contacting the hub.
- Transparent images are placed on white first, so that dark logos stay visible.
- **SigLIP sees the values, not the condition.** For `"... the logo of the airline {Airlines}"` it
  compares each image with the airline name only. This assumes the condition means "the image shows the
  label". For a negation ("does **not** show") or a property unrelated to the label's appearance, it can
  drop the true matches.
- **At most K images per label are sure to survive.** A label that truly matches more than K images can
  lose some (an image can still be kept through another label).
- Text is truncated to the model's limit of 64 tokens.
- Only joins use it; `sem_filter` and `sem_map` do not.

Measured effect: [../examples/bench/results.md](../examples/bench/results.md).

## 5. Image support (image modality)

- The **`{column:image}` marker** decides which column is an image. The decision belongs to the query writer; it is not guessed from the values.
- Images are sent as **base64 data URLs** in the message `content` (`image_url`). The proxy accepts this format
  (Animals Q1 was run for real with 200 images).
- **Downscale before sending**: the longest side is at most `IMAGE_MAX_SIDE = 960` px, keeping the aspect ratio (`cv2.INTER_AREA`),
  never enlarging; always re-encoded as JPEG quality 90. Reason: measured on 40 rows, 960 px was about 55% faster
  with unchanged accuracy.
- **Check before calling the LLM**: `validate_image_columns(df, image_columns)` walks every image cell before the plan runs, to
  avoid spending money and only then finding a bad row. Animals Q1 calls this function. The nodes (`SemFilter`) do not call it themselves; they check
  each row when they reach it.
- A message with images has `content` as a list `[text part, image parts...]`; a text-only message is still a plain string,
  so text-only prompts do not change.
- **An image column never falls back to text**: if the image cannot be read, an error is raised and the path is not sent as text
  (because then the model would answer without seeing the image, and nobody would know).

## 6. `LLMClient` (`llm/client.py`)

- The only path to the API proxy: `complete(messages) -> str`, records `stats` (number of calls, tokens, cost).
- `stats` is updated under a `threading.Lock`, because `SemFilter` calls from several threads.
- The cache is handled by the course helper `execute_chat_completions_request`; the key is the SHA-256 of the request JSON, stored in
  `src/rowracle/utils/openai_cache/`. A cached response still carries `usage`, so a re-run reports the same cost.
- A dropped connection or a timeout is retried (3 attempts in total, waiting 1 s and 2 s); an HTTP error
  is not.
- **Reasoning effort is chosen by text length** (images not counted): under 100 characters `none`, under 1000 `low`, otherwise `medium`.
- Proxy-specific parameters: `max_completion_tokens` (not `max_tokens`), `temperature = 1`, `reasoning_effort`.
- Empty `content` (`None`, for example when tokens run out) → returns an empty string.
- `config.yaml`: `model: gpt-6-luna`, `temperature: 1`, `max_tokens: 4096`, `cache: true`, `debug: false`.
  `cache: false` is not supported and raises `NotImplementedError`.
- `setup_logging(config)` turns on DEBUG logging when `debug: true`.

## 7. Benchmark framework (`benchmark.py` and `benchmark/`)

- `QueryBenchmark` is the base class following the **template method** pattern: `run()` fixes the order (read config, create client, `load_data`,
  timed `run_plan`, `evaluate`, `report`), and subclasses write only the query-specific steps.
- `benchmark/` has one file per handout query (`movie_q1`, `movie_q3`, `ecomm_q1`, `ecomm_q3`, `mmqa_q1`,
  `mmqa_q2a`, `mmqa_q7`, `animals_q1`, `animals_q10`), plus `mmqa_q1_reljoin`, which is MMQA q1 written with
  `Rowracle.join` instead of a DuckDB view. All call the real API.
- Shared scoring functions: `relative_error` (for COUNT), `precision_recall` (for filter/list), `connect_with_tables`.
- `QueryBenchmark.print_footer()` always prints `time=...s` followed by `client.stats` (the old `show_time` toggle was removed).
  A run answered from the API cache prints a time near zero, which is not a speed measurement.
- Metric type per SemBench: Movie Q3 and Animals Q1 use relative error (Q1 also writes a mismatch CSV so precision/recall can be checked);
  Animals Q10 is scored all-or-nothing (exact match against tied gold top stations); filter/list queries use precision, recall, F1; E-Commerce q3 uses the adjusted rand index.
- Animals Q1 also writes `logs/animals_q1_mismatches.csv` (each wrong image, with the error type `false_positive` or `false_negative`);
  the `logs/` directory is already in `.gitignore`.
- Every run uses a new, empty API cache (`USE_CACHE=1` reads the project cache instead) and appends one row
  to `benchmark/csv/<name>.csv`; `RUN_LABEL` tags the row and `variant` separates plans of one query.
  `OPTIMIZE_JOINS=1` turns the join selector on in `mmqa_q2a` and `mmqa_q7`.
- How to run one query (needs VPN and `.env`): `uv run --env-file .env python -m benchmark.movie_q1`.

## 8. Test suite (offline, no API cost)

`uv run python -m pytest` → **294 tests pass** (26 files, run with the `siglip` extra installed). Without
the extra, `sem_ops/test_siglip_prefilter.py` is skipped, as in CI. Test groups:

| File (under `tests/`) | Count | Checks |
| --- | ---: | --- |
| `api/test_rowracle.py`  | 45 | `Rowracle` methods, column names, errors before any call |
| `api/test_rowracle_join.py`  | 6 | `Rowracle.join` |
| `api/test_rowracle_batching.py`  | 7 | `batch_size` on `Rowracle`: requests, values kept as they are, one thread pool |
| `plan/test_optimizer.py` | 6 | filter pushdown rules, requests saved |
| `plan/test_join_selector.py` | 17 | join selector: chosen settings used, verify rule, rejected answers, what the model sees |
| `plan/relational/test_join.py` | 7 | relational `Join` node |
| `plan/relational/test_group_by_and_order_by.py` | 9 | `GroupBy`, `OrderBy`, the Q10 relational chain |
| `plan/semantic/test_sem_filter.py` | 10 | `SemFilter` over a scan, order, `Count`, early stop |
| `plan/semantic/test_sem_map.py` | 2 | `SemMap` over a scan and below `Limit` |
| `plan/semantic/test_sem_join.py` | 11 | nested `SemJoin`, pair order, empty sides, rejected inputs |
| `sem_ops/test_sem_filter.py` | 4 | retries, dropping a row with a warning |
| `sem_ops/test_sem_map.py` | 19 | columns, JSON parsing, retries, images, parallel rows |
| `sem_ops/test_sem_classify.py` | 35 | label matching, retries, `None`, empty input, images |
| `sem_ops/test_batching.py` | 16 | batched filter, map and classify: order, fallback, images, rejected batch |
| `sem_ops/test_parse_answers.py` | 14 | True/False and batch answer parsing |
| `sem_ops/test_complete_json.py` | 6 | retry conversation and cache keys |
| `sem_ops/test_image_columns.py` | 13 | image markers, what is sent, rejected values |
| `sem_ops/test_validate_image_columns.py` | 5 | validation before any call |
| `sem_ops/test_encode_image.py` | 6 | JPEG data URL and downscaling |
| `sem_ops/test_siglip_prefilter.py` | 8 | SigLIP ranking logic (`keep`) with a fake model |
| `sem_ops/sem_join/test_strategies.py` | 7 | strategy choice and rejected input |
| `sem_ops/sem_join/test_classify.py` | 11 | classify strategy, several labels per image, long lists, `verify` |
| `sem_ops/sem_join/test_image_caption.py` | 7 | captions, `unknown`, match step |
| `sem_ops/sem_join/test_prefilter.py` | 9 | prefilter inside text-image joins, with a fake prefilter; image-image joins skip it |
| `llm/test_client_retry.py` | 7 | retry on connection errors |
| `test_benchmark.py` | 7 | step order, printed time, scoring functions, run records |

`FakeClient` (`tests/support/fake_clients.py`) records every request and stands in for the real API. The folders under
`tests/` follow the package layout; see [../tests/README.md](../tests/README.md).
`conftest.py` turns the prefilter off in all tests, so no test loads the real model.
