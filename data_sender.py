import os
import csv
import argparse
import requests
import time

API_BASE_URL = "http://127.0.0.1:8000"
MASTER_API_KEY = "dog123"
UPLOAD_RETRIES = 5
RETRY_DELAY = 2 

def create_lender(lender_dir):
    lender_csv_path = os.path.join(lender_dir, "lender.csv")
    with open(lender_csv_path, mode='r', encoding='utf-8') as f:
        lender_payload = next(csv.DictReader(f))

    print(f"\n--- Step 1: Creating Lender ---")
    headers = {"X-Master-API-Key": MASTER_API_KEY, "Content-Type": "application/json"}
    
    response = requests.post(f"{API_BASE_URL}/lenders", headers=headers, json=lender_payload)
    response.raise_for_status()
    lender_id = response.json().get("resource_id")
    api_key = response.json().get("data", {}).get("lender_api_key")
    print(f"[Success] Lender Created: {lender_id}")
    return api_key, lender_id

def upload_csv_file(lender_api_key, file_path):
    filename = os.path.basename(file_path).lower()
    
    # FIX: Priority list to ensure specific names match before general ones
    mapping = [
        ("collateral_valuation", "collateral-valuation"),
        ("collateral", "collateral"),
        ("scheduled", "scheduled-repayment"),
        ("actual_payment", "payment"),
        ("borrower", "borrowers"),
        ("loan", "loan")
    ]
    
    # FIX: Iterate through priority list and break on first match
    endpoint_suffix = "payment"
    for key, suffix in mapping:
        if key in filename:
            endpoint_suffix = suffix
            break

    url = f"{API_BASE_URL}/csv-uploads/{endpoint_suffix}"
    headers = {"X-API-Key": lender_api_key, "X-Master-API-Key": MASTER_API_KEY}

    print(f"[Upload] Sending {filename} to /{endpoint_suffix}")

    for attempt in range(1, UPLOAD_RETRIES + 1):
        try:
            with open(file_path, 'rb') as f:
                response = requests.post(url, headers=headers, files={'file': f}, timeout=30)
            
            if response.status_code in [200, 201]:
                print(f"  [OK] {filename}")
                return True
            
            print(f"  [Attempt {attempt}] Error {response.status_code}: {response.text[:100]}")
            
        except Exception as e:
            print(f"  [Attempt {attempt}] Connection issue: {e}")

        sleep_time = RETRY_DELAY ** attempt
        print(f"  Waiting {sleep_time}s...")
        time.sleep(sleep_time)
    
    return False

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("lender_dir")
    args = parser.parse_args()

    key, lender_id = create_lender(args.lender_dir)
    
    print("\n[Wait] Giving server 10s to initialize S3 and DB...")
    time.sleep(3)

    # FIX: Specific 'collateral_valuation' MUST come before 'collateral'
    order = ["borrower", "loan", "collateral_valuation", "collateral", "scheduled", "actual_payment"]
    all_files = [f for f in os.listdir(args.lender_dir) if f.endswith('.csv') and f != "lender.csv"]
    
    # FIX: Track processed files to prevent 'collateral_valuation' being uploaded twice
    processed_files = set()

    for tag in order:
        matches = [f for f in all_files if tag in f.lower() and f not in processed_files]
        for f in sorted(matches):
            upload_csv_file(key, os.path.join(args.lender_dir, f))
            processed_files.add(f)
            time.sleep(2)

if __name__ == "__main__":
    main()
