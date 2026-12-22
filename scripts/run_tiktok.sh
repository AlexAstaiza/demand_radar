#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate
python -m ingestion.tiktok_fetcher --modo todos >> "logs/tiktok_$(date +%Y%m%d).log" 2>&1
