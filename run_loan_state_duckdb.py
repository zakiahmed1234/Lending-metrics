import duckdb
import os
from datetime import datetime

def run_loan_state_duckdb(lender_id, target_date='2026-04-17'):
    # Standardize date
    dt = datetime.strptime(target_date, '%Y-%m-%d')
    
    con = duckdb.connect(database=':memory:')
    con.execute("INSTALL httpfs; LOAD httpfs;")
    
    # Configure S3 connection for MinIO
    con.execute("SET s3_endpoint='localhost:9000';")
    con.execute("SET s3_access_key_id='admin';")
    con.execute("SET s3_secret_access_key='password123';")
    con.execute("SET s3_use_ssl=false;")
    con.execute("SET s3_url_style='path';")
    
    bucket_name = 'zakis-parquet-storage'
    
    print(f"📦 Registering views for lender {lender_id} up to {target_date}...")
    
    # Register tables as views using Hive partitioning
    tables = ["loans", "actual_payments"]
    for table in tables:
        s3_path = f"s3://{bucket_name}/FakeData/{table}/lender_id={lender_id}/**/*.parquet"
        
        # We use hive_partitioning=1 to automatically get lender_id, year, month, day columns from path
        con.execute(f"""
            CREATE OR REPLACE VIEW {table} AS 
            SELECT * FROM read_parquet('{s3_path}', hive_partitioning=1)
            WHERE make_date(CAST(year AS INTEGER), CAST(month AS INTEGER), CAST(day AS INTEGER)) <= CAST('{target_date}' AS DATE)
        """)

    print(f"⚙️ Running Recursive Loan State Engine...")
    sql_file_path = 'DemoFolder/sql/recursive_loan_state.sql'
    with open(sql_file_path, 'r') as f:
        raw_sql = f.read()
    
    # DuckDB's generate_series might need CAST if it's not TIMESTAMP
    # The original SQL uses:
    # CROSS JOIN generate_series(
    #     DATE_TRUNC('month', CAST(l.origination_date AS DATE))::TIMESTAMP,
    #     (DATE_TRUNC('month', CAST(l.origination_date AS DATE)) + INTERVAL '120 months')::TIMESTAMP,
    #     INTERVAL '1 month'
    # ) AS gs(period_date);
    
    # Let's ensure origination_date is CAST correctly in DuckDB.
    # Actually, DuckDB's generate_series for timestamps works fine.

    # Execute each statement split by semicolon
    statements = [s.strip() for s in raw_sql.split(';') if s.strip()]
    for stmt in statements:
        try:
            con.execute(stmt)
        except Exception as e:
            print(f"❌ Error executing statement: {stmt[:100]}...")
            print(f"Detail: {e}")
            raise

    # Export back to MinIO
    output_path = (
        f"s3://{bucket_name}/analytics/"
        f"lender_id={lender_id}/"
        f"year={dt.year}/month={dt.month:02d}/day={dt.day:02d}/"
        f"loan_state.parquet"
    )
    
    print(f"📡 Exporting loan_state to: {output_path}")
    
    con.execute(f"""
        COPY (
            SELECT * EXCLUDE (period_start), 
                   period_start::VARCHAR as period_start 
            FROM loan_state
        ) TO '{output_path}' (FORMAT PARQUET);
    """)
    
    print("✅ Loan State Metrics complete.")

if __name__ == "__main__":
    # Use the demo lender ID from our successful upload
    run_loan_state_duckdb(lender_id='LENDER_20260215211159_62T')
