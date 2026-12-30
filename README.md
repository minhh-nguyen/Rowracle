# Rowracle (Row Oracle)

Lab repository for **Part 2: System Implementation** of the AIDM course at
TU Darmstadt. The goal is to build a **general semantic query processing engine**
that executes [SemBench](https://sembench.github.io/SemBench/) queries with
LLM-backed semantic operators, then to improve the trade-off between result
quality, latency, and cost.

All 9 handout queries in `docs/SemBench Queries.pdf` have runnable plans in `benchmark/`.

| Read this, in this order                               | For                                       |
| ------------------------------------------------------ | ----------------------------------------- |
| [docs/features.md](docs/features.md)                   | how the engine works                      |
| [docs/join-optimization.md](docs/join-optimization.md) | the main optimization: the image join     |
| [docs/progress.md](docs/progress.md)                   | results per query, open issues            |
| [docs/plan.md](docs/plan.md)                           | what is left to do until the oral exam    |
| [examples/bench/results.md](examples/bench/results.md) | every measurement (look up)               |
| [docs/edge-cases.md](docs/edge-cases.md)               | behaviour in special situations (look up) |

## How it works

A query is built as a tree of operators. Building it sends no request; `execute()` pulls rows through the
tree, and only the semantic operators call the model.

```mermaid
flowchart TB
    Q["benchmark/*.py<br/>one file per handout query"] --> API["Rowracle (api/)<br/>chainable, lazy, checks column names"]
    API -- "execute()" --> OPT["plan/optimizer.py<br/>pushes filters down,<br/>tells semantic nodes how many rows LIMIT needs"]
    OPT --> PLAN["plan/operators/<br/>tree of nodes, rows are pulled from the top"]
    Q -. "3 of the 9 queries build<br/>the nodes by hand" .-> PLAN
    PLAN --> REL["relational nodes<br/>scan, filter, join, project, limit,<br/>count, group by, order by"]
    PLAN --> SEM["semantic nodes<br/>SemFilter, SemMap, SemJoin"]
    REL --> DB[("DuckDB<br/>tables registered from pandas")]
    SEM --> OPS["sem_ops/<br/>prompts, batches, join strategies"]
    SEM -. "on by default,<br/>text x image joins only" .-> SEL["plan/join_selector.py<br/>the model picks strategy and top_k"]
    SEL -. "settings" .-> OPS
    OPS -. "text x image joins only" .-> SIGLIP["local SigLIP prefilter"]
    OPS --> LLM["llm/client.py<br/>at most 20 requests at once,<br/>reasoning effort, retries, cost"]
    SEL --> LLM
    LLM --> CACHE[("request cache")]
    CACHE -- "not cached yet" --> PROXY["TU Darmstadt API proxy"]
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
the full tables. The methods differ in the question they ask the model. Example: which airline does each logo
belong to, with 100 logos and 20 airline names?

| Method          | Question to the model                                                                                             | Requests in the example (without SigLIP)            |
| --------------- | ----------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| `nested`        | "Is this the logo of Delta?", for every pair                                                                      | 100 x 20 = 2,000                                    |
| `classify`      | "Which of these 20 names match this logo?", with the list of names                                                | 100, one per logo                                   |
| `image_caption` | "Which name do you see in this logo?", without the list; then, as text only, "is this caption the airline Delta?" | 100, then text requests to match captions and names |
| `extract`       | Planned, not implemented: ask each row for one attribute, then compare the attributes with pandas                 | one per row of both tables                          |

`classify` and `image_caption` can be followed by **verify**: ask about each match again, on the original image.

`AUTO` picks the method:

```mermaid
flowchart TB
    Q1{{"What are the two sides of the join?"}}
    Q1 -- "text x text" --> TEXT["<b>text x text</b><br/>nested loop join:<br/>ask about every pair"]
    Q1 -- "image x image" --> IMAGES["<b>image x image</b><br/>nested loop join:<br/>ask about every pair"]
    Q1 -- "one text column x image" --> Q2{{"Does the condition ask for a name?<br/>(logo, brand, place)"}}

    Q2 -- "yes: the image shows the name" --> CAPTION["<b>image_caption</b><br/>read the name, then compare names"]
    Q2 -- "no: a value from a small set<br/>(color, product type)" --> CLASSIFY["<b>classify</b><br/>pick from the list of values"]
```

The join optimizer makes this choice for each join, with one request, and also picks how many images SigLIP keeps.

- **SigLIP** is a small local model that drops unlikely images before the first request. It runs if one side
  is a single text column and the other side has exactly one image column.
- **Verify** is on after `image_caption`. After `classify` it is off if the optimizer chose `classify`, and on
  otherwise.
- With several columns and only one label, `nested` replaces `classify`: there is no list to choose from.
- Without the optimizer (`optimize_joins=False`), the method is `image_caption` with `top_k` 10.

**When to use which.** Ask what the condition needs from the image:

- **A name** (a logo, a brand, a place): use `image_caption`. The model reads the name first, so it does not have to
  pick it out of a list. Logo joins: `image_caption` F1 1.00; `classify` 0.18 (racetrack) and 0.67 (airline).
- **A value from a small set** (a color, a product type): use `classify`. The caption names the object, not its color,
  so the list is needed. Color: `classify` 0.92, `image_caption` 0.65. Product type: 0.85 vs 0.49.
  Negated color ("not red"): 0.99 vs 0.05.

The numbers are from [join-optimization.md](docs/join-optimization.md) (SigLIP off, verify on, mostly one run each).
The join selector makes this choice for each join.

`verify=False` skips the verify step, a strategy given by the caller is always used, and
without the `siglip` extra the SigLIP step is skipped. Fixed `AUTO` settings (used when `optimize_joins=False`, or when calling `sem_join` directly):

| Condition reads                                                 | `AUTO` picks    | SigLIP                   | Verify | Requests (N, M = distinct values)       |
| --------------------------------------------------------------- | --------------- | ------------------------ | ------ | --------------------------------------- |
| text x text                                                     | `nested`        | no                       | no     | N x M                                   |
| one image column x one image column                             | `nested`        | no                       | no     | N x M, two images                       |
| one text column x one image column                              | `image_caption` | yes, `top_k` 10          | yes    | images + match + matched pairs          |
| one text column x several item columns with an image, 2+ labels | `classify`      | yes, if one image column | yes    | per item and 50 labels, + matched pairs |
| one text column x several item columns with an image, 1 label   | `nested`        | yes, if one image column | no     | one per item                            |
| anything else, e.g. two text columns x one image column         | `nested`        | no                       | no     | N x M                                   |

"Text x image" means that one side is exactly one text column (the labels).

Limits:

- `nested` grows with N x M: 100 x 100 distinct values are 10,000 requests. The `embedding` strategy that
  would narrow text pairs is not implemented.
- An image x image join asks about every pair, without a prefilter: 100 x 100 images are 10,000 requests. A
  SigLIP pair filter was tried and removed because it lost too many true pairs (`docs/join-optimization.md`).
- In an image x image join the claim names the images "image 1" and "image 2" instead of the columns, so an
  ordered condition ("{a:image} is larger than {b:image}") says which image is which. The effect on accuracy
  is not measured.

`image_caption` in three steps:

1. **Caption:** one request per image. An image of the wrong kind, or with nothing that identifies it,
   becomes `unknown` and is dropped.
2. **Match:** captions against labels as text. Up to 500 pairs are asked one by one, more are batched
   50 labels per request.
3. **Verify:** every matched pair is asked once more on the original image with the original condition.

The join optimizer is on by default: one extra request per text x image join lets the model choose the strategy
and the SigLIP `top_k`. `execute(optimize_joins=False)` keeps the fixed settings. On MMQA q2a and q7 it lowers the cost by 58% and 34% at about the same F1
([docs/join-optimization.md](docs/join-optimization.md)).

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

| Area                              | State                                                                        |
| --------------------------------- | ---------------------------------------------------------------------------- |
| Handout queries                   | All 9 have plans; three run on a small sample                                |
| Semantic operators                | filter, map, join, and `sem_classify` (no plan node); `sem_score` is a stub  |
| Chainable Python API (`Rowracle`) | DataFrame input only, no file loader; used by 6 of the 9 handout queries     |
| Weak queries                      | Animals Q10 (wrong station), Movie Q3 (low recall)                           |
| Optimizer                         | Predicate pushdown; LLM choice of text x image join settings (on by default) |
| Cost/quality policy, SQL          | Not started                                                                  |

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
it the join still runs and logs a warning. The model (about 1.5 GB in the local cache here) is not downloaded by default: set
`allow_model_download: true` in `src/rowracle/config.yaml` for the first image join on a new machine, then set it back to
`false` so that later runs never contact Hugging Face.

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

`docs/SemBench Queries.pdf` lists the 9 required queries: Movie Q1 and Q3, Animals Q1 and Q10, MMQA q1, q2a and q7,
E-Commerce q1 and q3. The full query set is in the submodule; the held-out queries of the testat come from the same four
scenarios.

## Repository map

```text
src/rowracle/
    api/rowracle.py          # Rowracle: the user-facing query API
    plan/operators/
        base.py              # Row and the Node interface
        relational/          # TableScan, Filter, Join, Project, Limit, Count, GroupBy, OrderBy
        semantic/            # SemFilter, SemMap, SemJoin, window.py (sliding window)
    plan/optimizer.py        # predicate pushdown, row goal for LIMIT
    plan/join_selector.py    # the model chooses the settings of a text x image join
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
    config.py, config.yaml   # model, temperature, max_tokens, cache, debug, allow_model_download
    types.py                 # Model enum, Config dataclass
    utils/                   # course API reference script (do not modify)
    api/loader.py            # planned, empty
tests/                       # offline tests, same layout as src/; support/ holds the fakes
benchmark/                   # one file per query, run_all.sh, csv/ results, plot/ (charts, Pareto sweep)
examples/bench/              # recorded results and analyses
scripts/                     # budget check and tuning utilities
docs/                        # how it works, join optimization, status, plan, course PDFs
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

## Optimizations

| Optimization                                                                | Level    | State                                                            |
| --------------------------------------------------------------------------- | -------- | ---------------------------------------------------------------- |
| Predicate pushdown                                                          | plan     | built; checked offline, effect not measured on a query           |
| Early stop for `LIMIT` (row goal)                                           | plan     | built                                                            |
| Batch prompts (`batch_size`)                                                | operator | built; about half the cost on Movie Q3                           |
| SigLIP image prefilter                                                      | operator | built; 2 to 10 times cheaper joins                               |
| `classify` and `image_caption` joins, `verify`                              | operator | built                                                            |
| Join settings chosen by the model                                           | plan     | built, on by default                                             |
| Extract attributes, then hash join                                          | plan     | planned ([docs/extract-join-plan.md](docs/extract-join-plan.md)) |
| Reordering of joins and filters, selectivity estimates, cost/quality policy | plan     | not built                                                        |

A model cascade, a rubric with examples and a 1 to 5 rating were measured and not adopted
([examples/bench/results.md](examples/bench/results.md)). The `papers/` directory (local only) holds the related papers.

## License

Licensed under the [Apache License 2.0](LICENSE).
