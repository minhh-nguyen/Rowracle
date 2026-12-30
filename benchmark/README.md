# Benchmarks

One file per handout query. Each subclasses `QueryBenchmark` (`src/rowracle/benchmark.py`) and
supplies its own load, plan and evaluation steps.

```bash
uv run --env-file .env python -m benchmark.<name>
```

It sends real requests (VPN needed, spends budget). The image joins also need `uv sync --extra siglip`. Every run starts with an empty cache, so time and cost are
real; the project cache is not touched. `USE_CACHE=1` reads the project cache instead.

All of them, one after another, 3 rounds (or pass the number of rounds):

```bash
bash benchmark/run_all.sh
```

| Name              | Query                                   | Operators                                      |
| ----------------- | --------------------------------------- | ---------------------------------------------- |
| `movie_q1`        | 5 clearly positive reviews              | SemFilter, Project, Limit                      |
| `movie_q3`        | Number of positive reviews of `taken_3` | TableScan(where), SemFilter; runs two wordings |
| `ecomm_q1`        | Reebok backpacks                        | SemFilter, Project                             |
| `ecomm_q3`        | Brand of each product                   | SemMap, Project                                |
| `mmqa_q1`         | Director of a movie with a given role   | DuckDB view (join), SemMap                     |
| `mmqa_q1_reljoin` | The same query with the engine's join   | TableScan(where), Join, SemMap, Project        |
| `mmqa_q2a`        | Racetracks matched to logo images       | SemJoin (SigLIP, image_caption, verify)        |
| `mmqa_q7`         | Airlines matched to logo images         | SemJoin (SigLIP, image_caption, verify)        |
| `animals_q1`      | Number of zebra images                  | SemFilter on images                            |
| `animals_q10`     | Station with the most zebra images      | SemFilter, GroupBy, OrderBy, Limit             |

`join_grid` is not a handout query: it runs text x image joins with many settings (strategy, SigLIP `top_k`, verify) and
writes `csv/join_grid.csv`. Unlike the queries it uses the project cache, so it records no times. Name the joins to run:

```bash
uv run --env-file .env python -m benchmark.join_grid mmqa_q2a mmqa_q7
```

`join_selector` asks an LLM for the settings of each join and looks up their F1 and cost in `csv/join_grid.csv`; it runs no
join. It writes `csv/join_selector.csv`, one request per join and sample (25 in total). It sends the engine's prompt
(v3); the v1 and v2 rows in the CSV came from the script of commit `214038f`:

```bash
uv run --env-file .env python -m benchmark.join_selector --joins grid   # or --joins unseen
```

`join_unseen` runs the same settings on four joins that were not used to write the prompt, into `csv/join_unseen.csv`. Every
run number has its own cache. Run it before `join_selector --joins unseen`:

```bash
uv run --env-file .env python -m benchmark.join_unseen --run 1
```

Results: [../examples/bench/results.md](../examples/bench/results.md).

## Run records and charts

Every run appends one row to `csv/<name>.csv`, after the timed section, so recording adds no latency.
`new_requests` below `calls` means answers came from the API cache; the chart then leaves that run out of
the time panel. Set `RUN_LABEL` to tag an experiment, which gets its own bar:

```bash
RUN_LABEL=my_experiment uv run --env-file .env python -m benchmark.mmqa_q7
```

Charts:

```bash
uv run python -m benchmark.plot.plot_runs       # plot/overview.png: the current engine, every query
uv run python -m benchmark.plot.compare_prior   # plot/prior_work.png: against SemBench's published systems
```

The LLM join optimizer (text x image joins only, so `mmqa_q2a` and `mmqa_q7`) is on by default; `OPTIMIZE_JOINS=0`
measures the fixed `AUTO` settings instead. The `variant` column says which one ran. Label the optimizer runs `join_optimizer`; `compare_optimizer` draws them next to the default and the published systems:

```bash
RUN_LABEL=join_optimizer uv run --env-file .env python -m benchmark.mmqa_q2a
uv run python -m benchmark.plot.compare_optimizer   # plot/join_optimizer.png
```

The first two charts read only unlabelled runs made after `CURRENT_SINCE` (in `plot_runs.py`). Raise that time after a change
that moves the results; older runs stay in `csv/`.

The next two charts show experiments of 2026-12-27 on the `classify` join, not the current `image_caption`
join.

How much SigLIP and `verify` change time, cost and quality of the joins, as factors (no API request).
Prints the tables and writes `plot/config_factors.png` (the image joins) and
`plot/all_queries_factors.png` (every handout query):

```bash
uv run python -m benchmark.plot.compare_configs                    # runs with label "ablation"
uv run python -m benchmark.plot.compare_configs --label final_k5   # another label
```

`mmqa_q1_reljoin` writes into `csv/mmqa_q1.csv` with `variant = reljoin`.

`plot/overview_without_siglip.png` and `plot/overview_with_siglip.png` compare the SigLIP prefilter. They
were drawn from selected rows of `csv/` by a one-off script that is not in the repository. Animals Q1 with
SigLIP in that image is an experiment: the engine prefilters joins only, not filters.

No benchmark here covers an image x image join; none of the 9 handout queries has one.
