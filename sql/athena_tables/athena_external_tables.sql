-- 1. LENDERS TABLE
DROP TABLE IF EXISTS lenders;
CREATE EXTERNAL TABLE lenders (
    startup_id STRING,
    lender_name STRING,
    country STRING,
    status STRING,
    created_at STRING,
    lender_id_internal STRING,
    year_internal INT,
    month_internal INT,
    day_internal INT
)
PARTITIONED BY (lender_id STRING, year INT, month INT, day INT)
STORED AS PARQUET
LOCATION 's3://{{BUCKET}}/lenders/'
TBLPROPERTIES (
  'parquet.compression'='SNAPPY',
  'projection.enabled' = 'true',
  'projection.lender_id.type' = 'injected',
  'projection.year.type' = 'integer',
  'projection.year.range' = '2020,2030',
  'projection.month.type' = 'integer',
  'projection.month.range' = '1,12',
  'projection.day.type' = 'integer',
  'projection.day.range' = '1,31',
  'storage.location.template' = 's3://{{BUCKET}}/lenders/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/'
);

-- 2. BORROWERS TABLE
DROP TABLE IF EXISTS borrowers;
CREATE EXTERNAL TABLE borrowers (
    borrower_id STRING,
    borrower_type STRING,
    gender STRING,
    age INT,
    location_details STRING,
    location_city STRING,
    location_state_province STRING,
    location_country STRING,
    borrower_name STRING,
    education_level STRING,
    occupation STRING,
    num_dependents INT,
    income_amount DOUBLE,
    income_currency STRING,
    created_at STRING,
    lender_id_internal STRING,
    year_internal INT,
    month_internal INT,
    day_internal INT
)
PARTITIONED BY (lender_id STRING, year INT, month INT, day INT)
STORED AS PARQUET
LOCATION 's3://{{BUCKET}}/borrowers/'
TBLPROPERTIES (
  'parquet.compression'='SNAPPY',
  'projection.enabled' = 'true',
  'projection.lender_id.type' = 'injected',
  'projection.year.type' = 'integer',
  'projection.year.range' = '2020,2030',
  'projection.month.type' = 'integer',
  'projection.month.range' = '1,12',
  'projection.day.type' = 'integer',
  'projection.day.range' = '1,31',
  'storage.location.template' = 's3://{{BUCKET}}/borrowers/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/'
);

-- 3. LOANS TABLE
DROP TABLE IF EXISTS loans;
CREATE EXTERNAL TABLE loans (
    loan_id STRING,
    borrower_id STRING,
    product_type STRING,
    origination_date STRING,
    loan_amount DOUBLE,
    maturity_date STRING,
    interest_rate DOUBLE,
    loan_currency STRING,
    originator_id STRING,
    origination_fee_amount DOUBLE,
    repayment_profile STRING,
    loan_status STRING,
    predecessor_loan_id STRING,
    loan_grade STRING,
    credit_bureau_score BIGINT,
    internal_score DOUBLE, 
    loan_use STRING,
    total_loan_write_off_amount DOUBLE,
    lender_id_internal STRING,
    created_at STRING,
    effective_date STRING,
    year_internal INT,
    month_internal INT,
    day_internal INT
)
PARTITIONED BY (lender_id STRING, year INT, month INT, day INT)
STORED AS PARQUET
LOCATION 's3://{{BUCKET}}/loans/'
TBLPROPERTIES (
  'parquet.compression'='SNAPPY',
  'projection.enabled' = 'true',
  'projection.lender_id.type' = 'injected',
  'projection.year.type' = 'integer',
  'projection.year.range' = '2020,2030',
  'projection.month.type' = 'integer',
  'projection.month.range' = '1,12',
  'projection.day.type' = 'integer',
  'projection.day.range' = '1,31',
  'storage.location.template' = 's3://{{BUCKET}}/loans/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/'
);

-- 4. SCHEDULED REPAYMENTS TABLE
DROP TABLE IF EXISTS scheduled_repayments;
CREATE EXTERNAL TABLE scheduled_repayments (
    loan_id STRING,
    scheduled_instalment_date STRING,
    scheduled_principal DOUBLE,
    scheduled_interest DOUBLE,
    scheduled_fees DOUBLE,
    scheduled_vat DOUBLE,
    created_at STRING,
    valid STRING,
    lender_id_internal STRING,
    year_internal INT,
    month_internal INT,
    day_internal INT
)
PARTITIONED BY (lender_id STRING, year INT, month INT, day INT)
STORED AS PARQUET
LOCATION 's3://{{BUCKET}}/scheduled_repayments/'
TBLPROPERTIES (
  'parquet.compression'='SNAPPY',
  'projection.enabled' = 'true',
  'projection.lender_id.type' = 'injected',
  'projection.year.type' = 'integer',
  'projection.year.range' = '2020,2030',
  'projection.month.type' = 'integer',
  'projection.month.range' = '1,12',
  'projection.day.type' = 'integer',
  'projection.day.range' = '1,31',
  'storage.location.template' = 's3://{{BUCKET}}/scheduled_repayments/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/'
);

-- 5. ACTUAL PAYMENTS TABLE
DROP TABLE IF EXISTS actual_payments;
CREATE EXTERNAL TABLE actual_payments (
    payment_id STRING,
    loan_id STRING,
    actual_payment_date STRING,
    actual_total_amount DOUBLE,
    actual_principal DOUBLE,
    actual_interest DOUBLE,
    actual_fees DOUBLE,
    actual_vat DOUBLE,
    penalty_amount DOUBLE,
    write_off_amount DOUBLE,
    payment_notes STRING,
    lender_id_internal STRING,
    created_at STRING,
    year_internal INT,
    month_internal INT,
    day_internal INT
)
PARTITIONED BY (lender_id STRING, year INT, month INT, day INT)
STORED AS PARQUET
LOCATION 's3://{{BUCKET}}/actual_payments/'
TBLPROPERTIES (
  'parquet.compression'='SNAPPY',
  'projection.enabled' = 'true',
  'projection.lender_id.type' = 'injected',
  'projection.year.type' = 'integer',
  'projection.year.range' = '2020,2030',
  'projection.month.type' = 'integer',
  'projection.month.range' = '1,12',
  'projection.day.type' = 'integer',
  'projection.day.range' = '1,31',
  'storage.location.template' = 's3://{{BUCKET}}/actual_payments/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/'
);

-- 6. COLLATERAL TABLE
DROP TABLE IF EXISTS collateral;
CREATE EXTERNAL TABLE collateral (
    collateral_id STRING,
    loan_id STRING,
    collateral_type STRING,
    additional_info STRING,
    created_at STRING,
    lender_id_internal STRING,
    year_internal INT,
    month_internal INT,
    day_internal INT
)
PARTITIONED BY (lender_id STRING, year INT, month INT, day INT)
STORED AS PARQUET
LOCATION 's3://{{BUCKET}}/collateral/'
TBLPROPERTIES (
  'parquet.compression'='SNAPPY',
  'projection.enabled' = 'true',
  'projection.lender_id.type' = 'injected',
  'projection.year.type' = 'integer',
  'projection.year.range' = '2020,2030',
  'projection.month.type' = 'integer',
  'projection.month.range' = '1,12',
  'projection.day.type' = 'integer',
  'projection.day.range' = '1,31',
  'storage.location.template' = 's3://{{BUCKET}}/collateral/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/'
);

-- 7. COLLATERAL VALUATION TABLE
DROP TABLE IF EXISTS collateral_valuation;
CREATE EXTERNAL TABLE collateral_valuation (
    valuation_id STRING,
    collateral_id STRING,
    valuation_date STRING,
    collateral_value DOUBLE,
    value_currency STRING,
    created_at STRING,
    lender_id_internal STRING,
    year_internal INT,
    month_internal INT,
    day_internal INT
)
PARTITIONED BY (lender_id STRING, year INT, month INT, day INT)
STORED AS PARQUET
LOCATION 's3://{{BUCKET}}/collateral_valuation/'
TBLPROPERTIES (
  'parquet.compression'='SNAPPY',
  'projection.enabled' = 'true',
  'projection.lender_id.type' = 'injected',
  'projection.year.type' = 'integer',
  'projection.year.range' = '2020,2030',
  'projection.month.type' = 'integer',
  'projection.month.range' = '1,12',
  'projection.day.type' = 'integer',
  'projection.day.range' = '1,31',
  'storage.location.template' = 's3://{{BUCKET}}/collateral_valuation/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/'
);


-- 8. LOAN STATE (Uses padded 02/05 based on your S3 logs)
DROP TABLE IF EXISTS loan_state;
CREATE EXTERNAL TABLE loan_state (
    loan_id STRING,
    period_number INT,
    period_start STRING,
    opening_principal DOUBLE,
    interest_accrued DOUBLE,
    cash_received DOUBLE,
    write_off_occurred DOUBLE,
    closing_principal DOUBLE,
    created_at STRING,
    lender_id_internal STRING,
    year_internal INT,
    month_internal INT,
    day_internal INT
)
PARTITIONED BY (lender_id STRING, year INT, month INT, day INT)
STORED AS PARQUET
LOCATION 's3://{{BUCKET}}/analytics/'
TBLPROPERTIES (
  'parquet.compression'='SNAPPY',
  'projection.enabled' = 'true',
  'projection.lender_id.type' = 'injected',
  'projection.year.type' = 'integer',
  'projection.year.range' = '2020,2030',
  'projection.month.type' = 'integer',
  'projection.month.range' = '1,12',
  'projection.month.digits' = '2',
  'projection.day.type' = 'integer',
  'projection.day.range' = '1,31',
  'projection.day.digits' = '2',
  'storage.location.template' = 's3://{{BUCKET}}/analytics/lender_id=${lender_id}/year=${year}/month=${month}/day=${day}/'
);
