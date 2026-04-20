from fastapi import APIRouter, Depends, HTTPException, status, Request
import logging

from app.schemas.loan import LoanBulkCreate, LoanCreateWithScheduleAndCollateral, LoanAdjustmentRequest, LoanAdjustmentResponse
from app.schemas.common import CreationResponse, BulkResponse, ResponseStatus
from app.services.validation_service import validation_service
from app.auth import get_api_key
from app.services.parquet_queue_service import parquet_queue_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/loans", tags=["Loans"])

@router.post("", response_model=CreationResponse, status_code=201)
async def create_loan(
    loan_data: LoanCreateWithScheduleAndCollateral,
    request: Request,
    api_key: str = Depends(get_api_key)
):
    """
    Create a new loan with schedule and collateral via parquet queue
    
    Request includes:
    - Loan details
    - Scheduled repayment data array
    - Collateral items array
    
    Returns the created loan ID and parquet enqueue confirmation.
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
        loan_data_dict = loan_data.model_dump(mode='json')
        loan_data_dict['lender_id'] = lender_id
        
        # Validate and convert data before processing
        validated_data = validation_service.validate_and_convert_loan_data(loan_data_dict)
        # Ensure lender_id is present after validation (in case schema dropped it)
        validated_data['lender_id'] = lender_id
        # Ensure nested structures also carry lender_id
        for repayment in validated_data.get('scheduled_repayment_data', []) or []:
            if not repayment.get('lender_id'):
                repayment['lender_id'] = lender_id
        for collateral in validated_data.get('collateral', []) or []:
            if not collateral.get('lender_id'):
                collateral['lender_id'] = lender_id

        # Enqueue in parquet queue for data processing
        parquet_message_id = await parquet_queue_service.send_json_message(
            table_name="loans",
            lender_id=lender_id,
            payload=validated_data,
            message_type="json"
        )
        
        logger.info(f"Loan data enqueued in parquet queue: {parquet_message_id}")
        return CreationResponse(
            message="Loan creation queued for processing",
            resource_id=loan_data.loan_id,
            data={"parquet_message_id": parquet_message_id}
        )
        
    except Exception as e:
        logger.error(f"Failed to create comprehensive loan {loan_data.loan_id}: {str(e)}")
        
        # Handle specific error cases
        error_msg = str(e).lower()
        if "borrower" in error_msg and "does not exist" in error_msg:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Borrower not found: {str(e)}"
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Failed to create loan: {str(e)}"
            )

@router.post("/bulk", response_model=BulkResponse, status_code=201)
async def create_loans_bulk(
    bulk_request: LoanBulkCreate,
    request: Request,
    api_key: str = Depends(get_api_key)
):
    """
    Create multiple loans in bulk via parquet queue
    
    - Accepts array of loan objects
    - Validates each and enqueues valid ones to parquet
    - Returns detailed success/failure counts
    """
    request_id = getattr(request.state, 'request_id', 'unknown')
    lender_id = getattr(request.state, 'lender_id', None)
    
    if not lender_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Valid API key with lender_id required."
        )
    
    loans = bulk_request.loans
    
    if not loans:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No loans provided in bulk request"
        )
    
    if len(loans) > 1000:  # Limit bulk size
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bulk request too large. Maximum 1000 loans allowed."
        )
    
    logger.info(f"Processing bulk loan creation: {len(loans)} items for lender {lender_id}")
    
    try:
        total_count = len(loans)
        success_count = 0
        failed_count = 0
        created_ids = []
        errors = []

        validated_payload = []

        # Validate and prepare payload
        for loan in loans:
            loan_dict = loan.model_dump(mode='json')
            loan_dict['lender_id'] = lender_id
            try:
                validated_loan = validation_service.validate_and_convert_loan_data(loan_dict)
                # Ensure lender_id is present after validation
                validated_loan['lender_id'] = lender_id
                # Stamp lender_id into nested structures as well
                for repayment in validated_loan.get('scheduled_repayment_data', []) or []:
                    if not repayment.get('lender_id'):
                        repayment['lender_id'] = lender_id
                for collateral in validated_loan.get('collateral', []) or []:
                    if not collateral.get('lender_id'):
                        collateral['lender_id'] = lender_id
                validated_payload.append(validated_loan)
                success_count += 1
                created_ids.append(loan.loan_id)
            except Exception as e:
                failed_count += 1
                errors.append({
                    "loan_id": loan.loan_id,
                    "error": str(e)
                })

        # Enqueue validated records to parquet queue if any succeeded
        if validated_payload:
            parquet_message_id = await parquet_queue_service.send_json_message(
                table_name="loans",
                lender_id=lender_id,
                payload=validated_payload,
                message_type="bulk"
            )
            logger.info(f"Bulk loan data enqueued in parquet queue: {parquet_message_id}")

        # Determine response status
        if failed_count == 0:
            response_status = ResponseStatus.SUCCESS
            message = f"All {success_count} loans queued for processing"
        elif success_count == 0:
            response_status = ResponseStatus.ERROR
            message = f"All {failed_count} loans failed validation"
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
        logger.error(f"Bulk loan creation failed: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Bulk loan creation failed: {str(e)}"
        )

@router.post("/{loan_id}/adjust", response_model=LoanAdjustmentResponse, status_code=200)
async def adjust_loan(
    loan_id: str,
    adjustment_data: LoanAdjustmentRequest,
    request: Request,
    api_key: str = Depends(get_api_key)
):
    """
    Adjust an existing loan by updating specific fields and creating a new record with updated effective_date.
    
    This endpoint:
    1. Fetches the existing loan record from parquet via Athena
    2. Updates the specified fields in modified_fields
    3. Creates a new loan record with updated data and current effective_date
    4. Pushes the updated record to parquet (does not modify the original)
    
    - **loan_id**: The ID of the loan to adjust
    - **update_id**: Unique identifier for this adjustment
    - **effective_date**: When the adjustment takes effect
    - **modified_fields**: Fields to update (maturity_date, loan_amount, etc.)
    - **notes**: Optional notes about the adjustment
    
    Returns the adjustment confirmation with status.
    """
    request_id = getattr(request.state, 'request_id', 'unknown')
    lender_id = getattr(request.state, 'lender_id', None)
    
    if not lender_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Valid API key with lender_id required."
        )
    
    try:
        # Import the service here to avoid circular imports
        from app.services.loan_adjustment_service import loan_adjustment_service
        
        logger.info(f"Starting loan adjustment for {loan_id}")
        logger.info(f"Adjustment data: {adjustment_data.model_dump()}")
        
        # Convert adjustment data to dictionary
        adjustment_dict = adjustment_data.model_dump()
        
        # Extract modified fields and schedule
        modified_fields = adjustment_dict.get('modified_fields', {})
        modified_schedule = adjustment_dict.get('modified_schedule', [])
        
        # Remove None values from modified_fields
        modified_fields = {k: v for k, v in modified_fields.items() if v is not None}
        
        # Validate that at least one type of modification is provided
        if not modified_fields and not modified_schedule:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No modifications provided (neither modified_fields nor modified_schedule)"
            )
        
        # Perform the loan adjustment
        result = await loan_adjustment_service.adjust_loan(
            loan_id=loan_id,
            lender_id=lender_id,
            adjustment_data=adjustment_dict
        )

        print('exiting loan adjustment')
        print(result)
        
        if not result.get('success'):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND if "not found" in result.get('error', '').lower() else status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=result.get('error', 'Loan adjustment failed')
            )
        
        # Get the adjusted loan record and schedule modifications
        adjusted_loan = result.get('adjusted_loan', {})
        schedule_modifications = result.get('schedule_modifications', {})
        
        # Send the adjusted loan record to parquet queue (if there are loan field modifications)
        if adjusted_loan:
            from app.services.parquet_queue_service import parquet_queue_service
            
            parquet_message_id = await parquet_queue_service.send_json_message(
                table_name="loans",
                lender_id=lender_id,
                payload=adjusted_loan,
                message_type="loan_adjust"
            )
            
            logger.info(f"Adjusted loan data enqueued in parquet queue: {parquet_message_id}")
        
        # Send schedule modifications to parquet queue (if there are schedule modifications)
        if schedule_modifications:
            deleted_repayments = schedule_modifications.get('deleted_repayments', [])
            added_repayments = schedule_modifications.get('added_repayments', [])
            
            # Send deleted repayments (valid=false)
            for deleted_repayment in deleted_repayments:
                parquet_message_id = await parquet_queue_service.send_json_message(
                    table_name="scheduled_repayments",
                    lender_id=lender_id,
                    payload=deleted_repayment,
                    message_type="json"
                )
                logger.info(f"Deleted repayment enqueued in parquet queue: {parquet_message_id}")
            
            # Send added repayments (valid=true)
            for added_repayment in added_repayments:
                parquet_message_id = await parquet_queue_service.send_json_message(
                    table_name="scheduled_repayments",
                    lender_id=lender_id,
                    payload=added_repayment,
                    message_type="json"
                )
                logger.info(f"Added repayment enqueued in parquet queue: {parquet_message_id}")
        
        # Build response message
        message_parts = []
        if result.get('modified_fields'):
            message_parts.append(f"Modified fields: {', '.join(result.get('modified_fields', []))}")
        if schedule_modifications.get('deleted_repayments'):
            message_parts.append(f"Deleted {len(schedule_modifications['deleted_repayments'])} repayments")
        if schedule_modifications.get('added_repayments'):
            message_parts.append(f"Added {len(schedule_modifications['added_repayments'])} repayments")
        if schedule_modifications.get('errors'):
            message_parts.append(f"Schedule errors: {', '.join(schedule_modifications['errors'])}")
        
        response_message = "Loan adjusted successfully. " + "; ".join(message_parts) if message_parts else "Loan adjusted successfully."
        
        # Return success response
        return LoanAdjustmentResponse(
            update_id=adjustment_data.update_id,
            loan_id=loan_id,
            status="Adjusted" if result.get('success') else "Partially Adjusted",
            effective_date=adjusted_loan.get('effective_date', '') if adjusted_loan else '',
            message=response_message
        )
        
    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        logger.error(f"Loan adjustment failed: {str(e)}")
        logger.exception("Full error details:")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Loan adjustment failed: {str(e)}"
        )

# Removed synchronous DB-backed creation; parquet queue is the single processing path
