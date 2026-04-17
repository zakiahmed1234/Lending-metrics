import os
import sys
import io
import uuid
import pandas as pd
import uvicorn
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Request
from datetime import datetime
import boto3
from dotenv import load_dotenv

# Add project root to path so we can import app.*
sys.path.append(os.getcwd())

from app.services.csv_validation_service import CsvValidationService
from app.schemas.csv_upload import CsvUploadResponse
from app.schemas.enums import CsvTypeEnum, CsvStatusEnum

load_dotenv()

app = FastAPI(title="Waafir Demo Upload API (Production Mirror)")

# Configuration for local MinIO
S3_ENDPOINT = "http://localhost:9000"
S3_ACCESS_KEY = "admin"
S3_SECRET_KEY = "password123"
BUCKET_NAME = "zakis-parquet-storage"

s3_client = boto3.client(
    "s3",
    endpoint_url=S3_ENDPOINT,
    aws_access_key_id=S3_ACCESS_KEY,
    aws_secret_access_key=S3_SECRET_KEY,
    region_name="us-east-1"
)

# Helper for Parquet conversion (mimicking the worker logic)
def convert_to_parquet_and_upload(df: pd.DataFrame, table_name: str, lender_id: str, original_filename: str):
    # Process dates
    date_cols = {
        'loans': ['origination_date', 'maturity_date'],
        'actual_payments': ['actual_payment_date'],
        'scheduled_repayments': ['scheduled_instalment_date'],
        'collateral_valuation': ['valuation_date']
    }.get(table_name, [])
    
    for col in date_cols:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors='coerce').dt.strftime('%Y-%m-%d')
            
    # Add partitioning columns
    if 'lender_id' not in df.columns:
        df['lender_id'] = lender_id
        
    now = datetime.now()
    df['year'] = str(now.year)
    df['month'] = f"{now.month:02d}"
    df['day'] = f"{now.day:02d}"
    
    # Convert to Parquet
    parquet_buffer = io.BytesIO()
    df.to_parquet(parquet_buffer, index=False, engine='pyarrow')
    
    # Construct Hive path
    hive_key = (
        f"FakeData/{table_name}/"
        f"lender_id={lender_id}/"
        f"year={now.year}/"
        f"month={now.month:02d}/"
        f"day={now.day:02d}/"
        f"{original_filename.replace('.csv', '.parquet')}"
    )
    
    s3_client.put_object(
        Bucket=BUCKET_NAME,
        Key=hive_key,
        Body=parquet_buffer.getvalue()
    )
    return hive_key

async def upload_csv_file_logic(file: UploadFile, csv_type: str, lender_id: str) -> CsvUploadResponse:
    if not file.filename.endswith('.csv'):
        raise HTTPException(status_code=400, detail="File must be a CSV file")
        
    content = await file.read()
    
    # 1. Validate CSV Structure (using production service)
    csv_validator = CsvValidationService()
    csv_validator.validate_csv_file(content, csv_type)
    
    # 2. Upload original CSV to "historical_data" (Production behavior)
    startup_id = "demo-startup-123"
    csv_s3_key = f"startup-{startup_id}/historical_data/{csv_type}.csv"
    
    s3_client.put_object(
        Bucket=BUCKET_NAME,
        Key=csv_s3_key,
        Body=content
    )
    
    # 3. Synchronously convert to Parquet for this demo (Production does this via SQS/Worker)
    df = pd.read_csv(io.BytesIO(content))
    parquet_key = convert_to_parquet_and_upload(df, csv_type, lender_id, file.filename)
    
    now = datetime.utcnow()
    return CsvUploadResponse(
        id=uuid.uuid4(),
        lender_id=lender_id,
        csv_type=CsvTypeEnum(csv_type),
        s3_path=csv_s3_key,
        status=CsvStatusEnum.SUCCESS, # In demo, we process immediately
        failure_reason=None,
        records_loaded=len(df),
        created_at=now,
        updated_at=now
    )

# Production-style endpoints
@app.post("/csv-uploads/borrowers", response_model=CsvUploadResponse)
async def upload_borrowers(file: UploadFile = File(...), lender_id: str = "lender_demo_1"):
    return await upload_csv_file_logic(file, "borrowers", lender_id)

@app.post("/csv-uploads/loan", response_model=CsvUploadResponse)
async def upload_loan(file: UploadFile = File(...), lender_id: str = "lender_demo_1"):
    return await upload_csv_file_logic(file, "loans", lender_id)

@app.post("/csv-uploads/payment", response_model=CsvUploadResponse)
async def upload_payment(file: UploadFile = File(...), lender_id: str = "lender_demo_1"):
    return await upload_csv_file_logic(file, "actual_payments", lender_id)

@app.post("/csv-uploads/scheduled-repayment", response_model=CsvUploadResponse)
async def upload_scheduled_repayment(file: UploadFile = File(...), lender_id: str = "lender_demo_1"):
    return await upload_csv_file_logic(file, "scheduled_repayments", lender_id)

@app.post("/csv-uploads/collateral", response_model=CsvUploadResponse)
async def upload_collateral(file: UploadFile = File(...), lender_id: str = "lender_demo_1"):
    return await upload_csv_file_logic(file, "collateral", lender_id)

@app.post("/csv-uploads/collateral-valuation", response_model=CsvUploadResponse)
async def upload_collateral_valuation(file: UploadFile = File(...), lender_id: str = "lender_demo_1"):
    return await upload_csv_file_logic(file, "collateral_valuation", lender_id)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8001)
