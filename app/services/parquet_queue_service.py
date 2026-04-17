import json
import uuid
import os
import pandas as pd
import boto3
import io
import logging
import asyncio
from datetime import datetime
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

class ParquetQueueService:
    def __init__(self):
        self.bucket = os.getenv("BUCKET_NAME", "zakis-parquet-storage")
        self.s3_endpoint = os.getenv("S3_ENDPOINT", "http://localhost:9000")
        self.s3_client = boto3.client(
            "s3",
            endpoint_url=self.s3_endpoint,
            aws_access_key_id=os.getenv("S3_ACCESS_KEY", "admin"),
            aws_secret_access_key=os.getenv("S3_SECRET_KEY", "password123"),
            region_name="us-east-1"
        )

    async def get_lender_by_id(self, lender_id: str):
        # Mirroring production lender metadata lookup logic
        # For demo, we return a hardcoded lender if it matches your CSV
        if lender_id == "LENDER_20260215211159_62T":
            return {"lender_id": lender_id, "startup_id": "demo-startup-123"}
        return None

    async def append_csv_upload_status(self, lender_id: str, status_record: Dict[str, Any]):
        # Mimicking the parquet status tracking
        df = pd.DataFrame([status_record])
        await self._process_dataframe_to_parquet("csv_uploads", lender_id, df)

    async def send_csv_upload_notification(self, **kwargs):
        # In demo, we process immediately
        table_name = kwargs.get('table_name')
        lender_id = kwargs.get('lender_id')
        s3_key = kwargs.get('file_path_on_s3') # startup-x/historical_data/y.csv
        
        # 1. Download CSV
        resp = self.s3_client.get_object(Bucket=self.bucket, Key=s3_key)
        df = pd.read_csv(io.BytesIO(resp['Body'].read()))
        
        # 2. Convert to Parquet
        await self._process_dataframe_to_parquet(table_name, lender_id, df, kwargs.get('original_filename'))

    async def _process_dataframe_to_parquet(self, table_name, lender_id, df, original_filename=None):
        # Production date processing logic
        date_cols = {
            'loans': ['origination_date', 'maturity_date'],
            'actual_payments': ['actual_payment_date'],
            'scheduled_repayments': ['scheduled_instalment_date'],
            'collateral_valuation': ['valuation_date']
        }.get(table_name, [])
        
        for col in date_cols:
            if col in df.columns:
                df[col] = pd.to_datetime(df[col], errors='coerce').dt.strftime('%Y-%m-%d')

        now = datetime.now()
        df['lender_id'] = lender_id
        df['year'] = str(now.year)
        df['month'] = f"{now.month:02d}"
        df['day'] = f"{now.day:02d}"

        parquet_buffer = io.BytesIO()
        df.to_parquet(parquet_buffer, index=False, engine='pyarrow')
        
        filename = original_filename.replace('.csv', '.parquet') if original_filename else f"{table_name}_data.parquet"
        
        hive_key = (
            f"FakeData/{table_name}/"
            f"lender_id={lender_id}/"
            f"year={now.year}/"
            f"month={now.month:02d}/"
            f"day={now.day:02d}/"
            f"{filename}"
        )
        
        self.s3_client.put_object(
            Bucket=self.bucket,
            Key=hive_key,
            Body=parquet_buffer.getvalue()
        )

    async def start_worker(self):
        """High-fidelity mirror of the production worker loop"""
        logger.info("Demo Parquet Worker started (Mock).")
        logger.info("In this demo, processing is performed synchronously by the API for simplicity.")
        logger.info("This worker is here to mirror the production file structure.")
        try:
            while True:
                await asyncio.sleep(10)
        except asyncio.CancelledError:
            logger.info("Worker shutting down...")

parquet_queue_service = ParquetQueueService()
