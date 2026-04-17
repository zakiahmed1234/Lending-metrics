import pytest
import httpx
import os
import time

# Target the running demo-api container
API_BASE_URL = "http://localhost:8001"
DEMO_LENDER_API_KEY = "P9s2IrDRGirTadet4VFNVnLnPJxhjUbQ5Rndcc4Pd4o="
MASTER_API_KEY = "dog123"

@pytest.mark.asyncio
async def test_full_data_lifecycle_e2e():
    """
    Test the full lifecycle by uploading a set of related CSVs to the running container.
    This simulates a real client using the data_sender.py logic.
    """
    headers = {
        "X-API-Key": DEMO_LENDER_API_KEY,
        "X-Master-API-Key": MASTER_API_KEY
    }
    
    async with httpx.AsyncClient(base_url=API_BASE_URL, timeout=10.0) as client:
        # 1. Check health
        health = await client.get("/")
        assert health.status_code == 200
        
        # 2. Upload a sequence of files
        test_data = [
            ("borrowers", "/csv-uploads/borrowers", "borrower_id,borrower_type,gender,education_level\nb-e2e-1,individual,female,phd"),
            ("loan", "/csv-uploads/loan", "loan_id,borrower_id,product_type,origination_date,loan_amount,maturity_date,interest_rate,currency,repayment_profile,loan_status,loan_use\nl-e2e-1,b-e2e-1,personal,2023-01-01,1000,2024-01-01,0.1,USD,bullet,active,education"),
            ("collateral", "/csv-uploads/collateral", "collateral_id,loan_id,collateral_type\nc-e2e-1,l-e2e-1,property"),
            ("payment", "/csv-uploads/payment", "payment_id,loan_id,actual_payment_date\np-e2e-1,l-e2e-1,2023-02-01")
        ]
        
        for name, endpoint, content in test_data:
            files = {"file": (f"{name}.csv", content, "text/csv")}
            response = await client.post(endpoint, headers=headers, files=files)
            
            assert response.status_code == 200, f"Failed uploading {name}: {response.text}"
            assert response.json()["status"] == "success"
            
        print("\n✅ E2E Lifecycle test passed: All data points uploaded and validated.")
