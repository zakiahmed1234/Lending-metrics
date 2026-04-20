# Demo High-Fidelity Demo: Data Architecture & Analytics Setup

This directory contains a **containerized, high-fidelity mirror** of the Demo production infrastructure. It is designed to demonstrate the complete data lifecycle—from CSV upload and validation to complex recursive financial analytics—using a local stack that replicates AWS Athena, S3, and SQS behaviors in a **DB-less architecture**.

---

## 1. Orchestrated Infrastructure (`docker-compose-hive.yml`)

The entire stack is self-contained and managed via Docker Compose. Use `docker-compose -f docker-compose-hive.yml up -d --build` to start:

| Service | Port | Description |
| :--- | :--- | :--- |
| **`demo-api`** | `8000` | **FastAPI Application**: Handles authenticated CSV uploads, validation, and synchronous Parquet conversion. |
| **`minio`** | `9000/9001` | **S3-Compatible Storage**: Acts as the data lake for Parquet files. UI available at `http://localhost:9001` (`admin/password123`). |
| **`trino`** | `8080` | **SQL Query Engine**: Replicates AWS Athena for distributed analytics over the Parquet data lake. |
| **`hive-metastore`**| `9083` | **Metadata Manager**: Manages the schema and partition locations for Trino. |
| **`metastore-db`** | `5433` | **PostgreSQL Backend**: Relational store for the Hive Metastore metadata. |

---

## 2. Application Architecture (`app/`)

The demo application follows a **DB-less pattern**, where all persistence (including configuration and auth) resides in the Parquet data lake:

- **`app/main.py`**: The API entry point, including all production-mirrored routers and middleware.
- **`app/services/`**:
  - `csv_validation_service.py`: Strict schema and data type validation (mirrored from production).
  - `parquet_queue_service.py`: Synchronously (or via background task) reorganizes data into Hive-style partitions (`table_name/lender_id=X/year=Y/month=M/day=D/`).
  - `api_key_service.py`: Handles API key encryption (Fernet) and validation by reading directly from `api_keys/` Parquet files.
- **`app/writing/`**:
  - `recursive_engine.py` (**DuckDB**): The high-performance engine that calculates cumulative loan states (Opening/Closing Principal, Interest Accrued) using recursive SQL logic.
  - `write_metrics_onto_s3.py` (**Trino**): The analytics engine that executes complex SQL over the data lake to generate 20+ financial metrics.

---

## 3. The End-to-End Workflow

To test the complete system, follow these steps:

### **Step A: Start the Stack**
```bash
docker-compose -f docker-compose-hive.yml up -d --build
```

### **Step B: Register Tables in Trino**
Wait for the services to be healthy, then register the Hive schema and tables:
```bash
docker exec -it trino trino --file /etc/trino/register_tables_trino.sql
```

### **Step C: Upload Test Data**
Use the `data_sender.py` script to automate lender creation and data upload from the `FakeData/` directory:
```bash
python data_sender.py FakeData/1
```
*Note: This will output a Lender API Key. You can use this for manual CURL requests if needed.*

### **Step D: Run the Analytics Pipeline**
Currently, the analytics components are run as standalone scripts. You can trigger them inside the `demo-api` container:

1. **Calculate Loan States (Recursive Engine)**:
   ```bash
   docker exec demo-api python -m app.writing.recursive_engine
   ```
2. **Generate Financial Metrics (Trino/Athena)**:
   ```bash
   docker exec demo-api python -m app.writing.write_metrics_onto_s3
   ```

### **Step E: Maintenance via API**
The API provides administrative endpoints for environment management:

- **Clear All Data**: `POST /maintenance/clear-minio` (Requires `X-Master-API-Key`)
  - Deletes all objects from both the CSV and Parquet buckets.
- **Run Metrics**: `POST /maintenance/run-metrics/{lender_id}` (Requires `X-Master-API-Key`)
  - Remotely triggers the DuckDB and Trino pipeline for a specific lender.

---

## 4. SQL Analytics & Metrics (`sql/`)

The analytics logic is divided into two phases:
1.  **Phase 1 (Recursive State)**: Uses `sql/recursive_loan_state.sql` to generate a historical timeline for every loan, calculating principal movements and interest accruals.
2.  **Phase 2 (Financial Metrics)**: Uses the SQL files in `sql/metrics/` to generate:
    - **Risk**: Delinquency, Default rates, Status distributions, Loss Given Default (LGD).
    - **Credit**: Credit profiles, Grade distributions, Transition probabilities, Vintage analysis.
    - **Pricing**: Interest over vintage, Yield curve evolution, Pricing over risk.
    - **Impact**: Monthly lending volume, Unique borrower growth, Location-based metrics.

---

## 5. Manual Database Interaction

You can connect to Trino at `localhost:8080` (user: `admin`) using any SQL client (e.g., DBeaver) to query the raw or processed data:

```sql
-- Check all loans for a specific lender
SELECT * FROM hive.demo.loans WHERE lender_id = 'LENDER_ID_FROM_DATA_SENDER';

-- Check the generated loan states
SELECT * FROM hive.demo.loan_state;
```

---
**Configuration Root:** `DemoFolder/trino_etc/`
**Parquet Storage Bucket:** `zakis-parquet-storage`
**Database/Schema Name:** `hive.demo`
