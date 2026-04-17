import os
import boto3
import re
from datetime import datetime
from dotenv import load_dotenv

# Import the refactored classes
from app.writing.recursive_engine import BNPLJob
from app.writing.write_metrics_onto_s3 import MetricsJob
from app.writing.setup_database import TrinoSetupJob

load_dotenv()

def get_active_lenders_minio():
    """Scans local MinIO to find all lender_ids that have data."""
    endpoint_url = os.getenv("S3_ENDPOINT", "http://localhost:9000")
    access_key = os.getenv("S3_ACCESS_KEY", "admin")
    secret_key = os.getenv("S3_SECRET_KEY", "password123")
    bucket_name = os.getenv("BUCKET_NAME", "zakis-parquet-storage")
    
    s3 = boto3.client(
        's3',
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="us-east-1"
    )
    
    active_lenders = set()
    
    # In Demo, we look for any lender_id folder in FakeData/
    prefix = "FakeData/"
    try:
        paginator = s3.get_paginator('list_objects_v2')
        for page in paginator.paginate(Bucket=bucket_name, Prefix=prefix):
            for obj in page.get('Contents', []):
                key = obj['Key']
                match = re.search(r'lender_id=([^/]+)', key)
                if match:
                    active_lenders.add(match.group(1))
    except Exception as e:
        print(f"⚠️ Error scanning MinIO: {e}")
    
    # Default to our demo lender if none found
    if not active_lenders:
        active_lenders.add("LENDER_20260215211159_62T")
        
    return sorted(list(active_lenders)), "2026-04-17"

def main():
    print("🚀 Starting High-Fidelity Demo Metric Runner...")
    
    # 0. Initial Setup: Ensure Trino/Hive tables are registered
    try:
        setup = TrinoSetupJob()
        setup.execute_ddl()
        print("")
    except Exception as e:
        print(f"⚠️ Warning: Trino Setup failed: {e}\n")

    # 1. Find who to process
    lenders, target_date = get_active_lenders_minio()
    print(f"📅 Target Date: {target_date}")
    print(f"👥 Found {len(lenders)} active lenders: {lenders}\n")

    for lender_id in lenders:
        print(f"--- Processing Lender: {lender_id} ---")
        try:
            # STEP 1: DUCKDB ENGINE (Loan State)
            print("  ⚙️  Running DuckDB Recursive Engine...")
            engine = BNPLJob(lender_id=lender_id, target_date=target_date)
            engine.run_engine()
            
            # STEP 2: TRINO ANALYTICS (Metrics)
            print("  📊 Running Trino Analytics Engine...")
            metrics = MetricsJob(lender_id=lender_id, target_date=target_date)
            metrics.run_metrics()
            
            print(f"  ✅ Finished {lender_id} successfully.\n")
        except Exception as e:
            print(f"  🛑 Pipeline Failed for {lender_id}: {e}\n")

    print(f"🏁 Demo Metric Runner complete.")

if __name__ == "__main__":
    main()
