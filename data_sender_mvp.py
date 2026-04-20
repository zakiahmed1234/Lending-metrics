import os
import requests
import json
import time
from uuid import uuid4

BASE_URL = "http://127.0.0.1:8000"
MASTER_KEY = "dog123"

def setup_lender():
    print("\n--- [1/2] Creating Lender ---")
    lender_data = {
        "startup_id": str(uuid4()),
        "lender_name": "MVP Tester",
        "country": "KE",
        "status": "Active"
    }
    headers = {"X-Master-API-Key": MASTER_KEY}
    
    try:
        r = requests.post(f"{BASE_URL}/lenders", headers=headers, json=lender_data)
        if r.status_code not in [200, 201]:
            print(f"FAIL: {r.status_code} - {r.text}")
            return None, None
        
        res = r.json()
        api_key = res["data"]["lender_api_key"]
        lender_id = res["resource_id"]
        print(f"SUCCESS: Lender {lender_id} created.")
        print(f"API Key: {api_key}")
        return api_key, lender_id
    except Exception as e:
        print(f"ERROR: {e}")
        return None, None

def upload_files(api_key, directory):
    print("\n--- [2/2] Uploading Files ---")
    # Order matters for dependencies if any
    files = [
        ("borrowers", "borrowers.csv"),
        ("loan", "loans.csv"),
        ("collateral-valuation", "collateral_valuation.csv"),
        ("collateral", "collateral.csv"),
        ("scheduled-repayment", "scheduled_repayments.csv"),
        ("payment", "actual_payments.csv")
    ]
    
    headers = {
        "X-API-Key": api_key,
        "X-Master-API-Key": MASTER_KEY
    }
    
    for endpoint, filename in files:
        path = os.path.join(directory, filename)
        if not os.path.exists(path):
            print(f"SKIP: {filename} not found")
            continue
            
        print(f"UPLOADING: {filename} -> /csv-uploads/{endpoint}")
        try:
            with open(path, 'rb') as f:
                r = requests.post(
                    f"{BASE_URL}/csv-uploads/{endpoint}",
                    headers=headers,
                    files={'file': f},
                    timeout=60
                )
                
            if r.status_code in [200, 201]:
                print(f"  ✅ OK: {r.json().get('status')}")
            else:
                print(f"  ❌ ERROR {r.status_code}: {r.text}")
        except Exception as e:
            print(f"  ❌ REQUEST FAILED: {e}")
        
        # Small delay between uploads
        time.sleep(1)

if __name__ == "__main__":
    data_dir = "DemoFolder/FakeData/1"
    
    print(f"Targeting API at {BASE_URL}")
    key, lid = setup_lender()
    if key:
        print("Waiting 2s for cache sync...")
        time.sleep(2)
        upload_files(key, data_dir)
