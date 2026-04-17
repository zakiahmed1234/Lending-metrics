import os
import uuid
import csv
import random
from datetime import date, timedelta
import pandas as pd
import json

# --- Configuration ---
OUTPUT_DIR = 'FakeData'
NUM_BORROWERS = 100
NUM_LOANS = 150

# Using the consistent demo lender ID
DEMO_LENDER_ID = "LENDER_20260215211159_62T"

def generate_borrowers(num_borrowers):
    borrowers = []
    cities = [('London', 'UK'), ('New York', 'USA'), ('Toronto', 'CA'), ('Nairobi', 'KE'), ('Lagos', 'NG')]
    occupations = ['Engineer', 'Doctor', 'Teacher', 'Farmer', 'Shopkeeper', 'Artist']
    
    for i in range(num_borrowers):
        city, country = random.choice(cities)
        edu_boost = {'PhD': 1.8, 'Masters': 1.4, 'Bachelors': 1.1, 'Diploma': 0.9}
        edu = random.choice(list(edu_boost.keys()))
        base_income = random.uniform(15000, 120000)
        final_income = base_income * edu_boost[edu]

        borrowers.append({
            'borrower_id': str(uuid.uuid4()),
            'borrower_type': random.choice(['Individual', 'SME']),
            'gender': random.choice(['Male', 'Female', 'Non-binary']),
            'age': random.randint(22, 65),
            'location_details': f'{random.randint(10, 5000)} High St',
            'location_city': city,
            'location_state_province': city,
            'location_country': country,
            'borrower_name': f'Borrower_{uuid.uuid4().hex[:6]}',
            'education_level': edu,
            'occupation': random.choice(occupations),
            'num_dependents': random.randint(0, 4),
            'income_amount': round(final_income, 2),
            'income_currency': 'USD'
        })
    return borrowers

def generate_loans(borrowers, num_loans):
    loans = []
    # Spanning last 3 years to create historical trend
    start_date = date(2023, 1, 1)
    
    for i in range(num_loans):
        borrower = random.choice(borrowers)
        orig_date = start_date + timedelta(days=random.randint(0, 1000))
        maturity_date = orig_date + timedelta(days=random.randint(180, 1095))
        
        cscore = random.randint(400, 850)
        # Risk-based pricing: lower score = higher rate
        interest_rate = round(max(4.5, 35.0 - (cscore / 25.0)), 2)
        
        amount = round(random.uniform(1000, 75000), 2)
        
        status_roll = random.random()
        if status_roll < 0.08: status = 'Defaulted'
        elif status_roll < 0.25: status = 'PaidOff'
        elif status_roll < 0.35: status = 'Late'
        else: status = 'Active'

        loans.append({
            'loan_id': str(uuid.uuid4()),
            'borrower_id': borrower['borrower_id'],
            'product_type': random.choice(['Consumer', 'Inventory', 'Asset Finance']),
            'origination_date': orig_date.strftime('%Y-%m-%d'),
            'loan_amount': amount,
            'maturity_date': maturity_date.strftime('%Y-%m-%d'),
            'interest_rate': interest_rate,
            'currency': 'USD',
            'originator_id': 'WA-DEMO-01',
            'origination_fee_amount': round(amount * 0.02, 2),
            'repayment_profile': 'Annuity',
            'loan_status': status,
            'predecessor_loan_id': None,
            'loan_grade': random.choice(['A+', 'A', 'B', 'C', 'D', 'F']),
            'credit_bureau_score': str(cscore),
            'internal_score': round(random.uniform(0, 100), 2),
            'loan_use': random.choice(['Business Growth', 'Emergency', 'Education', 'Inventory']),
            'total_loan_write_off_amount': round(amount * 0.8, 2) if status == 'Defaulted' else 0.0
        })
    return loans

def generate_repayments(loans):
    scheduled = []
    actual = []
    
    for loan in loans:
        orig_date = pd.to_datetime(loan['origination_date'])
        tenor_months = 12
        monthly_principal = round(loan['loan_amount'] / tenor_months, 2)
        monthly_interest = round((loan['loan_amount'] * (loan['interest_rate']/100)) / tenor_months, 2)
        
        for i in range(1, tenor_months + 1):
            due_date = (orig_date + pd.DateOffset(months=i)).date()
            
            # Skip future payments for analytics realism
            if due_date > date(2026, 4, 17):
                continue
                
            scheduled.append({
                'loan_id': loan['loan_id'],
                'scheduled_instalment_date': due_date.strftime('%Y-%m-%d'),
                'scheduled_principal': monthly_principal,
                'scheduled_interest': monthly_interest,
                'scheduled_fees': 0.0,
                'scheduled_vat': 0.0
            })
            
            # Realistic payment behavior
            pay_roll = random.random()
            if loan['loan_status'] == 'Defaulted' and i > 4: continue
            if loan['loan_status'] == 'Late' and i == tenor_months: continue
            
            if pay_roll < 0.96: # Regular payer
                actual.append({
                    'payment_id': str(uuid.uuid4()),
                    'loan_id': loan['loan_id'],
                    'actual_payment_date': due_date.strftime('%Y-%m-%d'),
                    'actual_total_amount': monthly_principal + monthly_interest,
                    'actual_principal': monthly_principal,
                    'actual_interest': monthly_interest,
                    'actual_fees': 0.0,
                    'actual_vat': 0.0,
                    'penalty_amount': 0.0,
                    'write_off_amount': 0.0,
                    'payment_notes': 'Automated'
                })
    return scheduled, actual

def generate_collateral(loans):
    cols = []
    vals = []
    for loan in loans:
        if random.random() < 0.7:
            cid = str(uuid.uuid4())
            cols.append({
                'collateral_id': cid,
                'loan_id': loan['loan_id'],
                'collateral_type': random.choice(['Vehicle', 'Real Estate', 'Equipment']),
                'additional_info': 'High quality asset'
            })
            vals.append({
                'valuation_id': str(uuid.uuid4()),
                'collateral_id': cid,
                'valuation_date': loan['origination_date'],
                'collateral_value': round(loan['loan_amount'] * random.uniform(1.2, 3.0), 2),
                'value_currency': 'USD'
            })
    return cols, vals

def write_csv(data, filename):
    if not data: return
    filepath = os.path.join(OUTPUT_DIR, filename)
    keys = data[0].keys()
    with open(filepath, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=keys)
        writer.writeheader()
        writer.writerows(data)

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print(f"💎 Generating rich data for {DEMO_LENDER_ID}...")
    
    borrowers = generate_borrowers(NUM_BORROWERS)
    write_csv(borrowers, 'borrowers.csv')
    
    loans = generate_loans(borrowers, NUM_LOANS)
    write_csv(loans, 'loans.csv')
    
    sched, actual = generate_repayments(loans)
    write_csv(sched, 'scheduled_repayments.csv')
    write_csv(actual, 'actual_payments.csv')
    
    cols, vals = generate_collateral(loans)
    write_csv(cols, 'collateral.csv')
    write_csv(vals, 'collateral_valuation.csv')
    
    print(f"✅ Rich demo data generated in {OUTPUT_DIR}/")

if __name__ == "__main__":
    main()
