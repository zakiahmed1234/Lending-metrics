/* 
in this we build a baseline engine to calculate delinquency rates of loans. we first start by assigning a time series indexed by month to each loan_id. then, we sum all payments made by the borrower during each month, including multiple small payments, and deducing writeoffs. we then record the monthly interest rate and implement a recursion algorithm that removes monthly payments from the total principal, whilst maintaining a correct amortization. after this we implement a waterfall system to deduce delinquency rates, and then record the dpd for each month.

we assume schedules are 1 month apart
amortization means princ and scheduled never match
per month it can be 1-29 or 30-59 dpd 
*/

-- 1️⃣ Build monthly loan calendar (No change)
CREATE OR REPLACE TEMP VIEW loan_calendar AS
SELECT
    l.loan_id,
    gs.period_date::DATE AS period_start,
    (gs.period_date + INTERVAL '1 month')::DATE AS period_end,
    ROW_NUMBER() OVER (PARTITION BY l.loan_id ORDER BY gs.period_date) AS period_number
FROM loans l
CROSS JOIN generate_series(
    DATE_TRUNC('month', CAST(l.origination_date AS DATE))::TIMESTAMP,
    (DATE_TRUNC('month', CAST(l.origination_date AS DATE)) + INTERVAL '120 months')::TIMESTAMP,
    INTERVAL '1 month'
) AS gs(period_date);

-- 2️⃣ Aggregate payments, write-offs, and penalties per loan-period
CREATE OR REPLACE TEMP VIEW transactions_by_period AS
SELECT
    loan_id,
    DATE_TRUNC('month', CAST(actual_payment_date AS DATE)) AS period_start,
    SUM(actual_total_amount)::DOUBLE AS cash_paid,
    SUM(write_off_amount)::DOUBLE AS write_off_amt,
    SUM(penalty_amount)::DOUBLE AS penalty_amt
FROM actual_payments
GROUP BY loan_id, period_start;

-- 3️⃣ Interest schedule per period (No change)
CREATE OR REPLACE TEMP VIEW interest_schedule AS
SELECT
    c.loan_id,
    c.period_start,
    (l.interest_rate / 1200.0)::DOUBLE AS monthly_rate
FROM loan_calendar c
JOIN loans l ON c.loan_id = l.loan_id;

-- 4️⃣ Recursive loan state engine (UPGRADED for Write-offs & Flags)
CREATE OR REPLACE TEMP VIEW loan_state AS
WITH RECURSIVE balance_engine AS (
    SELECT
        l.loan_id,
        l.lender_id,
        c.period_number,
        c.period_start,
        l.loan_amount::DOUBLE AS opening_principal,
        0.0::DOUBLE AS interest_accrued,
        0.0::DOUBLE AS cash_received,
        0.0::DOUBLE AS write_off_occurred,
        l.loan_amount::DOUBLE AS closing_principal
    FROM loans l
    JOIN loan_calendar c ON l.loan_id = c.loan_id AND c.period_number = 1

    UNION ALL

    SELECT
        b.loan_id,
        b.lender_id,
        c.period_number,
        c.period_start,
        b.closing_principal AS opening_principal,
        (b.closing_principal * i.monthly_rate)::DOUBLE AS interest_accrued,
        COALESCE(p.cash_paid, 0.0)::DOUBLE AS cash_received,
        COALESCE(p.write_off_amt, 0.0)::DOUBLE AS write_off_occurred,
        -- New Principal = Old Principal - (Cash - Interest - Penalties) - WriteOffs
        GREATEST(
            b.closing_principal 
            - GREATEST(COALESCE(p.cash_paid, 0.0) - (b.closing_principal * i.monthly_rate) - COALESCE(p.penalty_amt, 0.0), 0)
            - COALESCE(p.write_off_amt, 0.0),
            0
        )::DOUBLE AS closing_principal
    FROM balance_engine b
    JOIN loan_calendar c ON b.loan_id = c.loan_id AND c.period_number = b.period_number + 1
    JOIN interest_schedule i ON b.loan_id = i.loan_id AND c.period_start = i.period_start
    LEFT JOIN transactions_by_period p ON b.loan_id = p.loan_id AND c.period_start = p.period_start
    WHERE b.closing_principal > 0.01 
)
SELECT 
    *,
    YEAR(CAST(period_start AS DATE)) as year,
    MONTH(CAST(period_start AS DATE)) as month,
    DAY(CAST(period_start AS DATE)) as day
FROM balance_engine;

