import os
import duckdb
from dotenv import load_dotenv
from datetime import datetime

load_dotenv()

class BNPLJob:
    def __init__(self, lender_id, target_date=None):
        self.lender_id = lender_id
        # Standardize date to YYYY-MM-DD
        self.target_date = target_date or datetime.now().strftime('%Y-%m-%d')
        self.dt = datetime.strptime(self.target_date, '%Y-%m-%d')
        
        self.bucket = os.getenv('PARQUET_AWS_STORAGE_BUCKET')
        self.region = os.getenv('AWS_REGION', 'eu-west-2')
        self.con = self._setup_duckdb()

    def _setup_duckdb(self):
        """Initializes DuckDB with S3 access."""
        con = duckdb.connect(database=':memory:')
        con.execute("INSTALL httpfs; LOAD httpfs;")
        con.execute(f"""
            CREATE OR REPLACE SECRET (
                TYPE S3, PROVIDER credential_chain, CHAIN 'env',
                REGION '{self.region}'
            );
        """)
        return con

    def _clean_sql_placeholders(self, raw_sql):
        """
        The 'Mismatched Input' Fix:
        Replaces both {{var}} and ${var} with real values.
        """
        replacements = {
            '{{lender_id}}': f"'{self.lender_id}'",
            '${lender_id}': f"'{self.lender_id}'",
            '{{year}}': str(self.dt.year),
            '${year}': str(self.dt.year),
            '{{month}}': f"{self.dt.month:02d}",
            '${month}': f"{self.dt.month:02d}",
            '{{day}}': f"{self.dt.day:02d}",
            '${day}': f"{self.dt.day:02d}"
        }
        for placeholder, value in replacements.items():
            raw_sql = raw_sql.replace(placeholder, value)
        return raw_sql

    def build_cumulative_views(self):
        """Creates views for historical data up to target_date."""
        print(f"📦 Gathering history for {self.lender_id} up to {self.target_date}...")
        
        tables = ["loans", "actual_payments", "scheduled_repayments"]
        for table in tables:
            # Recursive glob ensures we find files even if hierarchy varies slightly
            s3_path = f"s3://{self.bucket}/{table}/lender_id={self.lender_id}/**/*.parquet"
            
            self.con.execute(f"""
                CREATE OR REPLACE VIEW {table} AS 
                SELECT * FROM read_parquet('{s3_path}', hive_partitioning=1)
                WHERE make_date(year, month, day) <= CAST('{self.target_date}' AS DATE)
            """)

    def run_recursion(self, sql_file_path='sql/recursive_loan_state.sql'):
        """Executes the recursive logic to calculate cumulative state."""
        print(f"⚙️ Running Recursive Engine...")
        if not os.path.exists(sql_file_path):
            raise FileNotFoundError(f"SQL file missing: {sql_file_path}")

        with open(sql_file_path, 'r') as f:
            raw_sql = f.read()
        
        # Apply the placeholder fix here
        formatted_sql = self._clean_sql_placeholders(raw_sql)
        
        # Execute each statement (DuckDB needs them split by semicolon)
        statements = [s.strip() for s in formatted_sql.split(';') if s.strip()]
        for stmt in statements:
            self.con.execute(stmt)

    def export_to_s3(self):
        """Exports results to S3 analytics folder."""
        # MATCHES ATHENA DDL: lender_id -> year -> month -> day
        output_path = (
            f"s3://{self.bucket}/analytics/"
            f"lender_id={self.lender_id}/"
            f"year={self.dt.year}/month={self.dt.month:02d}/day={self.dt.day:02d}/"
            f"loan_state.parquet"
        )
        
        print(f"📡 Exporting state to: {output_path}")
        
        # Casting period_start to VARCHAR prevents timestamp parity issues in Athena
        self.con.execute(f"""
            COPY (
                SELECT * EXCLUDE (period_start), 
                       period_start::VARCHAR as period_start 
                FROM loan_state
            ) TO '{output_path}' (FORMAT PARQUET);
        """)

    # --- ORCHESTRATOR ALIGNMENT METHODS ---
    def run_engine(self):
        """Called by main.py"""
        self.build_cumulative_views()
        self.run_recursion()

    def export_to_athena(self):
        """Called by main.py"""
        self.export_to_s3()

if __name__ == "__main__":
    # Local test run
    job = BNPLJob(lender_id='101', target_date='2026-02-05')
    job.run_engine()
    job.export_to_athena()
