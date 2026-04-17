# Data Architecture Setup Overview

This document summarizes the established Hive-compliant metadata store and SQL analytics engine for the Waafir API project.

## 1. Orchestrated Infrastructure (`DemoFolder/docker-compose-hive.yml`)
The entire stack is now self-contained and can be started with `docker-compose -f docker-compose-hive.yml up -d`:

- **MinIO (`minio`):** S3-compatible object store for Parquet files.
  - UI: `http://localhost:9001`
  - Endpoint: `http://localhost:9000`
  - Credentials: `admin / password123`
- **PostgreSQL (`metastore-db`):** Relational backend for the Hive Metastore.
- **Hive Metastore (`hive-metastore`):** Standalone service managing metadata lifecycle.
- **Trino (`trino`):** SQL query engine for distributed analytics.

## 2. Data Storage
- **Location:** Parquet data should be uploaded to the `zakis-parquet-storage` bucket in MinIO.
- **Structure:** `FakeData/{table}/lender_id=*/year=*/month=*/day=*/file.parquet`.

## 3. Configuration (`DemoFolder/trino_etc/`)
- **`catalog/hive.properties`:** Links Trino to the Hive Metastore and MinIO using internal Docker service names.
- **`jvm.config`:** Memory-optimized for Trino 435 (4GB heap).

## 4. Metadata Registration
Once the stack is running, tables must be registered:
1.  **Run DDL:** Execute `register_tables_trino.sql` against Trino.
2.  **Sync Partitions:** Call `sync_partition_metadata` to discover files in MinIO.

## 5. Usage Example
Connect to Trino on `localhost:8080` (no auth) and query:
```sql
SELECT COUNT(*) FROM hive.waafir.loans;
```

---
**Main Directory:** `DemoFolder/`
**Configuration:** `DemoFolder/trino_etc/`
**Compose File:** `DemoFolder/docker-compose-hive.yml`
