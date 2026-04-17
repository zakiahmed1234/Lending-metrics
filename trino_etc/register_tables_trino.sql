-- Create Schema in Hive Catalog
CREATE SCHEMA IF NOT EXISTS hive.waafir 
WITH (location = 's3a://zakis-parquet-storage/warehouse/');

-- 1. LENDERS
CREATE TABLE IF NOT EXISTS hive.waafir.lenders (
    startup_id VARCHAR,
    lender_name VARCHAR,
    country VARCHAR,
    status VARCHAR,
    lender_id VARCHAR,
    year VARCHAR,
    month VARCHAR,
    day VARCHAR
)
WITH (
    format = 'PARQUET',
    external_location = 's3a://zakis-parquet-storage/FakeData/lenders/',
    partitioned_by = ARRAY['lender_id', 'year', 'month', 'day']
);

-- 2. BORROWERS
CREATE TABLE IF NOT EXISTS hive.waafir.borrowers (
    borrower_id VARCHAR,
    borrower_type VARCHAR,
    gender VARCHAR,
    age INTEGER,
    location_details VARCHAR,
    location_city VARCHAR,
    location_state_province VARCHAR,
    location_country VARCHAR,
    borrower_name VARCHAR,
    education_level VARCHAR,
    occupation VARCHAR,
    num_dependents INTEGER,
    income_amount DOUBLE,
    income_currency VARCHAR,
    lender_id VARCHAR,
    year VARCHAR,
    month VARCHAR,
    day VARCHAR
)
WITH (
    format = 'PARQUET',
    external_location = 's3a://zakis-parquet-storage/FakeData/borrowers/',
    partitioned_by = ARRAY['lender_id', 'year', 'month', 'day']
);

-- 3. LOANS
CREATE TABLE IF NOT EXISTS hive.waafir.loans (
    loan_id VARCHAR,
    borrower_id VARCHAR,
    product_type VARCHAR,
    origination_date VARCHAR,
    loan_amount DOUBLE,
    maturity_date VARCHAR,
    interest_rate DOUBLE,
    currency VARCHAR,
    originator_id VARCHAR,
    origination_fee_amount DOUBLE,
    repayment_profile VARCHAR,
    loan_status VARCHAR,
    predecessor_loan_id VARCHAR,
    loan_grade VARCHAR,
    credit_bureau_score BIGINT,
    internal_score DOUBLE,
    loan_use VARCHAR,
    total_loan_write_off_amount DOUBLE,
    lender_id VARCHAR,
    year VARCHAR,
    month VARCHAR,
    day VARCHAR
)
WITH (
    format = 'PARQUET',
    external_location = 's3a://zakis-parquet-storage/FakeData/loans/',
    partitioned_by = ARRAY['lender_id', 'year', 'month', 'day']
);

-- 4. SCHEDULED REPAYMENTS
CREATE TABLE IF NOT EXISTS hive.waafir.scheduled_repayments (
    loan_id VARCHAR,
    scheduled_instalment_date VARCHAR,
    scheduled_principal DOUBLE,
    scheduled_interest DOUBLE,
    scheduled_fees DOUBLE,
    scheduled_vat DOUBLE,
    lender_id VARCHAR,
    year VARCHAR,
    month VARCHAR,
    day VARCHAR
)
WITH (
    format = 'PARQUET',
    external_location = 's3a://zakis-parquet-storage/FakeData/scheduled_repayments/',
    partitioned_by = ARRAY['lender_id', 'year', 'month', 'day']
);

-- 5. ACTUAL PAYMENTS
CREATE TABLE IF NOT EXISTS hive.waafir.actual_payments (
    payment_id VARCHAR,
    loan_id VARCHAR,
    actual_payment_date VARCHAR,
    actual_total_amount DOUBLE,
    actual_principal DOUBLE,
    actual_interest DOUBLE,
    actual_fees DOUBLE,
    actual_vat DOUBLE,
    penalty_amount DOUBLE,
    write_off_amount DOUBLE,
    payment_notes VARCHAR,
    lender_id VARCHAR,
    year VARCHAR,
    month VARCHAR,
    day VARCHAR
)
WITH (
    format = 'PARQUET',
    external_location = 's3a://zakis-parquet-storage/FakeData/actual_payments/',
    partitioned_by = ARRAY['lender_id', 'year', 'month', 'day']
);

-- 6. COLLATERAL
CREATE TABLE IF NOT EXISTS hive.waafir.collateral (
    collateral_id VARCHAR,
    loan_id VARCHAR,
    collateral_type VARCHAR,
    additional_info VARCHAR,
    lender_id VARCHAR,
    year VARCHAR,
    month VARCHAR,
    day VARCHAR
)
WITH (
    format = 'PARQUET',
    external_location = 's3a://zakis-parquet-storage/FakeData/collateral/',
    partitioned_by = ARRAY['lender_id', 'year', 'month', 'day']
);

-- 7. COLLATERAL VALUATION
CREATE TABLE IF NOT EXISTS hive.waafir.collateral_valuation (
    valuation_id VARCHAR,
    collateral_id VARCHAR,
    valuation_date VARCHAR,
    collateral_value DOUBLE,
    value_currency VARCHAR,
    lender_id VARCHAR,
    year VARCHAR,
    month VARCHAR,
    day VARCHAR
)
WITH (
    format = 'PARQUET',
    external_location = 's3a://zakis-parquet-storage/FakeData/collateral_valuation/',
    partitioned_by = ARRAY['lender_id', 'year', 'month', 'day']
);

-- 8. LOAN STATE
CREATE TABLE IF NOT EXISTS hive.waafir.loan_state (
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
    external_location = 's3a://zakis-parquet-storage/analytics/',
    partitioned_by = ARRAY['lender_id', 'year', 'month', 'day']
);

