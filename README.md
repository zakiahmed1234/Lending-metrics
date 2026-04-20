# Waafir API & Metrics

A FastAPI-based, DB-less API that writes all data to Parquet via SQS.
API endpoints enqueue JSON/CSV payloads to an SQS queue; a Parquet worker converts payloads to Parquet on S3.
A daily cron job computes metrics from Parquet data and stores results in S3.

---

## Prerequisites

- Docker 24+
- AWS account with access to SQS and S3 or LocalStack
- Git

---

## Setup

### 1. Configure Environment

cp .env.example .env

### 2. Build Image

docker build -t waafir-api:latest .

### 3. Create Logs Directory (mounted into container)

mkdir -p ./logs  
chmod -R 777 ./logs

---

## Run

The container runs:
- FastAPI service
- Parquet worker
- Query processing worker

The API listens on API_PORT (default: 8001).

docker run -d --name waafir-api \
  --restart unless-stopped \
  --env-file .env \
  -e UVICORN_WORKERS=2 \
  -p 8001:8000 \
  -v ./logs:/var/log/waafir \
  waafir-api:latest

### Health Check

http://localhost:8001/health

---

## Utilities

- generatedata.py  
  Generates synthetic CSV data for testing.

- data_sender.py  
  Sends data to the API.

- write_tables_onto_database.py  
  Configures the AWS database.

- metric_runner.py  
  Computes metrics.  
  Intended to run as a cron job (iterate over all lenders).

---

## Database

No database is required.  
All writes go directly to S3 as Parquet files via the Parquet worker.

---

## Logs

Logs are written inside the container to /var/log/waafir and can be mounted locally to ./logs.

- API:
  - api.stdout.log
  - api.stderr.log
- Parquet worker:
  - parquet_worker.stdout.log
  - parquet_worker.stderr.log
- Query worker:
  - query_processing_worker.stdout.log
  - query_processing_worker.stderr.log

---

## API Endpoints

- Health Check:  
  http://127.0.0.1:8001/health

- Swagger Docs:  
  http://127.0.0.1:8001/docs

- ReDoc:  
  http://127.0.0.1:8001/redoc

---

## Project Structure

Waafir-API/
├── app/                          # FastAPI app
├── docker/                       # Entrypoint
├── parquet_worker.py             # Parquet queue worker
├── query_processing_worker.py    # Query processing worker
├── .env                          # Environment variables
├── .dockerignore
├── Dockerfile
├── requirements.txt
└── README.md


(if you clean slate the s3 bucket you need to reload table creation)
