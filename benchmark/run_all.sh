#!/usr/bin/env bash
# Run every benchmark script one after another, several rounds (real API requests).
#
#   bash benchmark/run_all.sh          # 3 rounds
#   bash benchmark/run_all.sh 1        # 1 round
#   DRY_RUN=1 bash benchmark/run_all.sh   # only list the runs
#
# Every run starts with an empty API cache: benchmark_cache() gives each process a
# temporary one unless USE_CACHE=1. The project cache is neither read nor deleted.
set -euo pipefail

cd "$(dirname "$0")/.."

# RUN 3 TIMES
ROUNDS="${1:-3}"

# Set here so that neither the shell nor .env can turn the project cache on.
export USE_CACHE=0

failed=""
for ((round = 1; round <= ROUNDS; round++)); do
    for script in benchmark/*.py; do
        name="$(basename "$script" .py)"
        [[ "$name" == "__init__" ]] && continue
        echo
        echo "=== round $round/$ROUNDS: $name"
        [[ "${DRY_RUN:-0}" == "1" ]] && continue
        # A failed query must not stop the others; it is listed at the end.
        uv run --env-file .env python -m "benchmark.$name" || failed="$failed $name(round$round)"
    done
done

if [[ -n "$failed" ]]; then
    echo "failed:$failed" >&2
    exit 1
fi
echo
echo "all runs finished"
