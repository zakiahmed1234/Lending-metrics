/*
in this we build a baseline engine to calculate delinquency rates of loans. we first start by assigning a time series indexed by month to each loan_id. then, we sum all payments made by the borrower during each month, including multiple small payments, and deducing writeoffs. we then record the monthly interest rate and implement a recursion algorithm that removes monthly payments from the total principal, whilst maintaining a correct amortization. after this we implement a waterfall system to deduce delinquency rates, and then record the dpd for each month.

we assume schedules are 1 month apart
amortization means princ and scheduled never match
per month it can be 1-29 or 30-59 dpd
*/


-- 1️⃣ Build monthly loan calendar
CREATE OR REPLACE TEMP VIEW loan_calendar AS
SELECT
    l.loan_id,
    l.lender_id,
    gs.period_date::DATE AS period_start,
    ROW_NUMBER() OVER (PARTITION BY l.loan_id ORDER BY gs.period_date) AS period_number
FROM loans l
CROSS JOIN generate_series(
    DATE_TRUNC('month', CAST(l.origination_date AS DATE))::TIMESTAMP,
    (DATE_TRUNC('month', CAST(l.origination_date AS DATE)) + INTERVAL '120 months')::TIMESTAMP,
    INTERVAL '1 month'
) AS gs(period_date)
WHERE l.lender_id = {{lender_id}}
  -- 👇 RANGE LOGIC: Captures everything from Start of Time up to the Target Date
  AND (
      l.year < {{end_year}} OR
      (l.year = {{end_year}} AND l.month < {{end_month}}) OR
      (l.year = {{end_year}} AND l.month = {{end_month}} AND l.day <= {{end_day}})
  );

-- 2️⃣ Aggregate payments (Uses the same range logic)
CREATE OR REPLACE TEMP VIEW transactions_by_period AS
SELECT
    loan_id,
    DATE_TRUNC('month', CAST(actual_payment_date AS DATE)) AS period_start,
    SUM(actual_total_amount)::DOUBLE AS cash_paid,
    SUM(write_off_amount)::DOUBLE AS write_off_amt,
    SUM(penalty_amount)::DOUBLE AS penalty_amt
FROM actual_payments
WHERE lender_id = {{lender_id}}
  AND (
      year < {{end_year}} OR
      (year = {{end_year}} AND month < {{end_month}}) OR
      (year = {{end_year}} AND month = {{end_month}} AND day <= {{end_day}})
  )
GROUP BY loan_id, period_start;

-- 4️⃣ Recursive loan state engine (Cleaned up for Athena Export)
CREATE OR REPLACE TEMP VIEW loan_state AS
WITH RECURSIVE balance_engine AS (
    SELECT
        l.loan_id,
        l.lender_id,
        c.period_number,
        c.period_start,
        l.loan_amount::DOUBLE AS opening_principal,
        l.loan_amount::DOUBLE AS closing_principal
    FROM loans l
    JOIN loan_calendar c ON l.loan_id = c.loan_id AND c.period_number = 1
    WHERE l.lender_id = {{lender_id}}

    UNION ALL

    SELECT
        b.loan_id,
        b.lender_id,
        c.period_number,
        c.period_start,
        b.closing_principal AS opening_principal,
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
SELECT * FROM balance_engine;
