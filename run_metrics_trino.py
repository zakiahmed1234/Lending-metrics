import trino
import os
import re
from datetime import datetime

def prepare_sql(sql, lender_id, target_date):
    dt = datetime.strptime(target_date, '%Y-%m-%d')
    start_dt = {"y": 2020, "m": 1, "d": 1} 
    
    replacements = {
        '${lender_id}': f"'{lender_id}'",
        '{{lender_id}}': f"'{lender_id}'",
        '${start_year}': f"'{start_dt['y']}'",
        '${start_month}': f"'{start_dt['m']:02d}'",
        '${start_day}': f"'{start_dt['d']:02d}'",
        '${end_year}': f"'{dt.year}'",
        '${end_month}': f"'{dt.month:02d}'",
        '${end_day}': f"'{dt.day:02d}'",
        '{{year}}': f"'{dt.year}'",
        '{{month}}': f"'{dt.month:02d}'",
        '{{day}}': f"'{dt.day:02d}'"
    }
    
    for placeholder, value in replacements.items():
        sql = sql.replace(placeholder, value)
    
    return sql

def run_metrics_trino(lender_id, target_date='2026-04-17'):
    dt = datetime.strptime(target_date, '%Y-%m-%d')
    
    conn = trino.dbapi.connect(
        host='localhost',
        port=8080,
        user='trino',
        catalog='hive',
        schema='waafir'
    )
    cur = conn.cursor()
    
    session_id = int(datetime.now().timestamp())
    print(f"📦 Session ID: {session_id}")
    
    # Register loan_state table in Trino pointing to the DuckDB output
    # External location should use s3a:// for Trino/Hive
    analytics_path = f"s3a://zakis-parquet-storage/analytics/"
    
    # We use a unique name for loan_state to avoid drop issues
    loan_state_table = f"loan_state_{session_id}"
    cur.execute(f"""
        CREATE TABLE hive.waafir.{loan_state_table} (
            loan_id VARCHAR,
            period_number BIGINT,
            period_start VARCHAR,
            opening_principal DOUBLE,
            interest_accrued DOUBLE,
            cash_received DOUBLE,
            write_off_occurred DOUBLE,
            closing_principal DOUBLE,
            lender_id VARCHAR,
            year VARCHAR,
            month VARCHAR,
            day VARCHAR
        )
        WITH (
            format = 'PARQUET',
            external_location = '{analytics_path}',
            partitioned_by = ARRAY['lender_id', 'year', 'month', 'day']
        )
    """)
    
    # Sync partitions for loan_state
    print(f"🔄 Syncing partitions for {loan_state_table}...")
    cur.execute(f"CALL system.sync_partition_metadata(schema_name => 'waafir', table_name => '{loan_state_table}', mode => 'FULL')")
    
    # 1. Process foundation metric: instalment_delinquency
    print("⚙️ Running Foundation Metric: instalment_delinquency...")
    foundation_sql_path = 'DemoFolder/sql/metrics/risk_metrics/instalment_delinquency_maker.sql'
    with open(foundation_sql_path, 'r') as f:
        raw_sql = f.read().strip().rstrip(';')
    
    # The SQL uses 'loan_state', so we must replace it with our unique table name
    raw_sql = raw_sql.replace('loan_state', loan_state_table)
    
    final_sql = prepare_sql(raw_sql, lender_id, target_date)
    
    # Create the output table for instalment_delinquency
    output_location = f"s3a://zakis-parquet-storage/reporting/risk_metrics/instalment_delinquency/lender_id={lender_id}/year={dt.year}/month={dt.month:02d}/day={dt.day:02d}/session_{session_id}/"
    
    instalment_delinquency_table = f"instalment_delinquency_{session_id}"
    ctas_sql = f"""
        CREATE TABLE hive.waafir.{instalment_delinquency_table}
        WITH (
            format = 'PARQUET',
            external_location = '{output_location}'
        ) AS 
        {final_sql}
    """
    
    try:
        cur.execute(ctas_sql)
        print(f"✅ Created {instalment_delinquency_table} table at {output_location}")
    except Exception as e:
        print(f"❌ Error running instalment_delinquency: {e}")
        return

    # 2. Process other metrics
    report_map = [
        ('DemoFolder/sql/metrics/credit_metrics', 'credit_metrics'),
        ('DemoFolder/sql/metrics/risk_metrics', 'risk_metrics'),
        ('DemoFolder/sql/metrics/pricing_metrics', 'pricing_metrics'),
        ('DemoFolder/sql/metrics/impact_metrics', 'impact_metrics')
    ]
    
    for local_dir, s3_folder in report_map:
        if not os.path.exists(local_dir): continue
        
        for file in sorted(os.listdir(local_dir)):
            if file.endswith(".sql") and "maker" not in file and "instalment_delinquency" not in file:
                m_name = file.replace(".sql", "")
                print(f"📊 Running Metric: {m_name}...")
                
                with open(os.path.join(local_dir, file), 'r') as f:
                    raw_sql = f.read().strip().rstrip(';')
                
                # Replace dependencies with unique names
                raw_sql = raw_sql.replace('loan_state', loan_state_table)
                raw_sql = raw_sql.replace('instalment_delinquency', instalment_delinquency_table)
                
                final_sql = prepare_sql(raw_sql, lender_id, target_date)
                
                metric_output_path = f"s3a://zakis-parquet-storage/reporting/{s3_folder}/{m_name}/lender_id={lender_id}/year={dt.year}/month={dt.month:02d}/day={dt.day:02d}/session_{session_id}/"
                
                ctas_sql = f"""
                    CREATE TABLE hive.waafir.{m_name}_{session_id}
                    WITH (
                        format = 'PARQUET',
                        external_location = '{metric_output_path}'
                    ) AS 
                    {final_sql}
                """
                
                try:
                    cur.execute(ctas_sql)
                    print(f"  └─ ✅ {m_name} complete.")
                except Exception as e:
                    print(f"  └─ ❌ {m_name} FAILED: {e}")

    print("🏁 Trino Metrics processing complete.")

if __name__ == "__main__":
    run_metrics_trino(lender_id='LENDER_20260215211159_62T')
