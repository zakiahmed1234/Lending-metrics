import requests
import json
import os
import time
import boto3
from datetime import datetime

# --- CONFIGURATION ---
BASE_URL = "http://localhost:8000"
MASTER_API_KEY = "dog123"
LENDER_DATA = {
    "startup_id": "0d515d41-d15c-4dc5-83e8-276801bf5f15",
    "lender_name": "Quantum Financial",
    "country": "US",
    "status": "Active"
}
FAKE_DATA_DIR = "FakeData/1"
CSV_FILES = {
    "borrowers": "borrowers.csv",
    "collateral-valuation": "collateral_valuation.csv",
    "collateral": "collateral.csv",
    "loan": "loans.csv",
    "payment": "actual_payments.csv",
    "scheduled-repayment": "scheduled_repayments.csv"
}

# S3 / MinIO Configuration (for downloading the final JSON)
S3_CONFIG = {
    "endpoint_url": "http://localhost:9000",
    "aws_access_key_id": "admin",
    "aws_secret_access_key": "password123",
    "bucket": "zakis-parquet-storage"
}

def run_step(name, func):
    print(f"\n>>> Step: {name}")
    try:
        return func()
    except Exception as e:
        print(f"FAILED: {e}")
        exit(1)

def clear_minio():
    resp = requests.post(
        f"{BASE_URL}/maintenance/clear-minio",
        headers={"X-Master-API-Key": MASTER_API_KEY}
    )
    print(resp.json())
    return resp.json()

def create_lender():
    resp = requests.post(
        f"{BASE_URL}/lenders",
        headers={"X-Master-API-Key": MASTER_API_KEY, "Content-Type": "application/json"},
        json=LENDER_DATA
    )
    data = resp.json()
    if 'resource_id' not in data:
        raise Exception(f"Lender creation failed: {data}")
    print(f"Created Lender: {data['resource_id']}")
    return data['resource_id'], data['data']['lender_api_key']

def upload_csvs(lender_id, api_key):
    for endpoint, filename in CSV_FILES.items():
        file_path = os.path.join(FAKE_DATA_DIR, filename)
        print(f"Uploading {filename}...")
        with open(file_path, 'rb') as f:
            resp = requests.post(
                f"{BASE_URL}/csv-uploads/{endpoint}",
                headers={"X-API-Key": api_key, "X-Master-API-Key": MASTER_API_KEY},
                files={"file": f}
            )
            if resp.status_code != 200:
                print(f"Upload failed for {filename}: {resp.text}")
    print("All CSVs uploaded.")

def sync_trino():
    # We use the trino-dbapi to ensure the SQL engine sees the new files
    import trino
    conn = trino.dbapi.connect(
        host='localhost', port=8080, user='admin', catalog='hive', schema='demo'
    )
    cur = conn.cursor()
    tables = [
        'lenders', 'borrowers', 'loans', 'scheduled_repayments', 
        'actual_payments', 'collateral', 'collateral_valuation', 'loan_state'
    ]
    for table in tables:
        print(f"Syncing {table}...")
        try:
            cur.execute(f"CALL system.sync_partition_metadata(schema_name => 'demo', table_name => '{table}', mode => 'ADD')")
            cur.fetchall()
        except Exception as e:
            print(f"  Warning syncing {table}: {e}")
    conn.close()

def run_metrics(lender_id):
    print(f"Triggering metrics for {lender_id}...")
    resp = requests.post(
        f"{BASE_URL}/maintenance/run-metrics/{lender_id}",
        headers={"X-Master-API-Key": MASTER_API_KEY}
    )
    data = resp.json()
    print(f"Pipeline Stats: {data.get('pipeline_stats')}")
    return data

def download_graphs(lender_id):
    # Construct the S3 path based on today's date
    now = datetime.now()
    s3_key = (
        f"reporting/plotly_graphs/lender_id={lender_id}/"
        f"year={now.year}/month={now.month:02d}/day={now.day:02d}/graphs.json"
    )
    
    s3 = boto3.client('s3', 
        endpoint_url=S3_CONFIG['endpoint_url'],
        aws_access_key_id=S3_CONFIG['aws_access_key_id'],
        aws_secret_access_key=S3_CONFIG['aws_secret_access_key'],
        region_name='eu-west-2'
    )
    print(f"Downloading {s3_key}...")
    obj = s3.get_object(Bucket=S3_CONFIG['bucket'], Key=s3_key)
    return json.loads(obj['Body'].read().decode('utf-8'))

def generate_html(lender_id, graphs):
    html_template = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Waafir Metrics Report</title>
        <script src="https://cdn.plot.ly/plotly-latest.min.js"></script>
        <style>
            body { font-family: sans-serif; margin: 20px; background-color: #f4f4f4; }
            .chart-container { background: white; margin-bottom: 30px; padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
            h1 { color: #333; }
            h2 { color: #555; border-bottom: 2px solid #eee; padding-bottom: 10px; }
        </style>
    </head>
    <body>
        <h1>Waafir Analytics Report - Lender: {lender_id}</h1>
        <div id="charts"></div>
        <script>
            const graphs = {graphs_json};
            const chartsDiv = document.getElementById('charts');
            for (const [name, graphData] of Object.entries(graphs)) {
                const container = document.createElement('div');
                container.className = 'chart-container';
                const title = document.createElement('h2');
                title.innerText = name.replace(/_/g, ' ').toUpperCase();
                container.appendChild(title);
                const plotDiv = document.createElement('div');
                plotDiv.id = 'plot-' + name;
                container.appendChild(plotDiv);
                chartsDiv.appendChild(container);
                const data = JSON.parse(graphData);
                Plotly.newPlot(plotDiv.id, data.data, data.layout);
            }
        </script>
    </body>
    </html>
    """
    final_html = html_template.replace("{lender_id}", lender_id).replace("{graphs_json}", json.dumps(graphs))
    filename = f"report_{lender_id}.html"
    with open(filename, 'w') as f:
        f.write(final_html)
    print(f"Report saved to: {filename}")

if __name__ == "__main__":
    # 1. Clear
    run_step("Clear MinIO", clear_minio)
    
    # 2. Setup Lender
    lender_id, api_key = run_step("Create Lender", create_lender)
    
    # 3. Upload Data
    run_step("Upload CSVs", lambda: upload_csvs(lender_id, api_key))
    
    # 4. Sync SQL Engine
    print("Waiting 10s for parquet conversion...")
    time.sleep(10)
    run_step("Sync Trino Partitions", sync_trino)
    
    # 5. Run Metrics
    run_step("Execute Metrics Pipeline", lambda: run_metrics(lender_id))
    
    # 6. Finalize
    graphs = run_step("Download Plotly JSON", lambda: download_graphs(lender_id))
    run_step("Generate HTML Report", lambda: generate_html(lender_id, graphs))
    
    print("\n✅ End-to-end flow completed successfully.")
