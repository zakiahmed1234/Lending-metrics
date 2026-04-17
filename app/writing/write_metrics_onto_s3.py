import trino
import os
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

class MetricsJob:
    def __init__(self, lender_id, target_date='2026-04-17'):
        self.lender_id = lender_id
        self.target_date = target_date
        self.dt = datetime.strptime(target_date, '%Y-%m-%d')
        
        # Configuration for Trino
        self.trino_host = os.getenv("TRINO_HOST", "trino")
        self.trino_port = int(os.getenv("TRINO_PORT", 8080))
        self.bucket_name = os.getenv("BUCKET_NAME", "zakis-parquet-storage")
        
        self.conn = self._setup_trino()
        self.cur = self.conn.cursor()
        self.session_id = int(datetime.now().timestamp())

    def _setup_trino(self):
        return trino.dbapi.connect(
            host=self.trino_host,
            port=self.trino_port,
            user='trino',
            catalog='hive',
            schema='waafir'
        )

    def prepare_sql(self, sql):
        start_dt = {"y": 2020, "m": 1, "d": 1} 
        replacements = {
            '${lender_id}': f"'{self.lender_id}'",
            '{{lender_id}}': f"'{self.lender_id}'",
            '${start_year}': f"'{start_dt['y']}'",
            '${start_month}': f"'{start_dt['m']:02d}'",
            '${start_day}': f"'{start_dt['d']:02d}'",
            '${end_year}': f"'{self.dt.year}'",
            '${end_month}': f"'{self.dt.month:02d}'",
            '${end_day}': f"'{self.dt.day:02d}'",
            '{{year}}': f"'{self.dt.year}'",
            '{{month}}': f"'{self.dt.month:02d}'",
            '{{day}}': f"'{self.dt.day:02d}'"
        }
        for placeholder, value in replacements.items():
            sql = sql.replace(placeholder, value)
        return sql

    def run_metrics(self):
        print(f"📦 Session ID: {self.session_id}")
        
        # 0. Sync partitions for the main loan_state table (created by DuckDB)
        print("🔄 Syncing partitions for shared loan_state table...")
        try:
            self.cur.execute("CALL system.sync_partition_metadata(schema_name => 'waafir', table_name => 'loan_state', mode => 'FULL')")
        except Exception as e:
            print(f"  ⚠️ Warning syncing loan_state: {e}")
        
        # We use a session-specific table for the foundation metric to avoid collisions
        # but we query from the shared hive.waafir.loan_state table
        
        # 1. Foundation Metric
        print("⚙️ Running Foundation Metric: instalment_delinquency...")
        foundation_sql_path = os.path.join(os.getcwd(), 'sql', 'metrics', 'risk_metrics', 'instalment_delinquency_maker.sql')
        with open(foundation_sql_path, 'r') as f:
            raw_sql = f.read().strip().rstrip(';')
        
        # Query FROM the shared table
        raw_sql = raw_sql.replace('loan_state', 'hive.waafir.loan_state')
        final_sql = self.prepare_sql(raw_sql)
        
        output_location = f"s3a://{self.bucket_name}/reporting/risk_metrics/instalment_delinquency/lender_id={self.lender_id}/year={self.dt.year}/month={self.dt.month:02d}/day={self.dt.day:02d}/session_{self.session_id}/"
        instalment_delinquency_table = f"instalment_delinquency_{self.session_id}"
        
        self.cur.execute(f"DROP TABLE IF EXISTS hive.waafir.{instalment_delinquency_table}")
        self.cur.execute(f"""
            CREATE TABLE hive.waafir.{instalment_delinquency_table}
            WITH (format = 'PARQUET', external_location = '{output_location}') AS 
            {final_sql}
        """)
        
        # 2. Other Metrics
        report_map = [
            ('sql/metrics/credit_metrics', 'credit_metrics'),
            ('sql/metrics/risk_metrics', 'risk_metrics'),
            ('sql/metrics/pricing_metrics', 'pricing_metrics'),
            ('sql/metrics/impact_metrics', 'impact_metrics')
        ]
        
        for local_dir, s3_folder in report_map:
            full_local_dir = os.path.join(os.getcwd(), local_dir)
            if not os.path.exists(full_local_dir): continue
            
            for file in sorted(os.listdir(full_local_dir)):
                if file.endswith(".sql") and "maker" not in file and "instalment_delinquency" not in file:
                    m_name = file.replace(".sql", "")
                    print(f"📊 Running Metric: {m_name}...")
                    
                    with open(os.path.join(full_local_dir, file), 'r') as f:
                        raw_sql = f.read().strip().rstrip(';')
                    
                    # Replace dependencies
                    raw_sql = raw_sql.replace('loan_state', 'hive.waafir.loan_state')
                    raw_sql = raw_sql.replace('instalment_delinquency', f"hive.waafir.{instalment_delinquency_table}")
                    final_sql = self.prepare_sql(raw_sql)
                    
                    metric_output_path = f"s3a://{self.bucket_name}/reporting/{s3_folder}/{m_name}/lender_id={self.lender_id}/year={self.dt.year}/month={self.dt.month:02d}/day={self.dt.day:02d}/session_{self.session_id}/"
                    
                    self.cur.execute(f"DROP TABLE IF EXISTS hive.waafir.{m_name}_{self.session_id}")
                    self.cur.execute(f"""
                        CREATE TABLE hive.waafir.{m_name}_{self.session_id}
                        WITH (format = 'PARQUET', external_location = '{metric_output_path}') AS 
                        {final_sql}
                    """)
        
        print("🏁 Trino Metrics processing complete.")

if __name__ == "__main__":
    job = MetricsJob(lender_id='LENDER_20260215211159_62T')
    job.run_metrics()
