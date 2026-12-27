# Benchmarks

One file per handout query. Each subclasses `QueryBenchmark` (`src/aidm_semantic_query/benchmark.py`) and
supplies its own load, plan and evaluation steps.

```bash
uv run --env-file .env python -m benchmark.<name>
```

It sends real requests (VPN needed, spends budget). Every run starts with an empty cache, so time and cost are
real; the project cache is not touched. `USE_CACHE=1` reads the project cache instead.

| Name          | Query                                    | Operators                                      |
| ------------- | ---------------------------------------- | ---------------------------------------------- |
| `movie_q1`    | 5 clearly positive reviews               | SemFilter, Project, Limit                      |
| `movie_q3`    | Number of positive reviews of `taken_3`  | TableScan(where), SemFilter; runs two wordings |
| `ecomm_q1`    | Reebok backpacks                         | SemFilter, Project                             |
| `ecomm_q3`    | Brand of each product                    | SemMap, Project                                |
| `mmqa_q1`     | Director of a movie with a given role    | relational join, SemMap                        |
| `mmqa_q2a`    | Racetracks matched to logo images        | SemJoin                                        |
| `mmqa_q7`     | European airlines matched to logo images | SemFilter, SemJoin                             |
| `animals_q1`  | Number of zebra images                   | SemFilter on images                            |
| `animals_q10` | Station with the most zebra images       | SemFilter, GroupBy, OrderBy, Limit             |

Results: [../examples/bench/results.md](../examples/bench/results.md).

## Run records and charts

Every run appends one row to `csv/<name>.csv`, after the timed section, so recording adds no latency.
`new_requests` below `calls` means answers came from the API cache; the chart then leaves that run out of
the time panel. Set `RUN_LABEL` to tag an experiment, which gets its own bar:

```bash
RUN_LABEL=no_verify uv run --env-file .env python -m benchmark.mmqa_q7
```

Charts:

```bash
uv run python -m benchmark.plot.plot_runs     # plot/overview.png: every query: precision, recall, F1, cost, time
```
