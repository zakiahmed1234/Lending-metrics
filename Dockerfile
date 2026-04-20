# syntax=docker/dockerfile:1

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Install minimal OS deps and tini for proper signal handling
RUN apt-get update && apt-get install -y --no-install-recommends \
    tini \
    ca-certificates \
    tzdata \
    curl \
  && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN useradd -ms /bin/bash appuser

WORKDIR /app

# Install Python dependencies first (better layer caching)
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app /app/app
COPY parquet_worker.py /app/parquet_worker.py
COPY query_processing_worker.py /app/query_processing_worker.py
COPY README.md /app/README.md

# Entrypoint and log directory
COPY docker/entrypoint.sh /app/docker/entrypoint.sh
RUN mkdir -p /var/log/waafir \
  && chown -R appuser:appuser /var/log/waafir \
  && chmod +x /app/docker/entrypoint.sh

EXPOSE 8000

USER appuser

ENTRYPOINT ["/usr/bin/tini", "--", "/app/docker/entrypoint.sh"]
CMD ["api"]


