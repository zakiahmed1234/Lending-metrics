from pydantic import BaseModel, confloat
from typing import Optional, List
from datetime import date

class ScheduledRepaymentCreate(BaseModel):
    lender_id: Optional[str] = None
    loan_id: str
    scheduled_instalment_date: date
    scheduled_principal: confloat(ge=0)
    scheduled_interest: confloat(ge=0)
    scheduled_fees: Optional[confloat()] = None
    scheduled_vat: Optional[confloat()] = None

class ScheduledRepaymentResponse(BaseModel):
    lender_id: str
    loan_id: str
    scheduled_instalment_date: date
    scheduled_principal: float
    scheduled_interest: float
    scheduled_fees: Optional[float] = None
    scheduled_vat: Optional[float] = None

class ScheduledRepaymentBulkCreate(BaseModel):
    scheduled_repayments: List[ScheduledRepaymentCreate]

class ScheduledRepaymentBulkResponse(BaseModel):
    success_count: int
    failed_count: int
    created_repayments: List[ScheduledRepaymentResponse]
    errors: List[str] 