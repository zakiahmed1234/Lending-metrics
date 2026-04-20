#!/bin/bash
set -e

# Load environment variables from .env file if it exists
if [ -f .env ]; then
  export $(grep -v '^#' .env | xargs)
fi

case "$1" in
  api)
    echo "Starting Waafir API..."
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000
    ;;
  parquet-worker)
    echo "Starting Parquet Worker..."
    exec python parquet_worker.py
    ;;
  query-worker)
    echo "Starting Query Processing Worker..."
    exec python query_processing_worker.py
    ;;
  *)
    exec "$@"
    ;;
esac
