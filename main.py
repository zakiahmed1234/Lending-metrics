import os
import glob
import re
import duckdb
import pandas as pd
import json
import plotly.express as px
import plotly.graph_objects as go
import shutil
import numpy as np
from fastapi import FastAPI, HTTPException, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional, Dict, Any, List
from datetime import datetime
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Minimal Waafir API")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# DuckDB connection
db = duckdb.connect(':memory:')

# In-memory storage for graphs
graph_cache = {}

def sanitize_data(obj):
    if isinstance(obj, dict):
        return {k: sanitize_data(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [sanitize_data(i) for i in obj]
    elif isinstance(obj, (float, np.float64, np.float32)):
        import math
        if math.isnan(obj) or math.isinf(obj):
            return None
        return float(obj)
    elif isinstance(obj, (int, np.int64, np.int32)):
        return int(obj)
    elif isinstance(obj, np.ndarray):
        return sanitize_data(obj.tolist())
    elif hasattr(obj, 'to_dict'):
        return sanitize_data(obj.to_dict())
    return obj

class ChartFactory:
    @staticmethod
    def _to_json(fig):
        fig.update_layout(
            template="plotly_white",
            margin=dict(t=50, b=20, l=20, r=20),
            autosize=True,
            hovermode='x unified'
        )
        # fig.to_dict() is safe and fast
        return sanitize_data(fig.to_dict())

    @staticmethod
    def score_prog(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        df['origination_month'] = pd.to_datetime(df['origination_month'])
        df = df.sort_values('origination_month')
        ext = pd.to_numeric(df['avg_external_score'], errors='coerce').fillna(0)
        int_ = pd.to_numeric(df['avg_internal_score'], errors='coerce').fillna(0)
        df['ext_z'] = (ext - ext.mean()) / ext.std() if ext.std() != 0 else 0
        df['int_z'] = (int_ - int_.mean()) / int_.std() if int_.std() != 0 else 0
        fig = go.Figure()
        x_axis = df['origination_month'].dt.strftime('%Y-%m').tolist()
        fig.add_trace(go.Scatter(x=x_axis, y=df['ext_z'].tolist(), mode='lines+markers', name='External (z)'))
        fig.add_trace(go.Scatter(x=x_axis, y=df['int_z'].tolist(), mode='lines+markers', name='Internal (z)'))
        fig.update_layout(title='Standardised Score Trends')
        return ChartFactory._to_json(fig)

    @staticmethod
    def status_distribution(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        df['mob'] = pd.to_numeric(df['mob'], errors='coerce')
        counts = df.groupby(['mob', 'status_at_mob']).size().reset_index(name='count')
        total = counts.groupby('mob')['count'].transform('sum')
        counts['pct'] = (counts['count'] / total) * 100
        fig = px.area(counts, x='mob', y='pct', color='status_at_mob', title="Status Distribution (%)")
        return ChartFactory._to_json(fig)

    @staticmethod
    def instalment_delinquency(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        df = df.sort_values('scheduled_instalment_date')
        df['cum_dpd'] = (df['dpd_category'] == 'dpd 90+').astype(int).cumsum()
        fig = go.Figure(go.Scatter(x=pd.to_datetime(df['scheduled_instalment_date']).dt.strftime('%Y-%m-%d').tolist(), y=df['cum_dpd'].tolist(), fill='tozeroy', line_color='red'))
        fig.update_layout(title="Cumulative Defaults (90+ DPD)")
        return ChartFactory._to_json(fig)

    @staticmethod
    def defaults(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        df['vintage'] = pd.to_datetime(df['vintage'])
        counts = df.groupby('vintage')['loan_id'].count().reset_index().sort_values('vintage')
        fig = go.Figure(go.Bar(x=counts['vintage'].dt.strftime('%Y-%m').tolist(), y=counts['loan_id'].tolist(), marker_color='red'))
        fig.update_layout(title='Defaults per Vintage')
        return ChartFactory._to_json(fig)

    @staticmethod
    def grade_dist(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        df['origination_month'] = pd.to_datetime(df['origination_month'])
        pivot = df.pivot(index='origination_month', columns='loan_grade', values='pct_of_monthly_count').fillna(0)
        fig = go.Figure()
        for g in [col for col in ['A','B','C'] if col in pivot.columns]:
            fig.add_trace(go.Scatter(x=pivot.index.strftime('%Y-%m').tolist(), y=pivot[g].tolist(), stackgroup='one', name=f'Grade {g}'))
        fig.update_layout(title='Grade Mix Over Time')
        return ChartFactory._to_json(fig)

    @staticmethod
    def credit_profiles(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        df = df[df['loan_sequence_number'] > 1]
        if df.empty: return ChartFactory._to_json(go.Figure())
        agg = df.groupby('loan_sequence_number')[['bureau_score_delta', 'internal_score_delta']].mean().reset_index()
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=agg['loan_sequence_number'].tolist(), y=agg['bureau_score_delta'].tolist(), name='Bureau Δ'))
        fig.add_trace(go.Scatter(x=agg['loan_sequence_number'].tolist(), y=agg['internal_score_delta'].tolist(), name='Internal Δ'))
        fig.add_shape(type="line", x0=agg['loan_sequence_number'].min(), x1=agg['loan_sequence_number'].max(), y0=0, y1=0, line=dict(dash="dash"))
        fig.update_layout(title='Avg Score Change by Loan Sequence')
        return ChartFactory._to_json(fig)

    @staticmethod
    def unique_borrower_delta(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        df = df.sort_values('signup_month')
        x = pd.to_datetime(df['signup_month']).dt.strftime('%Y-%m').tolist()
        fig = go.Figure()
        fig.add_trace(go.Bar(x=x, y=df['new_borrowers_this_month'].tolist(), name='New', yaxis='y1'))
        fig.add_trace(go.Scatter(x=x, y=df['total_borrowers_to_date'].tolist(), name='Total', yaxis='y2'))
        fig.update_layout(title='Borrower Growth', yaxis=dict(title='Monthly New'), yaxis2=dict(title='Total', overlaying='y', side='right'))
        return ChartFactory._to_json(fig)

    @staticmethod
    def loan_interval(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        y_vals = pd.to_numeric(df[df['total_repeat_loans'] > 1]['avg_days_between_loans'], errors='coerce').dropna().tolist()
        fig = go.Figure(go.Histogram(x=y_vals, nbinsx=15, marker_color='#1abc9c'))
        fig.update_layout(title='Days Between Repeat Loans')
        return ChartFactory._to_json(fig)

    @staticmethod
    def location_monthly(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        pivot = df.pivot_table(index='approval_month', columns='location_state_province', values='total_amount_approved', aggfunc='sum', fill_value=0)
        fig = go.Figure()
        for loc in pivot.columns:
            fig.add_trace(go.Scatter(x=pd.to_datetime(pivot.index).strftime('%Y-%m').tolist(), y=pivot[loc].tolist(), name=loc))
        fig.update_layout(title='Regional Volume')
        return ChartFactory._to_json(fig)

    @staticmethod
    def loan_use_monthly(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        pivot = df.pivot(index='disbursement_month', columns='loan_use', values='monthly_amount').fillna(0)
        fig = go.Figure()
        for use in pivot.columns:
            fig.add_trace(go.Scatter(x=pd.to_datetime(pivot.index).strftime('%Y-%m').tolist(), y=pivot[use].tolist(), name=use))
        fig.update_layout(title='Volume by Loan Use')
        return ChartFactory._to_json(fig)

    @staticmethod
    def fee_per_amount_over_time(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        df = df.sort_values('origination_month')
        fig = go.Figure(go.Scatter(x=pd.to_datetime(df['origination_month']).dt.strftime('%Y-%m-%d').tolist(), y=df['fee_yield_ratio_pct'].tolist(), mode='lines+markers', marker_color='#2ecc71'))
        fig.update_layout(title='Fee Yield Ratio Over Time')
        return ChartFactory._to_json(fig)

    @staticmethod
    def pricing_over_risk(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        df['origination_month'] = pd.to_datetime(df['origination_month'])
        df_pivot = df.pivot(index='origination_month', columns='loan_grade', values='pct_of_monthly_volume').fillna(0)
        fig = go.Figure()
        for grade in ['A', 'B', 'C']:
            if grade in df_pivot.columns:
                fig.add_trace(go.Scatter(x=df_pivot.index.strftime('%Y-%m').tolist(), y=df_pivot[grade].tolist(), mode='lines+markers', name=f'Grade {grade}'))
        fig.update_layout(title='Monthly Volume % by Grade')
        return ChartFactory._to_json(fig)

    @staticmethod
    def yield_curve_evolution(df):
        if df is None or df.empty: return ChartFactory._to_json(go.Figure())
        df['origination_vintage'] = pd.to_datetime(df['origination_vintage'])
        df['maturity_month'] = pd.to_datetime(df['maturity_month'])
        selected = sorted(df['origination_vintage'].unique(), reverse=True)[:3]
        fig = go.Figure()
        for v in selected:
            v_df = df[df['origination_vintage'] == v].sort_values('maturity_month')
            fig.add_trace(go.Scatter(x=v_df['maturity_month'].dt.strftime('%Y-%m').tolist(), y=v_df['weighted_avg_yield'].tolist(), mode='lines+markers', name=f'Vintage {v.strftime("%Y-%m")}'))
        fig.update_layout(title='Yield Curve (Top 3 Vintages)')
        return ChartFactory._to_json(fig)

def clean_sql(sql):
    """Remove comments and extra whitespace from SQL."""
    sql = re.sub(r'/\*.*?\*/', '', sql, flags=re.DOTALL)
    sql = re.sub(r'--.*', '', sql)
    return sql.strip()

def load_data(lender_id="L1"):
    """Load CSV files and run foundational recursive SQL."""
    data_dir = os.path.join(os.path.dirname(__file__), 'data')
    csv_files = glob.glob(os.path.join(data_dir, '*.csv'))
    
    for csv_file in csv_files:
        table_name = os.path.basename(csv_file).replace('.csv', '')
        logger.info(f"Loading {csv_file} into table {table_name}")
        db.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM read_csv_auto('{csv_file}')")
        
        # Add year, month, day columns and lender_id if missing
        cols = [c[0] for c in db.execute(f"DESCRIBE {table_name}").fetchall()]
        if 'lender_id' not in cols:
            db.execute(f"ALTER TABLE {table_name} ADD COLUMN lender_id VARCHAR DEFAULT '{lender_id}'")
        
        # Ensure lender_id is consistent
        db.execute(f"UPDATE {table_name} SET lender_id = '{lender_id}' WHERE lender_id IS NULL OR lender_id = ''")
        
        date_col = next((c for c in ['origination_date', 'payment_date', 'actual_payment_date', 'scheduled_instalment_date', 'created_at', 'valuation_date'] if c in cols), None)
        if date_col and 'year' not in cols:
            db.execute(f"ALTER TABLE {table_name} ADD COLUMN year INTEGER")
            db.execute(f"ALTER TABLE {table_name} ADD COLUMN month INTEGER")
            db.execute(f"ALTER TABLE {table_name} ADD COLUMN day INTEGER")
            db.execute(f"UPDATE {table_name} SET year = YEAR(CAST({date_col} AS DATE)), month = MONTH(CAST({date_col} AS DATE)), day = DAY(CAST({date_col} AS DATE))")

    # Foundation SQLs
    sql_base = os.path.join(os.path.dirname(__file__), 'sql')
    foundation_sqls = [
        ('recursive_loan_state.sql', None),
        ('metrics/risk_metrics/instalment_delinquency_maker.sql', 'instalment_delinquency')
    ]
    
    params = {
        "lender_id": lender_id,
        "start_year": 2020, "start_month": 1, "start_day": 1,
        "end_year": 2026, "end_month": 12, "end_day": 31
    }
    
    for sql_rel_path, target_table in foundation_sqls:
        sql_path = os.path.join(sql_base, sql_rel_path)
        if os.path.exists(sql_path):
            with open(sql_path, 'r') as f:
                sql = clean_sql(f.read())
                for key, value in params.items():
                    placeholder = f"${{{key}}}"
                    sql = sql.replace(placeholder, f"'{value}'" if isinstance(value, str) else str(value))
                
                try:
                    if target_table:
                        db.execute(f"CREATE OR REPLACE TABLE {target_table} AS {sql}")
                    else:
                        for stmt in sql.split(';'):
                            if stmt.strip():
                                db.execute(stmt)
                    logger.info(f"Successfully loaded foundation SQL: {sql_rel_path}")
                except Exception as e:
                    logger.error(f"Error loading foundation SQL {sql_rel_path}: {e}")

def run_pipeline(lender_id: str):
    """Execute all metrics and generate graphs."""
    logger.info(f"Running pipeline for lender {lender_id}")
    load_data(lender_id) # Refresh state for this lender
    
    params = {
        "lender_id": lender_id,
        "start_year": 2020, "start_month": 1, "start_day": 1,
        "end_year": datetime.now().year, "end_month": datetime.now().month, "end_day": datetime.now().day
    }
    
    metrics = {
        'risk_metrics': ['status_distribution', 'defaults', 'instalment_delinquency'],
        'credit_metrics': ['score_prog', 'credit_profiles', 'grade_dist', 'loan_interval'],
        'pricing_metrics': ['fee_per_amount_over_time', 'pricing_over_risk', 'yield_curve_evolution'],
        'impact_metrics': ['location_monthly', 'loan_use_monthly', 'unique_borrower_delta']
    }
    
    results = {}
    sql_base = os.path.join(os.path.dirname(__file__), 'sql', 'metrics')
    
    for category, m_list in metrics.items():
        for metric in m_list:
            if metric == 'instalment_delinquency':
                try:
                    df = db.execute("SELECT * FROM instalment_delinquency").fetch_df()
                    results[metric] = ChartFactory.instalment_delinquency(df)
                    continue
                except Exception as e:
                    logger.error(f"Error in special metric {metric}: {e}")
                    continue

            sql_path = os.path.join(sql_base, category, f"{metric}.sql")
            if not os.path.exists(sql_path): continue
            
            with open(sql_path, 'r') as f:
                sql = clean_sql(f.read())
                for key, value in params.items():
                    placeholder = f"${{{key}}}"
                    sql = sql.replace(placeholder, f"'{value}'" if isinstance(value, str) else str(value))
                
                try:
                    df = db.execute(sql).fetch_df()
                    if hasattr(ChartFactory, metric):
                        results[metric] = getattr(ChartFactory, metric)(df)
                    else:
                        results[metric] = {"data": sanitize_data(df.to_dict(orient='records')), "type": "raw"}
                except Exception as e:
                    logger.error(f"Error in metric {metric}: {e}")
    
    results = sanitize_data(results)
    graph_cache[lender_id] = results
    return results

@app.on_event("startup")
async def startup_event():
    run_pipeline("L1")

@app.get("/")
async def root():
    return {"status": "ok", "message": "Minimal Waafir API"}

@app.post("/lenders")
async def create_lender(payload: Dict[str, Any]):
    lender_id = f"L_{payload.get('lender_name', 'DEMO').upper()[:4]}_{datetime.now().strftime('%M%S')}"
    return {
        "resource_id": lender_id,
        "data": {"lender_api_key": f"key_{lender_id}"}
    }

@app.post("/csv-uploads/{target}")
async def upload_csv(target: str, file: UploadFile = File(...)):
    mapping = {
        "borrowers": "borrowers.csv",
        "loan": "loans.csv",
        "payment": "actual_payments.csv",
        "scheduled-repayment": "scheduled_repayments.csv",
        "collateral": "collateral.csv",
        "collateral-valuation": "collateral_valuation.csv"
    }
    filename = mapping.get(target)
    if not filename:
        raise HTTPException(status_code=400, detail=f"Unknown target: {target}")
    
    data_dir = os.path.join(os.path.dirname(__file__), 'data')
    os.makedirs(data_dir, exist_ok=True)
    file_path = os.path.join(data_dir, filename)
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    
    return {"status": "success", "filename": filename}

@app.post("/maintenance/run-metrics/{lender_id}")
async def maintenance_run_metrics(lender_id: str):
    run_pipeline(lender_id)
    return {"status": "success", "message": f"Metrics updated for {lender_id}"}

@app.get("/graphs/{lender_id}")
async def get_graphs(lender_id: str):
    if lender_id not in graph_cache:
        run_pipeline(lender_id)
    return graph_cache.get(lender_id, {})

@app.get("/metrics/delinquency")
async def get_delinquency(lender_id: str = "L1"):
    try:
        # Check if table exists, if not run pipeline
        tables = [r[0] for r in db.execute("SHOW TABLES").fetchall()]
        if 'instalment_delinquency' not in tables:
            run_pipeline(lender_id)
            
        df = db.execute("SELECT * FROM instalment_delinquency").fetch_df()
        if 'period_number' not in df.columns:
            df['period_number'] = 1
        if 'period_start' not in df.columns and 'scheduled_instalment_date' in df.columns:
            df['period_start'] = df['scheduled_instalment_date']
        return sanitize_data(df.to_dict(orient='records'))
    except Exception as e:
        logger.error(f"Error fetching delinquency: {e}")
        return []

@app.get("/metrics/loan-state")
async def get_loan_state(lender_id: str = "L1"):
    try:
        tables = [r[0] for r in db.execute("SHOW TABLES").fetchall()]
        if 'loan_state' not in tables:
            run_pipeline(lender_id)
            
        df = db.execute("SELECT * FROM loan_state").fetch_df()
        return sanitize_data(df.to_dict(orient='records'))
    except Exception as e:
        logger.error(f"Error fetching loan state: {e}")
        return []

@app.get("/metrics/{category}/{metric}")
async def get_metric(category: str, metric: str, lender_id: str = "L1"):
    sql_path = os.path.join(os.path.dirname(__file__), 'sql', 'metrics', category, f"{metric}.sql")
    if not os.path.exists(sql_path):
        raise HTTPException(status_code=404, detail="Metric not found")
    
    params = {"lender_id": lender_id, "start_year": 2020, "start_month": 1, "start_day": 1, "end_year": 2026, "end_month": 12, "end_day": 31}
    with open(sql_path, 'r') as f:
        sql = clean_sql(f.read())
        for key, value in params.items():
            placeholder = f"${{{key}}}"
            sql = sql.replace(placeholder, f"'{value}'" if isinstance(value, str) else str(value))
    
    df = db.execute(sql).fetch_df()
    return sanitize_data(df.to_dict(orient='records'))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
