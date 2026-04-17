import duckdb
import os

def setup_duckdb_hive():
    # Use a persistent database file
    db_path = 'waafir_metadata.db'
    if os.path.exists(db_path):
        os.remove(db_path)
        
    con = duckdb.connect(db_path)
    
    # Configure S3 connection for MinIO
    con.execute("INSTALL httpfs;")
    con.execute("LOAD httpfs;")
    con.execute("SET s3_endpoint='localhost:9000';")
    con.execute("SET s3_access_key_id='admin';")
    con.execute("SET s3_secret_access_key='password123';")
    con.execute("SET s3_use_ssl=false;")
    con.execute("SET s3_url_style='path';")
    
    bucket_name = 'zakis-parquet-storage'
    
    tables = [
        'borrowers',
        'loans',
        'scheduled_repayments',
        'collateral',
        'collateral_valuation',
        'actual_payments',
        'lenders'
    ]
    
    print(f"Creating Hive-style tables in DuckDB from s3://{bucket_name}/FakeData/...")
    
    for table in tables:
        print(f"Registering table: {table}")
        
        # Hive partitioning pattern: bucket/FakeData/table/lender_id=*/year=*/month=*/day=*/file.parquet
        s3_path = f"s3://{bucket_name}/FakeData/{table}/*/*/*/*/*.parquet"
        
        try:
            # Create a view that automatically handles Hive partitioning
            con.execute(f"""
                CREATE VIEW {table} AS 
                SELECT * FROM read_parquet('{s3_path}', hive_partitioning = true);
            """)
            
            # Check row count
            count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"  ✅ {table} registered with {count} rows.")
            
            # Show schema (including partitions)
            columns = con.execute(f"DESCRIBE {table}").fetchall()
            col_names = [col[0] for col in columns]
            print(f"  Columns: {', '.join(col_names)}")
            
        except Exception as e:
            print(f"  ❌ Failed to register {table}: {e}")
            
    print("\n✅ Hive metadata store (DuckDB) setup complete.")
    print(f"Metadata saved to: {os.path.abspath(db_path)}")
    
    con.close()

if __name__ == "__main__":
    setup_duckdb_hive()
