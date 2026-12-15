#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$HOME/Proyectos/demand_radar"
cd "$PROJECT_DIR"

if [ -f .env ]; then
  set -a
  source .env
  set +a
fi

mkdir -p logs
echo "=== Inicio corrida mayoristas: $(date -Iseconds) ===" >> logs/wholesalers.log

.venv/bin/python -m ingestion.wholesaler_scraper \
  --fuente "Disfragancias" \
  --url "https://disfragancias.com" \
  --max-paginas 15 \
  --bd >> logs/wholesalers.log 2>&1

sleep 15

.venv/bin/python -m ingestion.wholesaler_scraper \
  --fuente "Fragancias Colombia" \
  --url "https://fraganciascolombia.com" \
  --max-paginas 15 \
  --bd >> logs/wholesalers.log 2>&1

echo "=== Fin corrida mayoristas: $(date -Iseconds) ===" >> logs/wholesalers.log