from pydantic import BaseModel, confloat
from typing import Optional, List
from datetime import date
from .common import BulkResponse

class PaymentCreate(BaseModel):
    payment_id: str
    loan_id: str
    actual_payment_date: date
    actual_total_amount: Optional[confloat()] = None
    actual_principal: Optional[confloat()] = None
    actual_interest: Optional[confloat()] = None
    actual_fees: Optional[confloat()] = None
    actual_vat: Optional[confloat()] = None
    penalty_amount: Optional[confloat()] = None
    write_off_amount: Optional[confloat()] = None
    payment_notes: Optional[str] = None

class PaymentResponse(BaseModel):
    lender_id: str
    payment_id: str
    loan_id: str
    actual_payment_date: date
    actual_total_amount: Optional[float] = None
    actual_principal: Optional[float] = None
    actual_interest: Optional[float] = None
    actual_fees: Optional[float] = None
    actual_vat: Optional[float] = None
    penalty_amount: Optional[float] = None
    write_off_amount: Optional[float] = None
    payment_notes: Optional[str] = None

class PaymentBulkCreate(BaseModel):
    payments: List[PaymentCreate]

# Align payment bulk response with API responses
PaymentBulkResponse = BulkResponse

class PaymentCancellationCreate(BaseModel):
    cancellation_id: str
    actual_payment_date: str  # ISO format datetime string
    reason: str

class PaymentCancellationResponse(BaseModel):
    cancellation_id: str
    payment_id: str
    status: str 