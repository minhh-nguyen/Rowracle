# Rowracle (Row Oracle)

Lab repository for **Part 2: System Implementation** of the AIDM course at
TU Darmstadt. The goal is to build a **general semantic query processing engine**
that executes [SemBench](https://sembench.github.io/SemBench/) queries with
LLM-backed semantic operators, then to improve the trade-off between result
quality, latency, and cost.

All 9 handout queries in `docs/SemBench Queries.pdf` have runnable plans in `benchmark/`.

| Read this                                              | For                                |
| ------------------------------------------------------ | ---------------------------------- |
| [docs/progress.md](docs/progress.md)                   | status, open issues, next steps    |
| [examples/bench/results.md](examples/bench/results.md) | measured quality, cost and latency |
| [docs/features.md](docs/features.md)                   | what the engine does               |
| [docs/edge-cases.md](docs/edge-cases.md)               | behaviour in special situations    |

## How it works

A query is built as a tree of operators. Building it sends no request; `execute()` pulls rows through the
tree, and only the semantic operators call the model.

```mermaid
flowchart TB
    Q["benchmark/*.py<br/>one file per handout query"] --> API["Rowracle (api/)<br/>chainable, lazy, checks column names"]
    API --> PLAN["plan/operators/<br/>tree of relational and semantic nodes"]
    Q -. "some queries skip Rowracle" .-> PLAN
    PLAN --> REL["relational nodes<br/>scan, join, project, limit,<br/>count, group by, order by"]
    PLAN --> SEM["semantic nodes<br/>SemFilter, SemMap, SemJoin"]
    REL --> DB[("DuckDB<br/>tables registered from pandas")]
    SEM --> OPS["sem_ops/<br/>prompts, thread pool, join strategies"]
    OPS --> LLM["llm/client.py<br/>reasoning effort, retries, cost"]
    LLM --> CACHE[("request cache")]
    LLM --> PROXY["TU Darmstadt API proxy"]
    OPS -. "image joins only" .-> SIGLIP["local SigLIP prefilter"]
```

### One query, step by step

"How many reviews of the movie `taken_3` are clearly positive?"

```python
client: LLMClient = LLMClient(load_config())
reviews: Rowracle = Rowracle.from_frame(reviews_frame, client)
result: pd.DataFrame = (
    reviews.where("id = 'taken_3'")
    .sem_filter("The review is clearly positive: {reviewText}")
    .count("positive_review_cnt")
    .execute()
)
```

The plan this builds, read from the bottom up:

```text
Count(positive_review_cnt)
  └─ SemFilter("... {reviewText}")        one request per row
       └─ TableScan(where id = 'taken_3')  relational filter runs in DuckDB, free
```

`where()` may be called anywhere: the optimizer pushes it as far down as the result allows, so rows are
dropped before they cost a request.

### Operators

Every node is an iterator of rows (the Volcano model), so nodes compose freely.

| Node                          | `Rowracle` method                | Rows                                 | Requests                  |
| ----------------------------- | -------------------------------- | ------------------------------------ | ------------------------- |
| `TableScan`                   | `from_frame`                     | streams                              | none                      |
| `Filter`                      | `where(condition)`               | streams                              | none                      |
| `SemFilter`                   | `sem_filter(instruction)`        | streams, up to 20 requests in flight | one per `batch_size` rows |
| `SemMap`                      | `sem_map(instruction, outputs)`  | streams, up to 20 requests in flight | one per `batch_size` rows |
| `SemJoin`                     | `sem_join(other, condition)`     | waits for both inputs                | depends on the strategy   |
| `Join`                        | `join(other, left_on, right_on)` | relational hash join on one key      | none                      |
| `Project`                     | `project(*columns)`              | streams                              | none                      |
| `Limit`                       | `limit(n)`                       | stops pulling after `n` rows         | none                      |
| `Count`, `GroupBy`, `OrderBy` | `count`, `group_by`, `order_by`  | wait for their input                 | none                      |

Instructions name columns in braces: `{text}` for a text value and `{uri:image}` for an image path.
`sem_filter` and `sem_map` take `batch_size` (default 1, one request per row). Larger batches save the repeated
instruction: size 10 cut the cost of Movie Q3 to about half, saved 25% on E-Commerce Q3 and nothing on images
([results.md](examples/bench/results.md)).

A `limit` tells the `SemFilter` and `SemMap` below it how many rows it needs: they start with just enough requests
and double them each round. A filter that keeps few rows can still pay for up to 20 × `batch_size` rows too many.

### Semantic join

`sem_join` compares only the distinct values that the condition reads, then merges the matches back into
the full tables. `AUTO` chooses a path by which side holds images:

```mermaid
flowchart TB
    IN["sem_join(left, right, condition)"] --> PAIRS["distinct value pairs"]
    PAIRS --> KIND{"what does the<br/>condition read?"}

    KIND -- "text x text" --> TT["nested<br/>one text request per pair"]
    KIND -- "one image column x<br/>one image column" --> II["nested<br/>one request per pair, two images"]
    KIND -- "anything else" --> REST["nested<br/>one request per pair"]
    KIND -- "one text column x<br/>columns with an image" --> PRE["if there is exactly one image column<br/>and SigLIP loads: keep the<br/>top images per label"]

    PRE -- "one item column,<br/>an image" --> CAP["image_caption<br/>caption each image,<br/>then match captions with labels"]
    PRE -- "several item columns,<br/>2+ labels" --> CLS["classify<br/>per item: which of these labels?"]
    PRE -- "several item columns,<br/>1 label" --> ONE["nested<br/>one request per pair"]

    CAP --> CHECK{"verify?"}
    CLS --> CHECK
    CHECK -- "True (default)" --> VERIFY["ask again on the original pair"]
    CHECK -- "False" --> OUT["merge with both tables"]

    TT --> OUT
    II --> OUT
    REST --> OUT
    ONE --> OUT
    VERIFY --> OUT
```

| Condition reads                                                 | `AUTO` picks    | SigLIP                   | Verify | Requests (N, M = distinct values)       |
| --------------------------------------------------------------- | --------------- | ------------------------ | ------ | --------------------------------------- |
| text x text                                                     | `nested`        | no                       | no     | N x M                                   |
| one image column x one image column                             | `nested`        | no                       | no     | N x M, two images                       |
| one text column x one image column                              | `image_caption` | yes                      | yes    | images + match + matched pairs          |
| one text column x several item columns with an image, 2+ labels | `classify`      | yes, if one image column | yes    | per item and 50 labels, + matched pairs |
| one text column x several item columns with an image, 1 label   | `nested`        | yes, if one image column | no     | one per item                            |
| anything else, e.g. two text columns x one image column         | `nested`        | no                       | no     | N x M                                   |

"Text x image" means that one side is exactly one text column (the labels).

Limits:

- `nested` grows with N x M: 100 x 100 distinct values are 10,000 requests. The `embedding` strategy that
  would narrow text pairs is not implemented.
- An image x image join asks about every pair, without a prefilter: 100 x 100 images are 10,000 requests. A
  SigLIP pair filter was tried and removed because it lost too many true pairs (`docs/progress.md`).
- In an image x image join the claim names the images "image 1" and "image 2" instead of the columns, so an
  ordered condition ("{a:image} is larger than {b:image}") says which image is which. The effect on accuracy
  is not measured.

`image_caption` in three steps:

1. **Caption:** one request per image. An image of the wrong kind, or with nothing that identifies it,
   becomes `unknown` and is dropped.
2. **Match:** captions against labels as text. Up to 500 pairs are asked one by one, more are batched
   50 labels per request.
3. **Verify:** every matched pair is asked once more on the original image with the original condition.

`execute(optimize_joins=True)` is opt-in: one extra request per text x image join lets the model choose the
strategy and the SigLIP `top_k` ([features.md](docs/features.md), section 2.4).

The caption prompt and the limit of 500 were chosen on MMQA q2a and q7, so treat them as tuned on those two
queries. A strategy can be forced, for example
`sem_join(images, condition, strategy=JoinStrategy.CLASSIFY, verify=False)`. `embedding` is not
implemented.

### Model requests

Every request goes through `LLMClient.complete()`:

- reasoning effort follows the length of the text in the request: `none` below 100 characters, `low` below
  1000, `medium` otherwise (images are not counted);
- a dropped connection is retried, at most 3 tries in total;
- calls, tokens and cost are summed in `client.stats`;
- identical requests are cached (see [API proxy and models](#api-proxy-and-models)).

### Benchmarks

Each file in `benchmark/` subclasses `QueryBenchmark` and supplies four steps: `load_data`, `run_plan`,
`evaluate` and `format_metrics`. The base class creates the client, times the plan, prints quality, calls
and cost, and appends one row to `benchmark/csv/`. A benchmark run starts with an empty temporary cache,
so it pays for its requests; set `USE_CACHE=1` to reuse the project cache.

## Current status

| Area                              | State                                                                       |
| --------------------------------- | --------------------------------------------------------------------------- |
| Handout queries                   | All 9 have plans; three run on a small sample                               |
| Semantic operators                | filter, map, join, and `sem_classify` (no plan node); `sem_score` is a stub |
| Chainable Python API (`Rowracle`) | DataFrame input only, no file loader; used by 5 of the 9 handout queries    |
| Weak queries                      | Animals Q10 (wrong station), Movie Q3 (low recall)                          |
| Optimizer                         | Predicate pushdown; opt-in LLM choice of text x image join settings         |
| Cost/quality policy, SQL          | Not started                                                                 |

![Precision, recall, F1, cost and time per query](benchmark/plot/overview.png)

Means of 6 runs per plan (3 for Movie Q3; 2026-12-29, `gpt-6-luna`, empty cache). The image joins reach F1 0.93
(q2a) and 0.98 (q7), but both queries were used to tune them. The weak queries are Animals Q10 (right station in
3 of 6 runs, 4 of 15 together with 2026-12-28 and 2026-12-30) and Movie Q3 (recall 0.60).
Numbers, evaluation and a comparison with LOTUS, Palimpzest, ThalamusDB and BigQuery are in
[examples/bench/results.md](examples/bench/results.md).

## Requirements and setup

- Python 3.12 or newer (`uv` provisions 3.12 from `.python-version`)
- [uv](https://docs.astral.sh/uv/)
- Access to the TU Darmstadt API proxy from eduroam or VPN
- `AIDM_USER` secret from Moodle
- SemBench submodule

```bash
git submodule update --init --recursive
uv sync --extra siglip     # create .venv, install the package, dev deps and the local image model libraries
cp .env.example .env       # fresh clone only; then set AIDM_USER
```

The `siglip` extra (torch, transformers) is only needed for the image prefilter of semantic joins; without
it the join still runs and logs a warning. The model is downloaded from Hugging Face on the first image join
(about 1.5 GB in the local cache here); afterwards `export HF_HUB_OFFLINE=1` stops it from contacting the hub.

`AIDM_USER` is required by the API proxy. `.env` is loaded explicitly with
`--env-file .env`; it is git-ignored and must never be committed.

## Usage

```bash
uv run --env-file .env python -m benchmark.movie_q1   # one benchmark query (real requests)
uv run python -m pytest                               # offline tests
sh scripts/usage.sh                                   # remaining monthly budget
```

`uv run rowracle` only prints a greeting, and `python -m rowracle` does not work
(no `__main__.py`). The list of queries is in [benchmark/README.md](benchmark/README.md).

## API proxy and models

Endpoints:
`/budget`, `/chat_completions`, `/embeddings`. The proxy allows at most **20
concurrent workers**.

| Model                    | Input USD / 1M | Cached input USD / 1M | Output USD / 1M |
| ------------------------ | -------------: | --------------------: | --------------: |
| `gpt-6-luna`             |           0.10 |                  0.01 |            0.50 |
| `gpt-6.1-terra`          |           1.00 |                  0.05 |            5.00 |
| `gpt-6.1-sol`            |           2.00 |                  0.10 |           10.00 |
| `text-embedding-3-small` |           0.02 |                     — |               — |
| `text-embedding-3-large` |           0.13 |                     — |               — |

These are the prices in the course reference script. Cache writes are billed at
1.25x the input price. Prompts above 272,000 tokens are billed at 2x input and
1.5x output. Local models (for example SBERT embeddings) are allowed.

Requests are cached by a SHA-256 hash of the request JSON in
`src/rowracle/utils/openai_cache/` (git-ignored), so identical requests are free after the
first call. Deleting the cache forces new paid requests. The course reference script is
`src/rowracle/utils/how_to_use_api_proxy.py`.

## SemBench

SemBench is included as a pinned git submodule. Its README is the source of
truth for dataset setup, runner interfaces, and evaluation:

- Paper: <https://arxiv.org/abs/2511.01716>
- Website: <https://sembench.github.io/SemBench/>
- Repository: <https://github.com/SemBench/SemBench>

SemBench has its own isolated environments. Do **not** run it with this
project's `.venv` (it fails on missing `dotenv`); use its setup instead:

```bash
bash SemBench/scripts/setup_envs.sh
source SemBench/.venvs/sembench/bin/activate
```

`setup_envs.sh` installs the orchestrator and all supported systems; pass system
names (for example `bash SemBench/scripts/setup_envs.sh lotus palimpzest`) to
install a subset. SemBench downloads datasets on demand and builds the
multi-modal databases for the chosen scale factor. A typical run:

```bash
python3 SemBench/src/run.py \
  --systems lotus \
  --use-cases movie \
  --queries 1 3 \
  --model gemini-2.5-flash \
  --scale-factor 2000
```

Your own engine can reuse SemBench's data, queries, and evaluation logic without
using its runners.

### Query locations

Most scenarios store BigQuery-style queries under:

```text
SemBench/files/<scenario>/query/bigquery/Q*.sql
```

with `natural_language/` siblings, and `gold_sql/` where available (Movie,
Animals, Medical). **MMQA** has no `gold_sql/` directory; **Cars** has no `data/`
directory in this checkout.

E-Commerce is the exception: its queries are TOML files under
`SemBench/files/ecomm/queries/q*.toml`. Each has a `[metadata]` section
(`query_id`, `modalities`, `required_operators`, `description`), a `[definition]`
section (`natural_language`, `sql`, `ground_truth`, `accuracy_metric`), and
system-specific dialects under `queries/dialects/`. Its SQL uses
`SEM_FILTER('...', productDescriptors:description)` instead of `AI.IF(...)`.

Current counts in the submodule: Movie 10, Animals 10, MMQA 16, E-Commerce 14
TOML files, Cars 10, Medical 12.

The BigQuery files are **Jinja templates** with placeholders such as
`<<connection>>`, `<<query_id>>`, `<<thinking_budget>>`, and `<<other_params>>`
that the SemBench runner fills in. A custom engine must replace them or ignore
them consistently.

Example semantic filter (Movie Q1):

```sql
SELECT reviewId
FROM movie.reviews AS r
WHERE AI.IF(('Determine if the following movie review is clearly positive, review: ', r.reviewText))
LIMIT 5;
```

Example cross-modal filter (Animals Q10):

```sql
SELECT City AS city, StationID AS stationID
FROM animals_dataset.image_data_mm
WHERE AI.IF(('Does this image contain a zebra?', image))
GROUP BY city, stationID
ORDER BY COUNT(*) DESC
LIMIT 1;
```

`SemBench Queries.pdf` is a 4-page sample handout, not the full benchmark. It
walks through Movie Q1/Q3 and Animals Q1/Q10 (positive-review filtering,
counting, zebra-image counting, and grouping by city/station). The full query set
is in the submodule; the course query list is on Moodle.

## Repository map

```text
src/rowracle/
    api/rowracle.py          # Rowracle: the user-facing query API
    plan/operators/
        base.py              # Row and the Node interface
        relational/          # TableScan, Filter, Join, Project, Limit, Count, GroupBy, OrderBy
        semantic/            # SemFilter, SemMap, SemJoin, window.py (sliding window)
    plan/optimizer.py        # predicate pushdown
    plan/join_selector.py    # opt-in: the model chooses the settings of a text x image join
    plan/type.py             # JoinType enum
    sem_ops/
        batch.py             # parallel requests, one row or a batch per request
        common.py            # {col} / {col:image} parsing, image encoding, answer retries
        sem_filter.py        # keep the rows for which a claim holds
        sem_map.py           # add columns the model derives from each row
        sem_join/            # core.py (validate, pick, verify) and one module per strategy
        siglip_prefilter.py  # SigLIP image prefilter (optional extra)
        sem_classify.py      # one label per row
        score.py             # stub
    llm/                     # LLMClient, pricing, reasoning effort levels
    benchmark.py             # QueryBenchmark base class and metrics
    config.py, config.yaml   # model, temperature, max_tokens, cache, debug
    types.py                 # Model enum, Config dataclass
    utils/                   # course API reference script (do not modify)
    api/loader.py, sql/      # planned, empty
tests/                       # offline tests, same layout as src/; support/ holds the fakes
benchmark/                   # one file per query, run_all.sh, csv/ results, plot/ (charts, Pareto sweep)
examples/bench/              # recorded results and analyses
scripts/                     # budget check and tuning utilities
docs/                        # progress, features, edge cases, course PDFs
SemBench/                    # git submodule; do not edit
```

Importable logic belongs in `src/rowracle/`; `benchmark/`, `scripts/` and `examples/` are thin
wrappers around it. `requirements.txt` is generated by `uv export`; edit `pyproject.toml` and `uv.lock`
instead.

## Tests

```bash
uv run python -m pytest
```

All tests are offline and use a fake client. GitHub Actions runs them with `flake8` on pushes and pull
requests to `main`. Use `python -m pytest`, not `uv run pytest`: the `.venv/bin/pytest` shebang can point
at an old checkout path. See [tests/README.md](tests/README.md).

## Pareto sweep

`benchmark/plot/pareto_sweep.py` runs several configurations per query and draws cost-quality Pareto plots.
A sweep sends real requests; runs already in `benchmark/csv/pareto.csv` are skipped.

```bash
uv run python -m benchmark.plot.pareto_sweep --plot-only          # redraw, no requests
uv run --env-file .env python -m benchmark.plot.pareto_sweep      # run missing configurations
```

## Optimization directions

The course grades both execution and optimization. Useful starting points:

- **Operator-level:** batch prompts, cache repeated subexpressions, route easy
  predicates to `gpt-6-luna`, fuse compatible filters/maps, use lightweight proxy
  models or task cascades with verification.
- **Plan-level:** push relational filters before semantic operators, reorder
  joins, stop early for `LIMIT`/top-k, use cardinality and selectivity estimates,
  and approximate predicates with statistical guarantees.
- **Accuracy/cost trade-off:** measure per-query quality and money/latency, then
  plot the Pareto frontier instead of optimizing a single number.

The `papers/` directory (local only) groups relevant work into benchmarks,
operator-level optimizations, plan-level optimizations, and semantic query
processing engines (LOTUS, Palimpzest, ThalamusDB, and others).

## Ideas

- Few-shot examples in the prompt to improve accuracy.
- Retrieval (text embeddings) to narrow text joins (image joins already use SigLIP) and to pick examples.

## License

Licensed under the [Apache License 2.0](LICENSE).
