# Waafir High-Fidelity Demo: Data Architecture & Analytics Setup

This directory contains a **containerized, high-fidelity mirror** of the Waafir production infrastructure. It is designed to demonstrate the complete data lifecycle—from CSV upload and validation to complex recursive financial analytics—using a local stack that replicates AWS Athena, S3, and SQS behaviors.

---

## 1. Orchestrated Infrastructure (`docker-compose-hive.yml`)

The entire stack is self-contained and managed via Docker Compose. Use `docker-compose -f docker-compose-hive.yml up -d --build` to start:

| Service | Port | Description |
| :--- | :--- | :--- |
| **`demo-api`** | `8001` | **FastAPI Application**: Handles authenticated CSV uploads, validation, and synchronous Parquet conversion. |
| **`minio`** | `9000/9001` | **S3-Compatible Storage**: Acts as the data lake for Parquet files. UI available at `http://localhost:9001` (`admin/password123`). |
| **`trino`** | `8080` | **SQL Query Engine**: Replicates AWS Athena for distributed analytics over the Parquet data lake. |
| **`hive-metastore`**| `9083` | **Metadata Manager**: Manages the schema and partition locations for Trino. |
| **`metastore-db`** | `5433` | **PostgreSQL Backend**: Relational store for the Hive Metastore metadata. |

---

## 2. Application Architecture (`app/`)

The demo application follows the **exact architectural patterns** of the production root project:

- **`app/main.py`**: The API entry point, including all production-mirrored routers and middleware.
- **`app/routers/csv_uploads.py`**: Endpoints for Borrowers, Loans, Payments, and Scheduled Repayments.
- **`app/services/`**:
  - `csv_validation_service.py`: Strict schema and data type validation (mirrored from production).
  - `parquet_queue_service.py`: Synchronously reorganizes data into Hive-style partitions (`lender_id=X/year=Y/month=M/day=D/`).
  - `api_key_service.py`: Handles encrypted API key decryption and authentication.
- **`app/writing/`**:
  - `recursive_engine.py` (**DuckDB**): The high-performance engine that calculates cumulative loan states (Opening/Closing Principal, Interest Accrued).
  - `write_metrics_onto_s3.py` (**Trino**): The analytics engine that generates 20+ financial metrics (Credit, Risk, Pricing, Impact).
  - `setup_database.py` (**Trino DDL**): Automatically registers schemas and tables in Hive/Trino.

---

## 3. The End-to-End Workflow

To test the complete system, follow these steps:

### **Step A: Start the Stack**
```bash
docker-compose -f docker-compose-hive.yml up -d --build
```

### **Step B: Upload Test Data**
Upload CSVs using the following authentication headers:
- **`X-API-Key`**: `P9s2IrDRGirTadet4VFNVnLnPJxhjUbQ5Rndcc4Pd4o=`
- **`X-Master-API-Key`**: `dog123`

Example (from host machine):
```bash
curl -H "X-API-Key: P9s2IrDRGirTadet4VFNVnLnPJxhjUbQ5Rndcc4Pd4o=" \
     -H "X-Master-API-Key: dog123" \
     -F "file=@FakeData/1/loans.csv" \
     http://localhost:8001/csv-uploads/loan
```

### **Step C: Run the Analytics Pipeline**
Run the automated runner inside the `demo-api` container. This will register tables, calculate loan states, and generate all metrics:
```bash
docker exec demo-api python metric_runner.py
```

---

## 4. SQL Analytics & Metrics (`sql/`)

The analytics logic is divided into two phases:
1.  **Phase 1 (Recursive State)**: Uses `sql/recursive_loan_state.sql` to generate a historical timeline for every loan.
2.  **Phase 2 (Financial Metrics)**: Uses the SQL files in `sql/metrics/` to generate:
    - **Risk**: Delinquency, Default rates, Status distributions.
    - **Credit**: Credit profiles, Grade distributions, Transition probabilities.
    - **Pricing**: Interest over vintage, Yield curve evolution.
    - **Impact**: Monthly lending volume, Unique borrower growth.

---

## 5. Manual Database Interaction

You can connect to Trino at `localhost:8080` (no authentication required) using any SQL client to query the raw or processed data:

```sql
-- Check all loans for a specific lender
SELECT * FROM hive.waafir.loans WHERE lender_id = 'LENDER_20260215211159_62T';

-- Check the generated loan states
SELECT * FROM hive.waafir.loan_state;
```

---
**Configuration Root:** `DemoFolder/trino_etc/`
**Parquet Storage Bucket:** `zakis-parquet-storage`
**Database/Schema Name:** `hive.waafir`
