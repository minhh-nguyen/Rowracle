#!/bin/sh
# Show the remaining monthly API budget in euros.
# The proxy only returns the remaining fraction, so the monthly total comes from
# AIDM_BUDGET_EUR (set it in .env or in front of the command).
# Usage: sh scripts/usage.sh
uv run --env-file .env python - <<'EOF'
import os

import requests

from aidm_semantic_query.config import get_aidm_user
from aidm_semantic_query.utils.how_to_use_api_proxy import URL

response: requests.Response = requests.post(
    f"{URL}/budget", json={"user": get_aidm_user()}, timeout=10
)
response.raise_for_status()
fraction: float = response.json()["budget"]

total_text: str | None = os.environ.get("AIDM_BUDGET_EUR")
if total_text is None:
    print(f"remaining: {fraction:.2%} (set AIDM_BUDGET_EUR to see euros)")
else:
    total: float = float(total_text)
    print(f"remaining: {fraction * total:.2f} EUR / {total:.2f} EUR ({fraction:.2%})")
EOF
