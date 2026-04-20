from fastapi import APIRouter, Depends, HTTPException, status, Request
import logging

from app.schemas.borrower import BorrowerCreate, BorrowerBulkCreate
from app.schemas.common import CreationResponse, BulkResponse, ResponseStatus
from app.services.validation_service import validation_service
from app.auth import get_api_key
from app.services.parquet_queue_service import parquet_queue_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/borrowers", tags=["Borrowers"])

@router.post("", response_model=CreationResponse, status_code=201)
async def create_borrower(
    borrower: BorrowerCreate, 
    request: Request,
    api_key: str = Depends(get_api_key)
):
    """
    Create a single borrower with async processing via parquet queue
    
    - **borrower_id**: Unique borrower identifier
    - **borrower_type**: Individual or SME
    - **gender**: Gender classification
    - All other fields as per schema
    
    Returns the created borrower ID and confirmation.
    """
    request_id = getattr(request.state, 'request_id', 'unknown')
    lender_id = getattr(request.state, 'lender_id', None)
    
    if not lender_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Valid API key with lender_id required."
        )
    
    try:
        # Add lender_id to the data for validation
        borrower_data = borrower.model_dump(mode='json')
        borrower_data['lender_id'] = lender_id
        
        # Validate and convert data before processing
        validated_data = validation_service.validate_and_convert_borrower_data(borrower_data)
        logger.info(f"Validated borrower data: {validated_data}")
            
        # Also enqueue in parquet queue for data processing
        parquet_message_id = await parquet_queue_service.send_json_message(
            table_name="borrowers",
            lender_id=lender_id,
            payload=validated_data,
            message_type="json"
        )
        
        logger.info(f"Borrower data enqueued in parquet queue: {parquet_message_id}")
        return CreationResponse(
            message="Borrower creation queued for processing",
            resource_id=borrower.borrower_id,
            data={"parquet_message_id": parquet_message_id}
        )
        
    except Exception as e:
        logger.error(f"Failed to create borrower {borrower.borrower_id}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to create borrower: {str(e)}"
        )

@router.post("/bulk", response_model=BulkResponse, status_code=201)
async def create_borrowers_bulk(
    bulk_request: BorrowerBulkCreate,
    request: Request,
    api_key: str = Depends(get_api_key)
):
    """
    Create multiple borrowers in bulk with async processing
    
    - Accepts array of borrower objects
    - Processes in batches for efficiency
    - Returns detailed success/failure counts
    """
    request_id = getattr(request.state, 'request_id', 'unknown')
    lender_id = getattr(request.state, 'lender_id', None)
    
    if not lender_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Valid API key with lender_id required."
        )
    
    borrowers = bulk_request.borrowers
    
    if not borrowers:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No borrowers provided in bulk request"
        )
    
    if len(borrowers) > 1000:  # Limit bulk size
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bulk request too large. Maximum 1000 borrowers allowed."
        )
    
    logger.info(f"Processing bulk borrower creation: {len(borrowers)} items for lender {lender_id}")
    
    try:
        total_count = len(borrowers)
        success_count = 0
        failed_count = 0
        created_ids = []
        errors = []

        validated_payload = []

        # Validate and prepare payload
        for borrower in borrowers:
            borrower_data = borrower.model_dump(mode='json')
            borrower_data['lender_id'] = lender_id
            try:
                validated_data = validation_service.validate_and_convert_borrower_data(borrower_data)
                validated_payload.append(validated_data)
                success_count += 1
                created_ids.append(borrower.borrower_id)
            except Exception as e:
                failed_count += 1
                errors.append({
                    "borrower_id": borrower.borrower_id,
                    "error": str(e)
                })

        # Enqueue validated records to parquet queue if any succeeded
        if validated_payload:
            parquet_message_id = await parquet_queue_service.send_json_message(
                table_name="borrowers",
                lender_id=lender_id,
                payload=validated_payload,
                message_type="bulk"
            )
            logger.info(f"Bulk borrower data enqueued in parquet queue: {parquet_message_id}")

        # Determine response status
        if failed_count == 0:
            response_status = ResponseStatus.SUCCESS
            message = f"All {success_count} borrowers queued successfully"
        elif success_count == 0:
            response_status = ResponseStatus.ERROR
            message = f"All {failed_count} borrowers failed validation"
        else:
            response_status = ResponseStatus.PARTIAL
            message = f"{success_count} queued, {failed_count} failed validation"

        return BulkResponse(
            status=response_status,
            message=message,
            total_count=total_count,
            success_count=success_count,
            failed_count=failed_count,
            created_ids=created_ids,
            errors=errors
        )

    except Exception as e:
        logger.error(f"Bulk borrower creation failed: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Bulk borrower creation failed: {str(e)}"
        )
