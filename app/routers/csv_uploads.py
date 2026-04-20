from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, Query, Request
from typing import Optional
import tempfile
import os
import logging
from uuid import UUID, uuid4
import time
import asyncio
from datetime import datetime

from ..services.csv_validation_service import CsvValidationService
from ..schemas.csv_upload import (
    CsvUploadResponse
)
from ..schemas.enums import CsvTypeEnum, CsvStatusEnum
from ..auth import get_dual_authentication
from ..services.s3_service import S3Service
from ..services.parquet_queue_service import parquet_queue_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/csv-uploads", tags=["CSV Uploads"])

# With dual authentication, we always get lender_id directly from authentication
# This function is simplified since dual auth always returns lender_id
def get_lender_id_for_dual_auth(lender_id: str) -> str:
    """
    Simple pass-through for dual authentication - lender_id is already validated
    
    Args:
        lender_id: Lender ID from dual authentication
        
    Returns:
        lender_id as string
    """
    return lender_id

@router.post("/borrowers", response_model=CsvUploadResponse)
async def upload_borrowers_csv(
    request: Request,
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    """
    Upload borrowers CSV file
    
    **Authentication Required:**
    - X-API-Key: Your lender API key (for lender identification) 
    - X-Master-API-Key: Master API key (for authorization)
    
    Both headers must be provided for access to CSV upload endpoints.
    """
    return await upload_csv_file(file, "borrowers", lender_id)

@router.post("/collateral-valuation", response_model=CsvUploadResponse)
async def upload_collateral_valuation_csv(
    request: Request,
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    """Upload collateral valuation CSV file - Requires both X-API-Key (lender) and X-Master-API-Key headers"""
    return await upload_csv_file(file, "collateral_valuation", lender_id)

@router.post("/collateral", response_model=CsvUploadResponse)
async def upload_collateral_csv(
    request: Request,
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    """Upload collateral CSV file - Requires both X-API-Key (lender) and X-Master-API-Key headers"""
    return await upload_csv_file(file, "collateral", lender_id)

@router.post("/loan", response_model=CsvUploadResponse)
async def upload_loan_csv(
    request: Request,
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    """Upload loan CSV file - Requires both X-API-Key (lender) and X-Master-API-Key headers"""
    return await upload_csv_file(file, "loans", lender_id)

@router.post("/payment", response_model=CsvUploadResponse)
async def upload_payment_csv(
    request: Request,
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    """Upload payment CSV file - Requires both X-API-Key (lender) and X-Master-API-Key headers"""
    return await upload_csv_file(file, "actual_payments", lender_id)

@router.post("/scheduled-repayment", response_model=CsvUploadResponse)
async def upload_scheduled_repayment_csv(
    request: Request,
    file: UploadFile = File(...),
    lender_id: str = Depends(get_dual_authentication)
):
    """Upload scheduled repayment CSV file - Requires both X-API-Key (lender) and X-Master-API-Key headers"""
    return await upload_csv_file(file, "scheduled_repayments", lender_id)

# Common upload function
async def upload_csv_file(
    file: UploadFile,
    csv_type: str,
    lender_id: str
) -> CsvUploadResponse:
    """
    Common function to handle CSV file uploads
    
    Args:
        file: Uploaded file
        csv_type: Type of CSV (table name)
        lender_id: Lender ID from authentication
        session: Database session
        
    Returns:
        CsvUploadResponse with upload details
    """
    # Validate file type
    if not file.filename.endswith('.csv'):
        raise HTTPException(
            status_code=400,
            detail="File must be a CSV file"
        )
    logger.info(f"Uploading {csv_type} CSV file for lender {lender_id}")
    # Validate CSV column structure
    content = await file.read()
    await file.seek(0)  # Reset file pointer for later use
    
    csv_validator = CsvValidationService()
    try:
        csv_validator.validate_csv_file(content, csv_type)
        logger.info(f"CSV validation passed for {csv_type} file")
    except HTTPException as e:
        logger.error(f"CSV validation failed for {csv_type}: {e.detail}")
        raise e
    except Exception as e:
        logger.error(f"Unexpected error during CSV validation: {str(e)}")
        raise HTTPException(
            status_code=400,
            detail=f"Error validating CSV file structure: {str(e)}"
        )
    
    # Get startup_id from lender data
    lender_data = await parquet_queue_service.get_lender_by_id(lender_id)
    if not lender_data:
        raise HTTPException(
            status_code=404,
            detail=f"Lender {lender_id} not found. Cannot determine startup_id."
        )
    startup_id = lender_data.get('startup_id')
    if not startup_id:
        raise HTTPException(
            status_code=400,
            detail=f"Lender {lender_id} does not have a startup_id."
        )
    # Convert to string in case it's a UUID object
    startup_id_str = str(startup_id)
    
    # Build S3 key: startup pattern - startup-{startup_id}/historical_data/{csv_type}.csv
    original_filename = os.path.basename(file.filename)
    s3_key = f"startup-{startup_id_str}/historical_data/{csv_type}.csv"
    
    # Create a temporary file to save the uploaded content
    with tempfile.NamedTemporaryFile(delete=False, suffix='.csv') as temp_file:
        try:
            # Write file content (already read during validation)
            temp_file.write(content)
            temp_file.flush()
            
            logger.info(f"Uploading {csv_type} CSV file for lender {lender_id}")
            # Upload to S3 directly with explicit key
            s3_service = S3Service()
            s3_key = await s3_service.upload_file_with_key(
                local_file_path=temp_file.name,
                s3_key=s3_key,
                metadata={"lender_id": lender_id, "csv_type": csv_type}
            )
            # Generate a synthetic upload ID and send parquet notification
            upload_id = uuid4()
            # Append 'queued' status to csv_uploads parquet
            try:
                await parquet_queue_service.append_csv_upload_status(
                    lender_id=lender_id,
                    status_record={
                        'upload_id': str(upload_id),
                        'csv_type': str(csv_type),
                        'file_name': s3_key,
                        'original_filename': original_filename,
                        'status': 'queued',
                        'failure_reason': None,
                        'created_at': datetime.utcnow().isoformat(),
                        'updated_at': datetime.utcnow().isoformat()
                    }
                )
            except Exception as e:
                logger.warning(f"Failed to append 'queued' status for {csv_type} upload {upload_id}: {str(e)}")
            try:
                asyncio.create_task(
                    parquet_queue_service.send_csv_upload_notification(
                        table_name=csv_type,
                        file_path_on_s3=s3_key,
                        lender_id=lender_id,
                        upload_id=str(upload_id),
                        csv_type=csv_type,
                        type='csv',
                        original_filename=original_filename
                    )
                )
                logger.info(f"Parquet notification queued for {csv_type} upload {upload_id}")
            except Exception as e:
                logger.warning(f"Failed to send parquet notification for {csv_type} upload {upload_id}: {str(e)}")
            # Build response without DB dependency
            now = datetime.utcnow()
            return CsvUploadResponse(
                id=upload_id,
                lender_id=lender_id,
                csv_type=CsvTypeEnum(csv_type),
                s3_path=s3_key,
                status=CsvStatusEnum.PENDING,
                failure_reason=None,
                records_loaded=0,
                created_at=now,
                updated_at=now
            )
            
        except Exception as e:
            logger.error(f"Failed to upload {csv_type} CSV: {str(e)}")
            raise HTTPException(
                status_code=500,
                detail=f"Failed to upload CSV file: {str(e)}"
            )
        finally:
            # Clean up temporary file
            try:
                os.unlink(temp_file.name)
            except Exception:
                pass

# Get upload status and history endpoints
@router.get("/status")
async def get_upload_status(
    request: Request,
    csv_type: Optional[str] = Query(None),
    lender_id: str = Depends(get_dual_authentication)
):
    """Get latest CSV upload status.
    - If csv_type is provided, returns the latest record for that type.
    - If not provided, returns the latest record for each csv type.
    """
    try:
        records = await parquet_queue_service.read_csv_upload_status(
            lender_id=lender_id,
            csv_type=csv_type,
            limit=200
        )

        if csv_type:
            if not records:
                return {"lender_id": lender_id, "csv_type": csv_type, "status": "not_found"}
            latest = records[0]
            return {"lender_id": lender_id, "csv_type": csv_type, **latest}

        if not records:
            return {"lender_id": lender_id, "uploads": []}

        # Build latest per csv_type
        latest_by_type = {}
        for rec in records:
            t = rec.get("csv_type") or "unknown"
            prev = latest_by_type.get(t)
            # Prefer record with greater updated_at (fallback to created_at)
            def _ts(r):
                return str(r.get("updated_at") or r.get("created_at") or "")
            if not prev or _ts(rec) > _ts(prev):
                latest_by_type[t] = rec

        uploads = [latest_by_type[t] for t in sorted(latest_by_type.keys())]
        return {"lender_id": lender_id, "count": len(uploads), "uploads": uploads}
    except Exception as e:
        logger.error(f"Failed to read csv upload status: {e}")
        raise HTTPException(status_code=500, detail="Failed to read csv upload status")
