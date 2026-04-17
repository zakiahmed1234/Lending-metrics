from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, Query, Request
from typing import Optional
import tempfile
import os
import logging
from uuid import UUID, uuid4
import time
import asyncio
from datetime import datetime

# Absolute imports for the mirrored app
from app.services.csv_validation_service import CsvValidationService
from app.schemas.csv_upload import CsvUploadResponse
from app.schemas.enums import CsvTypeEnum, CsvStatusEnum
from app.auth import get_dual_authentication
from app.services.s3_service import S3Service
from app.services.parquet_queue_service import parquet_queue_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/csv-uploads", tags=["CSV Uploads"])

@router.post("/borrowers", response_model=CsvUploadResponse)
async def upload_borrowers_csv(
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    return await upload_csv_file(file, "borrowers", lender_id)

@router.post("/loan", response_model=CsvUploadResponse)
async def upload_loan_csv(
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    return await upload_csv_file(file, "loans", lender_id)

@router.post("/payment", response_model=CsvUploadResponse)
async def upload_payment_csv(
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    return await upload_csv_file(file, "actual_payments", lender_id)

@router.post("/scheduled-repayment", response_model=CsvUploadResponse)
async def upload_scheduled_repayment_csv(
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    return await upload_csv_file(file, "scheduled_repayments", lender_id)

@router.post("/collateral", response_model=CsvUploadResponse)
async def upload_collateral_csv(
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    return await upload_csv_file(file, "collateral", lender_id)

@router.post("/collateral-valuation", response_model=CsvUploadResponse)
async def upload_collateral_valuation_csv(
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    return await upload_csv_file(file, "collateral_valuation", lender_id)

async def upload_csv_file(
    file: UploadFile,
    csv_type: str,
    lender_id: str
) -> CsvUploadResponse:
    if not file.filename.endswith('.csv'):
        raise HTTPException(status_code=400, detail="File must be a CSV file")
        
    content = await file.read()
    await file.seek(0)
    
    # 1. Validation logic
    csv_validator = CsvValidationService()
    try:
        csv_validator.validate_csv_file(content, csv_type)
    except HTTPException as e:
        raise e
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error validating CSV: {str(e)}")
    
    # 2. Get startup_id (Production mirror logic)
    lender_data = await parquet_queue_service.get_lender_by_id(lender_id)
    if not lender_data:
        raise HTTPException(status_code=404, detail="Lender metadata not found")
    startup_id = lender_data.get('startup_id')
    
    # 3. S3 Upload (Mirrored to local MinIO)
    original_filename = os.path.basename(file.filename)
    s3_key = f"startup-{startup_id}/historical_data/{csv_type}.csv"
    
    with tempfile.NamedTemporaryFile(delete=False, suffix='.csv') as temp_file:
        try:
            temp_file.write(content)
            temp_file.flush()
            
            s3_service = S3Service()
            await s3_service.upload_file_with_key(
                local_file_path=temp_file.name,
                s3_key=s3_key,
                metadata={"lender_id": lender_id, "csv_type": csv_type}
            )
            
            upload_id = uuid4()
            # 4. Status Tracking
            await parquet_queue_service.append_csv_upload_status(
                lender_id=lender_id,
                status_record={
                    'upload_id': str(upload_id),
                    'csv_type': str(csv_type),
                    'file_name': s3_key,
                    'original_filename': original_filename,
                    'status': 'success', # Immediate in demo
                    'created_at': datetime.utcnow().isoformat(),
                    'updated_at': datetime.utcnow().isoformat()
                }
            )
            
            # 5. Background "Notification" (Synchronous for Demo)
            await parquet_queue_service.send_csv_upload_notification(
                table_name=csv_type,
                file_path_on_s3=s3_key,
                lender_id=lender_id,
                upload_id=str(upload_id),
                csv_type=csv_type,
                original_filename=original_filename
            )
            
            now = datetime.utcnow()
            return CsvUploadResponse(
                id=upload_id,
                lender_id=lender_id,
                csv_type=CsvTypeEnum(csv_type),
                s3_path=s3_key,
                status=CsvStatusEnum.SUCCESS,
                failure_reason=None,
                records_loaded=0,
                created_at=now,
                updated_at=now
            )
        finally:
            if os.path.exists(temp_file.name):
                os.unlink(temp_file.name)
