import os
import duckdb
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

class BNPLJob:
    def __init__(self, lender_id, target_date='2026-04-17'):
        self.lender_id = lender_id
        self.target_date = target_date
        self.dt = datetime.strptime(target_date, '%Y-%m-%d')
        
        # Configuration for local MinIO (Docker network or localhost)
        self.s3_endpoint = os.getenv("S3_ENDPOINT", "minio:9000").replace("http://", "")
        self.s3_access_key = os.getenv("S3_ACCESS_KEY", "admin")
        self.s3_secret_key = os.getenv("S3_SECRET_KEY", "password123")
        self.bucket_name = os.getenv("BUCKET_NAME", "zakis-parquet-storage")
        
        self.con = self._setup_duckdb()

    def _setup_duckdb(self):
        con = duckdb.connect(database=':memory:')
        con.execute("INSTALL httpfs; LOAD httpfs;")
        
        # Configure S3 connection
        con.execute(f"SET s3_endpoint='{self.s3_endpoint}';")
        con.execute(f"SET s3_access_key_id='{self.s3_access_key}';")
        con.execute(f"SET s3_secret_access_key='{self.s3_secret_key}';")
        con.execute("SET s3_use_ssl=false;")
        con.execute("SET s3_url_style='path';")
        return con

    def build_cumulative_views(self):
        print(f"📦 Registering views for lender {self.lender_id} up to {self.target_date}...")
        
        # Register tables as views using Hive partitioning
        tables = ["loans", "actual_payments"]
        for table in tables:
            s3_path = f"s3://{self.bucket_name}/FakeData/{table}/lender_id={self.lender_id}/**/*.parquet"
            
            # We use hive_partitioning=1 to automatically get lender_id, year, month, day columns from path
            self.con.execute(f"""
                CREATE OR REPLACE VIEW {table} AS 
                SELECT * FROM read_parquet('{s3_path}', hive_partitioning=1)
                WHERE make_date(CAST(year AS INTEGER), CAST(month AS INTEGER), CAST(day AS INTEGER)) <= CAST('{self.target_date}' AS DATE)
            """)

    def run_recursion(self, sql_file_path=None):
        print(f"⚙️ Running Recursive Loan State Engine...")
        if not sql_file_path:
            # Try to find it relative to DemoFolder root
            sql_file_path = os.path.join(os.getcwd(), 'sql', 'recursive_loan_state.sql')
            
        with open(sql_file_path, 'r') as f:
            raw_sql = f.read()
        
        # Execute each statement split by semicolon
        statements = [s.strip() for s in raw_sql.split(';') if s.strip()]
        for stmt in statements:
            try:
                self.con.execute(stmt)
            except Exception as e:
                print(f"❌ Error executing statement: {stmt[:100]}...")
                print(f"Detail: {e}")
                raise

    def export_to_s3(self):
        output_path = (
            f"s3://{self.bucket_name}/analytics/"
            f"lender_id={self.lender_id}/"
            f"year={self.dt.year}/month={self.dt.month:02d}/day={self.dt.day:02d}/"
            f"loan_state.parquet"
        )
        
        print(f"📡 Exporting loan_state to: {output_path}")
        
        self.con.execute(f"""
            COPY (
                SELECT * EXCLUDE (period_start), 
                       period_start::VARCHAR as period_start 
                FROM loan_state
            ) TO '{output_path}' (FORMAT PARQUET);
        """)
        print("✅ Loan State Metrics complete.")

    def run_engine(self):
        self.build_cumulative_views()
        self.run_recursion()
        self.export_to_s3()

if __name__ == "__main__":
    job = BNPLJob(lender_id='LENDER_20260215211159_62T')
    job.run_engine()
