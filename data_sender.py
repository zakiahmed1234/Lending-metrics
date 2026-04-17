import os
import argparse
import requests
import time

# Configuration for Demo
API_BASE_URL = "http://localhost:8001"
DEMO_LENDER_API_KEY = "P9s2IrDRGirTadet4VFNVnLnPJxhjUbQ5Rndcc4Pd4o="
MASTER_API_KEY = "dog123"
UPLOAD_RETRIES = 3

def upload_csv_file(file_path):
    filename = os.path.basename(file_path).lower()
    
    # Priority list for matching filenames to endpoints
    mapping = [
        ("collateral_valuation", "collateral-valuation"),
        ("collateral", "collateral"),
        ("scheduled_repayments", "scheduled-repayment"),
        ("actual_payments", "payment"),
        ("borrowers", "borrowers"),
        ("loans", "loan")
    ]
    
    endpoint_suffix = None
    for key, suffix in mapping:
        if key in filename:
            endpoint_suffix = suffix
            break

    if not endpoint_suffix:
        print(f"⚠️ Skipping {filename}: Unknown file type")
        return False

    url = f"{API_BASE_URL}/csv-uploads/{endpoint_suffix}"
    headers = {
        "X-API-Key": DEMO_LENDER_API_KEY, 
        "X-Master-API-Key": MASTER_API_KEY
    }

    print(f"🚀 Sending {filename} to /{endpoint_suffix}...")

    for attempt in range(1, UPLOAD_RETRIES + 1):
        try:
            with open(file_path, 'rb') as f:
                response = requests.post(url, headers=headers, files={'file': f}, timeout=60)
            
            if response.status_code in [200, 201]:
                print(f"  ✅ [OK] {filename}")
                return True
            
            print(f"  ❌ [Attempt {attempt}] Error {response.status_code}: {response.text[:100]}")
            
        except Exception as e:
            print(f"  ❌ [Attempt {attempt}] Connection issue: {e}")

        time.sleep(2)
    
    return False

def main():
    parser = argparse.ArgumentParser(description="Upload Demo Data to Waafir API")
    parser.add_argument("--dir", default="FakeData", help="Directory containing CSV files")
    args = parser.parse_args()

    if not os.path.exists(args.dir):
        print(f"🛑 Error: Directory {args.dir} not found.")
        return

    # Specific order to ensure dependencies are met (though API is sync in demo)
    order = ["borrowers", "loans", "collateral_valuation", "collateral", "scheduled_repayments", "actual_payments"]
    all_files = [f for f in os.listdir(args.dir) if f.endswith('.csv')]
    
    processed_files = set()

    print(f"📡 Starting Data Upload to {API_BASE_URL}...\n")

    for tag in order:
        matches = [f for f in all_files if tag in f.lower() and f not in processed_files]
        for f in sorted(matches):
            upload_csv_file(os.path.join(args.dir, f))
            processed_files.add(f)
            time.sleep(0.5) # Slight pause between files

    print(f"\n🏁 Data Sender complete. Use 'docker exec demo-api python metric_runner.py' to process analytics.")

if __name__ == "__main__":
    main()
