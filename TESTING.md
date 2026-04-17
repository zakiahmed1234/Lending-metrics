# Testing Suite for Waafir High-Fidelity Demo

This directory contains a comprehensive testing suite designed to ensure the reliability and correctness of the Waafir Demo infrastructure. The tests are categorized into three levels: Unit, Integration, and End-to-End (E2E).

---

## 1. Test Architecture

### **Unit Tests (`tests/test_unit.py`)**
- **Target**: `CsvValidationService`
- **Scope**: Validates the core business logic of CSV header validation and column mapping suggestions without any external dependencies.
- **Coverage**:
  - Successful validation of valid schemas for all 6 table types.
  - Correct detection of missing required columns.
  - Correct detection of invalid/extra columns.
  - Fuzzy matching suggestions for misspelled headers.

### **Integration Tests (`tests/test_integration.py`)**
- **Target**: FastAPI Application & Routers
- **Scope**: Tests the interaction between the API endpoints, authentication middleware, and validation services using `FastAPI.testclient`.
- **Coverage**:
  - Root health check endpoint.
  - Authenticated CSV upload flow (Mocking S3/Queue side-effects).
  - Authentication failure scenarios (Invalid API keys).
  - Validation failure scenarios (Invalid CSV content sent to endpoints).

### **End-to-End (E2E) Tests (`tests/test_e2e.py`)**
- **Target**: Running Docker Stack
- **Scope**: Validates the system from a client's perspective by sending real HTTP requests to the `demo-api` container running at `http://localhost:8001`.
- **Coverage**:
  - Connectivity to the running container.
  - Full data ingestion sequence (Borrowers -> Loans -> Collateral -> Payments).
  - Verification of synchronous processing and response codes.

---

## 2. Prerequisites

Ensure you have the testing dependencies installed:
```bash
pip install pytest pytest-asyncio httpx
```

For E2E tests, the demo stack must be running:
```bash
docker-compose -f docker-compose-hive.yml up -d --build
```

---

## 3. Running the Tests

### **Run Unit Tests**
```bash
PYTHONPATH=DemoFolder pytest DemoFolder/tests/test_unit.py
```

### **Run Integration Tests**
Integration tests are best run with the DemoFolder as the root context to resolve absolute imports correctly:
```bash
cd DemoFolder && PYTHONPATH=. pytest tests/test_integration.py
```

### **Run E2E Tests**
E2E tests require the API to be live and reachable at `localhost:8001`:
```bash
pytest DemoFolder/tests/test_e2e.py
```

---

## 4. Key Testing Constants
The tests use the pre-configured demo keys for authentication:
- **Master API Key**: `dog123`
- **Lender API Key**: `P9s2IrDRGirTadet4VFNVnLnPJxhjUbQ5Rndcc4Pd4o=`
