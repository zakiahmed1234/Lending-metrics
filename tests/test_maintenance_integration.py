import httpx
import pytest
import time
import os
import subprocess
from datetime import datetime

# Target the running demo-api container
API_BASE_URL = "http://127.0.0.1:8000"
MASTER_API_KEY = "dog123"

@pytest.fixture
async def client():
    async with httpx.AsyncClient(base_url=API_BASE_URL, timeout=60.0) as client:
        yield client

@pytest.fixture
def master_headers():
    return {"X-Master-API-Key": MASTER_API_KEY}

@pytest.mark.asyncio
async def test_clear_minio_endpoint(client, master_headers):
    """Test that the clear-minio endpoint responds correctly."""
    response = await client.post("/maintenance/clear-minio", headers=master_headers)
    assert response.status_code == 200
    data = response.json()
    assert "message" in data
    assert "raw_objects_deleted" in data
    assert "parquet_objects_deleted" in data

@pytest.mark.asyncio
async def test_run_metrics_unauthorized(client):
    """Test that run-metrics requires master API key."""
    response = await client.post("/maintenance/run-metrics/some_lender")
    assert response.status_code == 401

@pytest.mark.asyncio
async def test_run_metrics_realistic_flow(client, master_headers):
    """Test the full flow: create lender, upload data then trigger metrics."""
    # 1. Create a lender
    lender_payload = {
        "startup_id": "0d515d41-d15c-4dc5-83e8-276801bf5f15",
        "lender_name": "Integration Test Lender",
        "country": "US",
        "status": "Active"
    }
    response = await client.post("/lenders", headers=master_headers, json=lender_payload)
    assert response.status_code == 201
    data = response.json()
    lender_id = data["resource_id"]
    api_key = data["data"]["lender_api_key"]
    
    headers = {
        "X-API-Key": api_key,
        "X-Master-API-Key": MASTER_API_KEY
    }
    
    # 2. Upload some minimal realistic data
    # Borrowers
    borrower_csv = "borrower_id,borrower_type,gender,age,location_details,location_city,location_state_province,location_country,borrower_name,education_level,occupation,num_dependents,income_amount,income_currency\nb-int-1,individual,male,30,details,city,state,US,John Doe,univ,eng,0,1000,USD"
    await client.post("/csv-uploads/borrowers", headers=headers, files={"file": ("borrowers.csv", borrower_csv)})
    
    # Loans
    loan_csv = "loan_id,borrower_id,product_type,origination_date,loan_amount,maturity_date,interest_rate,currency,originator_id,origination_fee_amount,repayment_profile,loan_status,predecessor_loan_id,loan_grade,credit_bureau_score,internal_score,loan_use,total_loan_write_off_amount\nl-int-1,b-int-1,personal,2023-01-01,1000,2024-01-01,0.1,USD,orig1,10,bullet,active,,A,700,0.9,business,0"
    await client.post("/csv-uploads/loan", headers=headers, files={"file": ("loans.csv", loan_csv)})
    
    # Scheduled Repayments
    sched_csv = "loan_id,scheduled_instalment_date,scheduled_principal,scheduled_interest,scheduled_fees,scheduled_vat\nl-int-1,2023-02-01,100,10,0,0"
    await client.post("/csv-uploads/scheduled-repayment", headers=headers, files={"file": ("sched.csv", sched_csv)})
    
    # Actual Payments
    pay_csv = "payment_id,loan_id,actual_payment_date,actual_total_amount,actual_principal,actual_interest,actual_fees,actual_vat,penalty_amount,write_off_amount,payment_notes\np-int-1,l-int-1,2023-02-05,110,100,10,0,0,0,0,paid"
    await client.post("/csv-uploads/payment", headers=headers, files={"file": ("pay.csv", pay_csv)})

    # Wait for background processing (CSV to Parquet)
    time.sleep(5)
    
    # Sync Trino metadata
    tables = ["loans", "borrowers", "scheduled_repayments", "actual_payments"]
    for table in tables:
        subprocess.run([
            "docker", "exec", "trino", "trino", "--execute", 
            f"CALL hive.system.sync_partition_metadata('demo', '{table}', 'FULL')"
        ], capture_output=True)

    # Cleanup any existing reporting data for this test lender to avoid HIVE_PATH_ALREADY_EXISTS
    subprocess.run([
        "docker", "exec", "minio", "rm", "-rf", 
        f"/data/zakis-parquet-storage/reporting/risk_metrics/instalment_delinquency/lender_id={lender_id}"
    ], capture_output=True)

    # 3. Run metrics
    target_date = datetime.now().strftime('%Y-%m-%d')
    # Note: run-metrics endpoint is in the maintenance router
    response = await client.post(f"/maintenance/run-metrics/{lender_id}?target_date={target_date}", headers=master_headers)
    
    assert response.status_code == 200
    data = response.json()
    assert data["message"] == "Metrics pipeline executed successfully"
    assert data["lender_id"] == lender_id
    # Log stats if it fails
    if data["pipeline_stats"]["success"] == 0:
        print(f"DEBUG: pipeline_stats={data['pipeline_stats']}")
    assert data["pipeline_stats"]["success"] > 0
