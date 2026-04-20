import trino
import time
import os
import re
import pandas as pd
import json
from datetime import datetime
from dotenv import load_dotenv
from app.writing.graphs import ChartFactory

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
            '${start_month}': f"'{start_dt['m']:02d}'",
            '${start_day}': f"'{start_dt['d']:02d}'",
            '${end_year}': f"'{self.year}'",
            '${end_month}': f"'{int(self.month):02d}'",
            '${end_day}': f"'{int(self.day):02d}'",
            '{{year}}': f"'{self.year}'",
            '{{month}}': f"'{int(self.month):02d}'",
            '{{day}}': f"'{int(self.day):02d}'"
        }
        
        for placeholder, value in replacements.items():
            sql = sql.replace(placeholder, value)
        
        return sql

    def _run_trino_query(self, sql, s3_output, metric_name, persistent=False):
        safe_metric = re.sub(r'[^a-zA-Z0-9_]', '_', metric_name)
        # Use unique name to avoid collisions, we'll track these for cleanup
        target_table = f"tmp_{safe_metric}_{int(time.time() * 1000)}"
        
        conn = self._get_trino_conn()
        cur = conn.cursor()

        # Drop if it exists to allow reruns
        try:
            cur.execute(f"DROP TABLE IF EXISTS {self.catalog}.{self.schema}.{target_table}")
            cur.fetchall()
        except Exception: pass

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
            cur.fetchall() # Ensure query completes
            
            # Get row count from the newly created table
            cur.execute(f"SELECT count(*) FROM {self.catalog}.{self.schema}.{target_table}")
            rows = cur.fetchone()[0]
            
            return True, rows, target_table
        except Exception as e:
            print(f"  ❌ Error in _run_trino_query: {str(e)}")
            return False, str(e), None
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

    def _get_df_from_trino(self, table_name):
        conn = self._get_trino_conn()
        try:
            query = f"SELECT * FROM {self.catalog}.{self.schema}.{table_name}"
            return pd.read_sql(query, conn)
        except Exception as e:
            print(f"  ❌ Error fetching data for graph {table_name}: {e}")
            return None
        finally:
            conn.close()

    def _generate_and_upload_graphs(self, created_tables):
        print("📊 Generating Plotly Graphs...")
        
        graph_map = {
            # Risk Metrics
            'status_distribution': ('risk_metrics', 'status_distribution'),
            'instalment_delinquency': ('risk_metrics', 'instalment_delinquency'),
            'defaults': ('risk_metrics', 'defaults'),
            # Credit Metrics
            'score_prog': ('credit_metrics', 'score_prog'),
            'credit_profiles': ('credit_metrics', 'credit_profiles'),
            'grade_dist': ('credit_metrics', 'grade_dist'),
            'loan_interval': ('credit_metrics', 'loan_interval'),
            # Pricing Metrics
            'fee_per_amount_over_time': ('pricing_metrics', 'fee_per_amount_over_time'),
            'pricing_over_risk': ('pricing_metrics', 'pricing_over_risk'),
            'yield_curve_evolution': ('pricing_metrics', 'yield_curve_evolution'),
            # Impact Metrics
            'location_monthly': ('impact_metrics', 'location_monthly'),
            'loan_use_monthly': ('impact_metrics', 'loan_use_monthly'),
            'unique_borrower_delta': ('impact_metrics', 'unique_borrower_delta')
        }

        all_json_graphs = {}
        
        for metric_name, (category, function_name) in graph_map.items():
            if metric_name not in created_tables:
                continue
                
            table_name = created_tables[metric_name]
            df = self._get_df_from_trino(table_name)
            
            if df is not None and not df.empty:
                try:
                    plot_func = getattr(ChartFactory, function_name)
                    # We use the metric_name as eid (element id)
                    all_json_graphs[metric_name] = plot_func(df, metric_name)
                    print(f"  ✅ Generated graph for {metric_name}")
                except Exception as e:
                    print(f"  ❌ Failed to generate graph for {metric_name}: {e}")
            else:
                print(f"  ⚠️ No data for {metric_name}, skipping graph.")

        if all_json_graphs:
            json_content = json.dumps(all_json_graphs)
            s3_key = f"reporting/plotly_graphs/{self.partition_path}/graphs.json"
            
            import boto3
            from io import BytesIO
            
            # Use same credentials as s3_service if possible, but BNPLAnalyticsJob uses env vars directly
            s3_client = boto3.client(
                's3',
                aws_access_key_id=os.getenv('AWS_S3_ACCESS_KEY_ID'),
                aws_secret_access_key=os.getenv('AWS_S3_SECRET_ACCESS_KEY'),
                region_name=os.getenv('AWS_S3_REGION_NAME'),
                endpoint_url=os.getenv('AWS_ENDPOINT_URL')
            )
            
            try:
                s3_client.put_object(
                    Bucket=self.bucket,
                    Key=s3_key,
                    Body=json_content,
                    ContentType='application/json'
                )
                print(f"🚀 Successfully uploaded graphs to s3://{self.bucket}/{s3_key}")
            except Exception as e:
                print(f"❌ Failed to upload graphs to S3: {e}")

    def sync_partitions(self):
        print("🔄 Syncing Trino partitions for all tables...")
        tables = [
            'lenders', 'borrowers', 'loans', 'scheduled_repayments',
            'actual_payments', 'collateral', 'collateral_valuation', 'loan_state'
        ]
        
        conn = self._get_trino_conn()
        cur = conn.cursor()
        for table in tables:
            try:
                # Trino with Hive catalog uses CALL system.sync_partition_metadata(...)
                # mode 'ADD' is more efficient as it only adds new partitions
                query = f"CALL {self.catalog}.system.sync_partition_metadata(schema_name => '{self.schema}', table_name => '{table}', mode => 'ADD')"
                cur.execute(query)
                cur.fetchall()
            except Exception as e:
                print(f"  ⚠️ Warning syncing {table}: {e}")
        cur.close()
        conn.close()

    def execute_pipeline(self):
        print("-" * 50)
        print(f"🚀 STARTING METRICS: {self.lender_id} for {self.target_date}")
        
        # Sync partitions first so Trino can see the latest S3 data
        self.sync_partitions()
        
        stats = {"success": 0, "failed": 0, "empty": 0}
        created_tables = {} # {metric_name: table_name}
        
        # 1. RUN FOUNDATION FIRST
        foundation_base = 'instalment_delinquency'
        foundation_unique = f"fnd_{foundation_base}_{int(time.time() * 1000)}"
        priority_file = f'sql/metrics/risk_metrics/{foundation_base}_maker.sql'
        
        if not os.path.exists(priority_file):
            print(f"❌ Foundation file not found: {priority_file}")
            return stats

        print(f"📡 Trino Running: {foundation_base} (Foundation Table: {foundation_unique})...")
        
        with open(priority_file, 'r') as f:
            raw_sql = f.read().strip().rstrip(';')
        final_sql = self._prepare_sql(raw_sql)
        output_path = f"s3a://{self.bucket}/reporting/risk_metrics/{foundation_base}/{self.partition_path}/"
        
        ctas_sql = f"CREATE TABLE {self.catalog}.{self.schema}.{foundation_unique} WITH (format = 'PARQUET', external_location = '{output_path}') AS {final_sql}"
        
        conn = self._get_trino_conn()
        cur = conn.cursor()
        try:
            cur.execute(f"DROP TABLE IF EXISTS {self.catalog}.{self.schema}.{foundation_unique}")
            cur.fetchall()
            cur.execute(ctas_sql)
            cur.fetchall()
            
            cur.execute(f"SELECT count(*) FROM {self.catalog}.{self.schema}.{foundation_unique}")
            rows = cur.fetchone()[0]
            print(f"✅ Foundation ready. Rows: {rows}")
            stats["success"] += 1
            created_tables[foundation_base] = foundation_unique
        except Exception as e:
            print(f"🛑 CRITICAL FAILURE in foundation: {e}")
            return stats
        finally:
            cur.close()
            conn.close()

        # 2. RUN ALL OTHER METRICS
        for local_dir, s3_folder in self.report_map:
            if not os.path.exists(local_dir): continue

            for file in sorted(os.listdir(local_dir)):
                if file.endswith(".sql") and "maker" not in file and foundation_base not in file:
                    m_name = file.replace(".sql", "")
                    full_path = os.path.join(local_dir, file)
                    
                    with open(full_path, 'r') as f:
                        m_sql = f.read().strip().rstrip(';')
                    m_sql = self._prepare_sql(m_sql)
                    m_sql = m_sql.replace(foundation_base, foundation_unique)
                    
                    m_output = f"s3a://{self.bucket}/reporting/{s3_folder}/{m_name}/{self.partition_path}/"
                    res, val, t_name = self._run_trino_query(m_sql, m_output, m_name)
                    
                    if res:
                        stats["success"] += 1
                        created_tables[m_name] = t_name
                        row_display = f"({val} rows)" if val > 0 else "⚠️  EMPTY (0 rows)"
                        if val == 0: stats["empty"] += 1
                        print(f"  └─ ✅ {m_name.ljust(35)} {row_display}")
                    else:
                        stats["failed"] += 1
                        print(f"  └─ ❌ {m_name.ljust(35)} FAILED: {val}")

        # 3. GENERATE GRAPHS
        try:
            self._generate_and_upload_graphs(created_tables)
        except Exception as e:
            print(f"⚠️ Graph generation failed: {e}")

        # 4. CLEANUP TABLES
        conn = self._get_trino_conn()
        cur = conn.cursor()
        for t_name in created_tables.values():
            try:
                cur.execute(f"DROP TABLE IF EXISTS {self.catalog}.{self.schema}.{t_name}")
                cur.fetchall()
            except: pass
        cur.close()
        conn.close()

        print("-" * 50)
        print(f"🏁 Pipeline Finished. Success: {stats['success']} | Empty: {stats['empty']} | Failed: {stats['failed']}")
        return stats
