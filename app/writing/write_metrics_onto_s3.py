import trino
import time
import os
import re
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

class BNPLAnalyticsJob:
    def __init__(self, lender_id, target_date=None):
        # 1. Identity & Context
        self.lender_id = lender_id
        
        # Standardized date parsing
        self.target_date = target_date or datetime.now().strftime('%Y-%m-%d')
        dt = datetime.strptime(self.target_date, '%Y-%m-%d')
        self.year = dt.year
        self.month = dt.month
        self.day = dt.day
        
        # 2. Trino Configuration
        self.bucket = os.getenv('PARQUET_AWS_STORAGE_BUCKET')
        self.catalog = 'hive'
        self.schema = 'demo'  # Updated from waafir to demo
        
        # Trino host is 'trino' inside docker network
        self.trino_host = os.getenv('TRINO_HOST', 'trino')
        self.trino_port = int(os.getenv('TRINO_PORT', 8080))
        self.trino_user = os.getenv('TRINO_USER', 'admin')

        print(f"🔧 Configuring Trino Connection (Host: {self.trino_host}:{self.trino_port}, User: {self.trino_user})")

        # 3. Pathing Logic
        self.partition_path = (
            f"lender_id={self.lender_id}/"
            f"year={self.year}/"
            f"month={self.month:02d}/"
            f"day={self.day:02d}"
        )
        
        # 4. Report Definitions
        self.report_map = [
            ('sql/metrics/credit_metrics', 'credit_metrics'),
            ('sql/metrics/risk_metrics', 'risk_metrics'),
            ('sql/metrics/pricing_metrics', 'pricing_metrics'),
            ('sql/metrics/impact_metrics', 'impact_metrics')
        ]

    def _get_trino_conn(self):
        return trino.dbapi.connect(
            host=self.trino_host,
            port=self.trino_port,
            user=self.trino_user,
            catalog=self.catalog,
            schema=self.schema,
        )

    def _prepare_sql(self, sql):
        # Trino specific: ensure we use the correct schema for tables
        # Replace occurrences of hive.waafir with hive.demo
        sql = sql.replace('hive.waafir', f'{self.catalog}.{self.schema}')
        
        # In Trino partitions are often VARCHAR, but comparisons like year > 2024 fail if year is VARCHAR.
        # We wrap the placeholders in CAST(... AS INTEGER) for the date parts.
        
        start_dt = {"y": 2020, "m": 1, "d": 1} 

        replacements = {
            '${lender_id}': f"'{self.lender_id}'",
            '{{lender_id}}': f"'{self.lender_id}'",
            '${start_year}': f"'{start_dt['y']}'",
            '${start_month}': f"'{start_dt['m']}'",
            '${start_day}': f"'{start_dt['d']}'",
            '${end_year}': f"'{self.year}'",
            '${end_month}': f"'{int(self.month)}'",
            '${end_day}': f"'{int(self.day)}'",
            '{{year}}': f"'{self.year}'",
            '{{month}}': f"'{int(self.month)}'",
            '{{day}}': f"'{int(self.day)}'"
        }
        
        for placeholder, value in replacements.items():
            sql = sql.replace(placeholder, value)
        
        return sql

    def _run_trino_query(self, sql, s3_output, metric_name, persistent=False):
        safe_metric = re.sub(r'[^a-zA-Z0-9_]', '_', metric_name)
        target_table = safe_metric if persistent else f"tmp_{safe_metric}_{int(time.time())}"
        
        conn = self._get_trino_conn()
        cur = conn.cursor()

        # Drop if it exists to allow reruns
        try:
            print(f"  > Ensuring {target_table} is dropped...")
            cur.execute(f"DROP TABLE IF EXISTS {self.catalog}.{self.schema}.{target_table}")
            cur.fetchall()
        except Exception as drop_err:
            print(f"  ⚠️ Warning: Initial drop failed for {target_table}: {drop_err}")

        # Trino CTAS syntax
        ctas_sql = f"""
        CREATE TABLE {self.catalog}.{self.schema}.{target_table} 
        WITH (
            format = 'PARQUET', 
            external_location = '{s3_output}'
        ) AS {sql}
        """
        
        try:
            print(f"  > Executing CTAS for {metric_name} (Table: {target_table})...")
            cur.execute(ctas_sql)
            print(f"  > CTAS executed, fetching all...")
            cur.fetchall() # Ensure query completes
            
            # Get row count from the newly created table
            print(f"  > Getting row count for {target_table}...")
            cur.execute(f"SELECT count(*) FROM {self.catalog}.{self.schema}.{target_table}")
            rows = cur.fetchone()[0]
            print(f"  > Row count: {rows}")
            
            # Cleanup temp table metadata (this keeps the S3 data)
            if not persistent:
                try:
                    print(f"  > Dropping temp table {target_table}...")
                    cur.execute(f"DROP TABLE IF EXISTS {self.catalog}.{self.schema}.{target_table}")
                    cur.fetchall()
                    print(f"  > Temp table dropped.")
                except Exception as drop_err:
                    print(f"  ⚠️ Warning: Failed to drop temp table {target_table}: {drop_err}")
            
            return True, rows
        except Exception as e:
            print(f"  ❌ Error in _run_trino_query: {str(e)}")
            return False, str(e)
        finally:
            cur.close()
            conn.close()

    def run_metric(self, local_path, s3_folder_name, metric_name, persistent=False):
        if not os.path.exists(local_path):
            return False, f"File not found: {local_path}"

        with open(local_path, 'r') as f:
            raw_sql = f.read().strip().rstrip(';')

        final_sql = self._prepare_sql(raw_sql)
        # S3 path for Trino MUST use s3a:// in this environment
        output_path = f"s3a://{self.bucket}/reporting/{s3_folder_name}/{metric_name}/{self.partition_path}/"
        
        return self._run_trino_query(final_sql, output_path, metric_name, persistent=persistent)

    def execute_pipeline(self):
        print("-" * 50)
        print(f"🚀 STARTING METRICS: {self.lender_id} for {self.target_date}")
        stats = {"success": 0, "failed": 0, "empty": 0}
        
        # 1. RUN FOUNDATION FIRST
        foundation_base = 'instalment_delinquency'
        foundation_unique = f"fnd_{foundation_base}_{int(time.time())}"
        priority_file = f'sql/metrics/risk_metrics/{foundation_base}_maker.sql'
        
        print(f"🔍 Checking foundation file: {priority_file}")
        if not os.path.exists(priority_file):
            print(f"❌ Foundation file not found: {priority_file}")
            priority_file = os.path.join(os.getcwd(), priority_file)
            if not os.path.exists(priority_file):
                print(f"❌ Foundation file STILL not found.")
                return stats

        print(f"📡 Trino Running: {foundation_base} (Foundation Table: {foundation_unique})...")
        
        with open(priority_file, 'r') as f:
            raw_sql = f.read().strip().rstrip(';')
        final_sql = self._prepare_sql(raw_sql)
        output_path = f"s3a://{self.bucket}/reporting/risk_metrics/{foundation_base}/{self.partition_path}/"
        
        # Custom CTAS for unique foundation
        ctas_sql = f"CREATE TABLE {self.catalog}.{self.schema}.{foundation_unique} WITH (format = 'PARQUET', external_location = '{output_path}') AS {final_sql}"
        
        conn = self._get_trino_conn()
        cur = conn.cursor()
        try:
            cur.execute(f"DROP TABLE IF EXISTS {self.catalog}.{self.schema}.{foundation_unique}")
            cur.fetchall()
            cur.execute(ctas_sql)
            cur.fetchall()
            
            # Verify row count
            cur.execute(f"SELECT count(*) FROM {self.catalog}.{self.schema}.{foundation_unique}")
            rows = cur.fetchone()[0]
            print(f"✅ Foundation ready. Rows: {rows}")
            stats["success"] += 1
        except Exception as e:
            print(f"🛑 CRITICAL FAILURE in foundation: {e}")
            return stats
        finally:
            cur.close()
            conn.close()

        # 2. RUN ALL OTHER METRICS
        for local_dir, s3_folder in self.report_map:
            print(f"🔍 Checking directory: {local_dir}")
            if not os.path.exists(local_dir): 
                print(f"❌ Directory not found: {local_dir}")
                continue

            for file in sorted(os.listdir(local_dir)):
                if file.endswith(".sql") and "maker" not in file and foundation_base not in file:
                    m_name = file.replace(".sql", "")
                    full_path = os.path.join(local_dir, file)
                    print(f"🏃 Running metric: {m_name} from {full_path}")
                    
                    with open(full_path, 'r') as f:
                        m_sql = f.read().strip().rstrip(';')
                    m_sql = self._prepare_sql(m_sql)
                    # Use unique foundation table name
                    m_sql = m_sql.replace(foundation_base, foundation_unique)
                    
                    m_output = f"s3a://{self.bucket}/reporting/{s3_folder}/{m_name}/{self.partition_path}/"
                    res, val = self._run_trino_query(m_sql, m_output, m_name)
                    
                    if res:
                        stats["success"] += 1
                        row_display = f"({val} rows)" if val > 0 else "⚠️  EMPTY (0 rows)"
                        if val == 0: stats["empty"] += 1
                        print(f"  └─ ✅ {m_name.ljust(35)} {row_display}")
                    else:
                        stats["failed"] += 1
                        print(f"  └─ ❌ {m_name.ljust(35)} FAILED: {val}")

        # Cleanup foundation table metadata
        conn = self._get_trino_conn()
        cur = conn.cursor()
        try:
            cur.execute(f"DROP TABLE IF EXISTS {self.catalog}.{self.schema}.{foundation_unique}")
            cur.fetchall()
        except: pass
        finally:
            cur.close()
            conn.close()

        print("-" * 50)
        print(f"🏁 Pipeline Finished. Success: {stats['success']} | Empty: {stats['empty']} | Failed: {stats['failed']}")
        return stats
