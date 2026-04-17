import pytest
from fastapi.testclient import TestClient
from DemoFolder.app.main import app
import os
import io

# Setup TestClient
client = TestClient(app)

# Use the demo keys for testing
DEMO_LENDER_API_KEY = "P9s2IrDRGirTadet4VFNVnLnPJxhjUbQ5Rndcc4Pd4o="
MASTER_API_KEY = "dog123"

def test_root_endpoint():
    response = client.get("/")
    assert response.status_code == 200
    assert "High-Fidelity Demo API is running" in response.json()["message"]

def test_upload_borrowers_success():
    # Valid CSV for borrowers
    csv_data = "borrower_id,borrower_type,gender,education_level\nb1,individual,male,university"
    files = {"file": ("borrowers.csv", csv_data, "text/csv")}
    headers = {
        "X-API-Key": DEMO_LENDER_API_KEY,
        "X-Master-API-Key": MASTER_API_KEY
    }
    
    response = client.post("/csv-uploads/borrowers", headers=headers, files=files)
    assert response.status_code == 200
    data = response.json()
    assert data["csv_type"] == "borrowers"
    assert data["status"] == "success"

def test_upload_invalid_api_key():
    csv_data = "borrower_id,borrower_type,gender,education_level\nb1,individual,male,university"
    files = {"file": ("borrowers.csv", csv_data, "text/csv")}
    headers = {
        "X-API-Key": "invalid_key",
        "X-Master-API-Key": MASTER_API_KEY
    }
    
    response = client.post("/csv-uploads/borrowers", headers=headers, files=files)
    assert response.status_code == 401

def test_upload_invalid_csv_headers():
    # Missing required column 'gender'
    csv_data = "borrower_id,borrower_type,education_level\nb1,individual,university"
    files = {"file": ("borrowers.csv", csv_data, "text/csv")}
    headers = {
        "X-API-Key": DEMO_LENDER_API_KEY,
        "X-Master-API-Key": MASTER_API_KEY
    }
    
    response = client.post("/csv-uploads/borrowers", headers=headers, files=files)
    assert response.status_code == 400
    assert "Missing required columns" in response.json()["detail"]["errors"]

def test_all_upload_endpoints_accessible():
    # Test all registered endpoints for 401 when missing keys
    endpoints = ["/csv-uploads/borrowers", "/csv-uploads/loan", "/csv-uploads/payment", 
                 "/csv-uploads/scheduled-repayment", "/csv-uploads/collateral", "/csv-uploads/collateral-valuation"]
    
    for endpoint in endpoints:
        response = client.post(endpoint)
        assert response.status_code == 401
