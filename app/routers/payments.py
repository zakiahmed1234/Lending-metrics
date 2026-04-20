from fastapi import APIRouter, Depends, HTTPException, status, Request
import logging
from datetime import datetime

from app.schemas.payment import PaymentCreate, PaymentBulkCreate, PaymentCancellationResponse, PaymentCancellationCreate
from app.schemas.common import CreationResponse, BulkResponse, ResponseStatus
from app.auth import get_api_key
from app.services.validation_service import validation_service
from app.services.parquet_queue_service import parquet_queue_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/payments", tags=["Payments"])

@router.post("", response_model=CreationResponse, status_code=201)
async def create_payment(
    payment: PaymentCreate, 
    request: Request,
    api_key: str = Depends(get_api_key)
):
    """
    Create a single payment with async processing via parquet queue
    
    - **payment_id**: Unique payment identifier
    - **loan_id**: Associated loan identifier
    - **actual_payment_date**: When payment was actually made
    - **actual_total_amount**: Total amount paid
    - **actual_principal**: Principal portion
    - **actual_interest**: Interest portion
    - **actual_fees**: Fees portion
    - **actual_vat**: VAT portion
    - **penalty_amount**: Any penalties
    - **write_off_amount**: Any write-offs
    - **payment_notes**: Optional notes about the payment
    
    Returns the created payment ID and confirmation.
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
        payment_data = payment.model_dump(mode='json')
        payment_data['lender_id'] = lender_id
        
        # Validate and convert data before processing
        validated_data = validation_service.validate_and_convert_payment_data(payment_data)
        logger.info(f"Validated payment data: {validated_data}")
        
        # Enqueue in parquet queue for data processing
        parquet_message_id = await parquet_queue_service.send_json_message(
            table_name="payments",
            lender_id=lender_id,
            payload=validated_data,
            message_type="json"
        )
        
        logger.info(f"Payment data enqueued in parquet queue: {parquet_message_id}")
        return CreationResponse(
            message="Payment creation queued for processing",
            resource_id=payment.payment_id,
            data={"parquet_message_id": parquet_message_id}
        )
        
    except Exception as e:
        logger.error(f"Failed to create payment {payment.payment_id}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to create payment: {str(e)}"
        )

@router.post("/bulk", response_model=BulkResponse, status_code=201)
async def create_payments_bulk(
    bulk_request: PaymentBulkCreate,
    request: Request,
    api_key: str = Depends(get_api_key)
):
    """
    Create multiple payments in bulk via parquet queue
    
    - Accepts array of payment objects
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
    
    payments = bulk_request.payments
    
    # Prepare payment data with lender_id
    payment_data_list = []
    for payment in payments:
        payment_data = payment.model_dump(mode='json')
        payment_data['lender_id'] = lender_id
        payment_data_list.append(payment_data)
    
    if not payments:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No payments provided in bulk request"
        )
    
    if len(payments) > 1000:  # Limit bulk size
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bulk request too large. Maximum 1000 payments allowed."
        )
    
    logger.info(f"Processing bulk payment creation: {len(payments)} items")
    
    try:
        total_count = len(payments)
        success_count = 0
        failed_count = 0
        created_ids = []
        errors = []

        validated_payload = []

        # Validate and prepare payload
        for i, payment in enumerate(payments):
            payment_dict = payment_data_list[i]
            try:
                validated_payment = validation_service.validate_and_convert_payment_data(payment_dict)
                validated_payload.append(validated_payment)
                success_count += 1
                created_ids.append(payment.payment_id)
            except Exception as e:
                failed_count += 1
                errors.append({
                    "payment_id": payment.payment_id,
                    "error": str(e)
                })

        # Enqueue validated records to parquet queue if any succeeded
        if validated_payload:
            parquet_message_id = await parquet_queue_service.send_json_message(
                table_name="actual_payments",
                lender_id=lender_id,
                payload=validated_payload,
                message_type="bulk"
            )
            logger.info(f"Bulk payment data enqueued in parquet queue: {parquet_message_id}")

        # Determine response status
        if failed_count == 0:
            response_status = ResponseStatus.SUCCESS
            message = f"All {success_count} payments queued for processing"
        elif success_count == 0:
            response_status = ResponseStatus.ERROR
            message = f"All {failed_count} payments failed validation"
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
        logger.error(f"Bulk payment creation failed: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Bulk payment creation failed: {str(e)}"
        )

@router.post("/{payment_id}/cancel", response_model=PaymentCancellationResponse, status_code=200)
async def cancel_payment(
    payment_id: str,
    cancellation_data: PaymentCancellationCreate,
    request: Request,
    api_key: str = Depends(get_api_key)
):
    """
    Cancel a previously recorded payment using its payment_id and actual_payment_date.
    
    - **payment_id**: The ID of the payment to cancel
    - **cancellation_id**: Unique identifier for the cancellation event
    - **actual_payment_date**: Original payment date (ISO format)
    - **reason**: Reason for cancellation
    
    Returns the cancellation confirmation with status.
    """
    request_id = getattr(request.state, 'request_id', 'unknown')
    lender_id = getattr(request.state, 'lender_id', None)
    
    if not lender_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Valid API key with lender_id required."
        )
    
    try:
        # Create cancellation payload for parquet storage
        cancellation_payload = {
            "cancellation_id": cancellation_data.cancellation_id,
            "payment_id": payment_id,
            "lender_id": lender_id,
            "actual_payment_date": cancellation_data.actual_payment_date,
            "reason": cancellation_data.reason,
            "cancelled_at": datetime.utcnow().isoformat(),
            "request_id": request_id
        }
        
        # Enqueue in parquet queue for data processing
        parquet_message_id = await parquet_queue_service.send_json_message(
            table_name="payment_cancellations",
            lender_id=lender_id,
            payload=cancellation_payload,
            message_type="json"
        )
        
        logger.info(f"Payment cancellation data enqueued in parquet queue: {parquet_message_id}")
        
        return PaymentCancellationResponse(
            cancellation_id=cancellation_data.cancellation_id,
            payment_id=payment_id,
            status="Cancelled"
        )
        
    except Exception as e:
        logger.error(f"Payment cancellation failed: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Payment cancellation failed: {str(e)}"
        )

# Sync DB-backed payment creation removed; parquet queue is the single processing path