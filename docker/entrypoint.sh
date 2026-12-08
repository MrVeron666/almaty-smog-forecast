#!/bin/sh
set -e
# Любая команда после имени образа выполняется вместо сервера:
#   docker compose run --rm app python -m smog backfill --days 120
if [ "$#" -gt 0 ]; then exec "$@"; fi

# В демо-режиме при первом запуске генерируем данные и обучаем модель (2–4 минуты).
if [ "${SMOG_MODE:-demo}" = "demo" ] && [ ! -f "${SMOG_STATE_DIR}/data/demo.sqlite" ]; then
  python -m smog demo --days "${DEMO_DAYS:-400}"
fi
exec python -m uvicorn smog.api:app --host 0.0.0.0 --port 8000
