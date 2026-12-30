#!/usr/bin/env bash
# Run the queries that are NOT in the handout, several rounds (real API requests).
#
#   bash benchmark/other-queries/run_other.sh          # 3 rounds
#   bash benchmark/other-queries/run_other.sh 1        # 1 round
#   DRY_RUN=1 bash benchmark/other-queries/run_other.sh   # only list the runs
#
# Every run starts with an empty API cache, so rounds, time and cost are real.
# Each run adds a row to benchmark/csv/<name>.csv; the means are printed at the end.
set -euo pipefail

cd "$(dirname "$0")/../.."

ROUNDS="${1:-3}"
QUERIES="movie_q9 ecomm_q6 ecomm_q7"

export USE_CACHE=0
export RUN_LABEL="${RUN_LABEL:-other_queries}"

failed=""
for ((round = 1; round <= ROUNDS; round++)); do
    for name in $QUERIES; do
        echo
        echo "=== round $round/$ROUNDS: $name"
        [[ "${DRY_RUN:-0}" == "1" ]] && continue
        # A failed query must not stop the others; it is listed at the end.
        uv run --env-file .env python -m "benchmark.other-queries.$name" ||
            failed="$failed $name(round$round)"
    done
done

if [[ "${DRY_RUN:-0}" != "1" ]]; then
    echo
    echo "=== means of the last $ROUNDS runs with label $RUN_LABEL"
    uv run python - "$ROUNDS" $QUERIES <<'EOF'
import os
import sys
from pathlib import Path

import pandas as pd

rounds: int = int(sys.argv[1])
for name in sys.argv[2:]:
    path: Path = Path("benchmark/csv") / f"{name}.csv"
    if not path.exists():
        print(f"{name}: no runs")
        continue
    runs: pd.DataFrame = pd.read_csv(path)
    runs = runs[runs["label"] == os.environ["RUN_LABEL"]].tail(rounds)
    settings: list[str] = ["rows", "memory_gb", "new_requests"]
    means: pd.Series = runs.drop(columns=settings).mean(numeric_only=True)
    print(f"\n{name} ({len(runs)} runs)\n{means.round(4).to_string()}")
EOF
fi

if [[ -n "$failed" ]]; then
    echo "failed:$failed" >&2
    exit 1
fi
