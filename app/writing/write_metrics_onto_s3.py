import boto3
import time
import os
import re
from datetime import datetime
from io import BytesIO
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
        
        # 2. AWS Configuration
        self.bucket = os.getenv('PARQUET_AWS_STORAGE_BUCKET')
        self.database = os.getenv('ATHENA_DATABASE', 'waafir_analytics')
        self.endpoint_url = os.getenv('AWS_ENDPOINT_URL')
        
        client_kwargs = {
            'region_name': os.getenv('AWS_REGION', 'eu-west-2'),
            'verify': False
        }
        if self.endpoint_url:
            client_kwargs['endpoint_url'] = self.endpoint_url
            
        self.athena = boto3.client('athena', **client_kwargs)
        self.region = client_kwargs['region_name']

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

    def _prepare_sql(self, sql):
        start_dt = {"y": 2020, "m": 1, "d": 1} 

        replacements = {
            '${lender_id}': f"'{self.lender_id}'",
            '{{lender_id}}': f"'{self.lender_id}'",
            '${start_year}': str(start_dt["y"]),
            '${start_month}': str(start_dt["m"]),
            '${start_day}': str(start_dt["d"]),
            '${end_year}': str(self.year),
            '${end_month}': str(int(self.month)),
            '${end_day}': str(int(self.day)),
            '{{year}}': str(self.year),
            '{{month}}': str(int(self.month)),
            '{{day}}': str(int(self.day))
        }
        
        for placeholder, value in replacements.items():
            sql = sql.replace(placeholder, value)
        
        return sql

    def _run_athena_query(self, sql, s3_output, metric_name):
        safe_metric = re.sub(r'[^a-zA-Z0-9_]', '_', metric_name)
        tmp_table = f"tmp_{safe_metric}_{int(time.time())}"
        
        ctas_sql = f"""
        CREATE TABLE {self.database}.{tmp_table} 
        WITH (
            format='PARQUET', 
            external_location='{s3_output}',
            parquet_compression='SNAPPY'
        ) AS {sql}
        """
        
        try:
            resp = self.athena.start_query_execution(
                QueryString=ctas_sql,
                QueryExecutionContext={'Database': self.database},
                ResultConfiguration={'OutputLocation': f"s3://{self.bucket}/athena-temp-logs/"}
            )
            
            qid = resp['QueryExecutionId']
            while True:
                execution = self.athena.get_query_execution(QueryExecutionId=qid)
                status = execution['QueryExecution']['Status']
                state = status['State']
                
                if state == 'SUCCEEDED':
                    # Extract rows processed from statistics
                    stats = execution['QueryExecution'].get('Statistics', {})
                    rows = stats.get('RowsProcessedCount', 0)
                    
                    # Cleanup temp table metadata
                    self.athena.start_query_execution(
                        QueryString=f"DROP TABLE IF EXISTS {self.database}.{tmp_table}",
                        ResultConfiguration={'OutputLocation': f"s3://{self.bucket}/athena-temp-logs/"}
                    )
                    return True, rows
                
                if state in ['FAILED', 'CANCELLED']:
                    reason = status.get('StateChangeReason', 'Unknown Error')
                    return False, reason
                    
                time.sleep(2)
        except Exception as e:
            return False, str(e)

    def run_metric(self, local_path, s3_folder_name, metric_name):
        if not os.path.exists(local_path):
            return False, f"File not found: {local_path}"

        with open(local_path, 'r') as f:
            raw_sql = f.read().strip().rstrip(';')

        final_sql = self._prepare_sql(raw_sql)
        output_path = f"s3://{self.bucket}/reporting/{s3_folder_name}/{metric_name}/{self.partition_path}/"
        
        return self._run_athena_query(final_sql, output_path, metric_name)

    def execute_pipeline(self):
        print("-" * 50)
        print(f"🚀 STARTING METRICS: {self.lender_id} for {self.target_date}")
        stats = {"success": 0, "failed": 0, "empty": 0}
        
        # 1. RUN FOUNDATION FIRST
        foundation_name = 'instalment_delinquency'
        priority_file = f'sql/metrics/risk_metrics/{foundation_name}_maker.sql'
        
        print(f"📡 Athena Running: {foundation_name} (Foundation)...")
        success, result = self.run_metric(priority_file, 'risk_metrics', foundation_name)
        
        if not success:
            print(f"🛑 CRITICAL FAILURE: {result}")
            return stats
        
        print(f"✅ Foundation ready. Rows: {result}")
        stats["success"] += 1

        # 2. RUN ALL OTHER METRICS
        for local_dir, s3_folder in self.report_map:
            if not os.path.exists(local_dir): continue

            for file in sorted(os.listdir(local_dir)):
                if file.endswith(".sql") and "maker" not in file and foundation_name not in file:
                    m_name = file.replace(".sql", "")
                    res, val = self.run_metric(os.path.join(local_dir, file), s3_folder, m_name)
                    
                    if res:
                        stats["success"] += 1
                        row_display = f"({val} rows)" if val > 0 else "⚠️  EMPTY (0 rows)"
                        if val == 0: stats["empty"] += 1
                        print(f"  └─ ✅ {m_name.ljust(35)} {row_display}")
                    else:
                        stats["failed"] += 1
                        print(f"  └─ ❌ {m_name.ljust(35)} FAILED: {val}")

        print("-" * 50)
        print(f"🏁 Pipeline Finished. Success: {stats['success']} | Empty: {stats['empty']} | Failed: {stats['failed']}")
        return stats
