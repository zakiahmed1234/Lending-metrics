import psycopg2
import os
from dotenv import load_dotenv

def setup_postgres_metadata():
    # Connection details
    conn_params = {
        "host": "localhost",
        "port": 5432,
        "database": "waafir_metadata",
        "user": "admin",
        "password": "password123"
    }
    
    try:
        conn = psycopg2.connect(**conn_params)
        cur = conn.cursor()
        
        # Create schema/tables for Hive-style metadata
        # In a real Hive Metastore, this would be much more complex,
        # but here we'll create the business tables to act as the metadata store.
        
        tables = {
            "lenders": """
                CREATE TABLE IF NOT EXISTS lenders (
                    startup_id TEXT,
                    lender_name TEXT,
                    country TEXT,
                    status TEXT,
                    lender_id TEXT, -- Partition column
                    year INT,       -- Partition column
                    month INT,      -- Partition column
                    day INT         -- Partition column
                );
            """,
            "borrowers": """
                CREATE TABLE IF NOT EXISTS borrowers (
                    borrower_id TEXT,
                    borrower_type TEXT,
                    gender TEXT,
                    age INT,
                    location_details TEXT,
                    location_city TEXT,
                    location_state_province TEXT,
                    location_country TEXT,
                    borrower_name TEXT,
                    education_level TEXT,
                    occupation TEXT,
                    num_dependents INT,
                    income_amount DOUBLE PRECISION,
                    income_currency TEXT,
                    lender_id TEXT,
                    year INT,
                    month INT,
                    day INT
                );
            """,
            "loans": """
                CREATE TABLE IF NOT EXISTS loans (
                    loan_id TEXT,
                    borrower_id TEXT,
                    product_type TEXT,
                    origination_date TEXT,
                    loan_amount DOUBLE PRECISION,
                    maturity_date TEXT,
                    interest_rate DOUBLE PRECISION,
                    currency TEXT,
                    originator_id TEXT,
                    origination_fee_amount DOUBLE PRECISION,
                    repayment_profile TEXT,
                    loan_status TEXT,
                    predecessor_loan_id TEXT,
                    loan_grade TEXT,
                    credit_bureau_score BIGINT,
                    internal_score DOUBLE PRECISION,
                    loan_use TEXT,
                    total_loan_write_off_amount DOUBLE PRECISION,
                    lender_id TEXT,
                    year INT,
                    month INT,
                    day INT
                );
            """,
            "scheduled_repayments": """
                CREATE TABLE IF NOT EXISTS scheduled_repayments (
                    loan_id TEXT,
                    scheduled_instalment_date TEXT,
                    scheduled_principal DOUBLE PRECISION,
                    scheduled_interest DOUBLE PRECISION,
                    scheduled_fees DOUBLE PRECISION,
                    scheduled_vat DOUBLE PRECISION,
                    lender_id TEXT,
                    year INT,
                    month INT,
                    day INT
                );
            """,
            "actual_payments": """
                CREATE TABLE IF NOT EXISTS actual_payments (
                    payment_id TEXT,
                    loan_id TEXT,
                    actual_payment_date TEXT,
                    actual_total_amount DOUBLE PRECISION,
                    actual_principal DOUBLE PRECISION,
                    actual_interest DOUBLE PRECISION,
                    actual_fees DOUBLE PRECISION,
                    actual_vat DOUBLE PRECISION,
                    penalty_amount DOUBLE PRECISION,
                    write_off_amount DOUBLE PRECISION,
                    payment_notes TEXT,
                    lender_id TEXT,
                    year INT,
                    month INT,
                    day INT
                );
            """,
            "collateral": """
                CREATE TABLE IF NOT EXISTS collateral (
                    collateral_id TEXT,
                    loan_id TEXT,
                    collateral_type TEXT,
                    additional_info TEXT,
                    lender_id TEXT,
                    year INT,
                    month INT,
                    day INT
                );
            """,
            "collateral_valuation": """
                CREATE TABLE IF NOT EXISTS collateral_valuation (
                    valuation_id TEXT,
                    collateral_id TEXT,
                    valuation_date TEXT,
                    collateral_value DOUBLE PRECISION,
                    value_currency TEXT,
                    lender_id TEXT,
                    year INT,
                    month INT,
                    day INT
                );
            """
        }
        
        for table_name, ddl in tables.items():
            print(f"Creating table: {table_name}")
            cur.execute(ddl)
            
        conn.commit()
        print("\n✅ PostgreSQL Metadata Store setup complete.")
        
        cur.close()
        conn.close()
        
    except Exception as e:
        print(f"❌ Failed to setup Postgres metadata: {e}")

if __name__ == "__main__":
    setup_postgres_metadata()
