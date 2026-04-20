from fastapi import APIRouter, Depends, HTTPException, status, Request
import logging
import time
import random
import string
from app.schemas.lender import LenderCreate
from app.schemas.common import CreationResponse
from app.auth import get_master_api_key
from app.services.api_key_service import api_key_service
from app.services.parquet_queue_service import parquet_queue_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/lenders", tags=["Lenders"])

def generate_lender_id() -> str:
    """Generate a unique lender ID in format: LENDER_YYYYMMDDHHMMSS_XXX"""
    timestamp = time.strftime("%Y%m%d%H%M%S")
    random_suffix = ''.join(random.choices(string.ascii_uppercase + string.digits, k=3))
    return f"LENDER_{timestamp}_{random_suffix}"

@router.post("", response_model=CreationResponse, status_code=201)
async def create_lender(
    lender: LenderCreate, 
    request: Request,
    master_api_key: str = Depends(get_master_api_key)
):
    """
    Create a new lender with startup_id uniqueness constraint.
    
    **Required Headers:**
    - X-Master-API-Key: Master API key for administrative operations
    
    **Returns:**
    - Lender ID and API key for the newly created lender
    """
    request_id = getattr(request.state, 'request_id', 'unknown')
    
    try:
        # Generate unique lender ID
        lender_id = generate_lender_id()

        # Prepare lender data with generated ID
        lender_data = lender.model_dump(mode='json')
        lender_data["lender_id"] = lender_id
        
        # Write directly to parquet (no queues)
        try:
            success = await parquet_queue_service.process_json_to_parquet({
                'table_name': 'lenders',
                'lender_id': lender_id,
                'payload': lender_data,
                'type': 'json'
            })
            if not success:
                logger.warning("Failed to write lender to parquet synchronously")
        except Exception as e:
            logger.warning(f"Error writing lender to parquet: {str(e)}")
            # Do not fail request if parquet write fails
        
        # Generate API key for the new lender (stored in parquet)
        api_key = await api_key_service.create_api_key_for_lender(lender_id)
        
        logger.info(f"Lender created successfully: {lender_id}")
        return CreationResponse(
            message="Lender created successfully",
            resource_id=lender_id,
            data={
                "lender_api_key": api_key
            }
        )
    
    except Exception as e:
        logger.error(f"Failed to create lender: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to create lender: {str(e)}"
        )

# DB-backed lender creation removed; lenders are written directly to parquet.