from pydantic import BaseModel, Field, confloat, conint, field_validator
from typing import Optional, Union, List, Dict, Any
from datetime import date, datetime
from .enums import ProductTypeEnum, CurrencyEnum, RepaymentProfileEnum, LoanStatusEnum, LoanGradeEnum, LoanUseEnum
from .scheduled_repayment import ScheduledRepaymentCreate
from .collateral import CollateralCreate
from .common import BulkResponse

class LoanCreate(BaseModel):
    lender_id: str
    loan_id: str
    borrower_id: str
    product_type: ProductTypeEnum
    origination_date: date
    loan_amount: confloat(gt=0)
    maturity_date: date
    interest_rate: confloat(ge=0)
    currency: CurrencyEnum
    originator_id: Optional[str] = None
    origination_fee_amount: Optional[confloat()] = None
    repayment_profile: RepaymentProfileEnum
    loan_status: LoanStatusEnum
    predecessor_loan_id: Optional[str] = None
    loan_grade: Optional[LoanGradeEnum] = None
    credit_bureau_score: Optional[Union[int, str]] = None
    internal_score: Optional[Union[int, str]] = None
    loan_use: LoanUseEnum
    total_loan_write_off_amount: Optional[confloat()] = None

# New comprehensive loan creation schema that includes scheduled repayments and collateral
class LoanCreateWithScheduleAndCollateral(BaseModel):
    loan_id: str
    borrower_id: str
    product_type: ProductTypeEnum
    origination_date: datetime
    loan_amount: confloat(gt=0)
    maturity_date: date
    interest_rate: confloat(ge=0)
    currency: CurrencyEnum
    originator_id: Optional[str] = None
    origination_fee_amount: Optional[confloat()] = None
    repayment_profile: RepaymentProfileEnum
    loan_status: LoanStatusEnum
    predecessor_loan_id: Optional[str] = None
    loan_grade: Optional[LoanGradeEnum] = None
    credit_bureau_score: Optional[Union[int, str]] = None
    internal_score: Optional[Union[int, str]] = None
    loan_use: LoanUseEnum
    scheduled_repayment_data: List[ScheduledRepaymentCreate]
    collateral: List[CollateralCreate]
    lender_id: Optional[str] = None  # Added to support the service method

class LoanStatusUpdate(BaseModel):
    loan_status: LoanStatusEnum

class LoanStatusUpdateRequest(BaseModel):
    """Schema for updating loan status with adjustments like write-offs"""
    effective_date: date = Field(..., description="Date the status change or write-off occurred")
    new_loan_status: LoanStatusEnum = Field(..., description="The new status from the allowed enum values")
    total_write_off_amount: Optional[confloat(ge=0)] = Field(None, description="Required if new_loan_status is 'WrittenOff', otherwise optional")
    currency: Optional[CurrencyEnum] = Field(None, description="Required if total_write_off_amount is provided")
    notes: Optional[str] = Field(None, max_length=1000, description="Optional field for context")

    @field_validator('currency')
    @classmethod
    def validate_currency_with_amount(cls, v, values):
        """Validate currency is provided when write-off amount is present"""
        if hasattr(values, 'data') and 'total_write_off_amount' in values.data:
            total_write_off_amount = values.data['total_write_off_amount']
            if total_write_off_amount is not None and v is None:
                raise ValueError("currency is required when total_write_off_amount is provided")
        return v

    @field_validator('total_write_off_amount')
    @classmethod
    def validate_write_off_amount_for_status(cls, v, values):
        """Validate write-off amount is required for WrittenOff status"""
        if hasattr(values, 'data') and 'new_loan_status' in values.data:
            new_loan_status = values.data['new_loan_status']
            if new_loan_status == LoanStatusEnum.WRITTEN_OFF and v is None:
                raise ValueError("total_write_off_amount is required when new_loan_status is 'WrittenOff'")
        return v

    def model_validate_write_off_requirements(self):
        """Validate write-off amount and currency requirements"""
        if self.new_loan_status == LoanStatusEnum.WRITTEN_OFF:
            if self.total_write_off_amount is None:
                raise ValueError("total_write_off_amount is required when new_loan_status is 'WrittenOff'")
            if self.currency is None:
                raise ValueError("currency is required when total_write_off_amount is provided")
        elif self.total_write_off_amount is not None and self.currency is None:
            raise ValueError("currency is required when total_write_off_amount is provided")
        return self

class LoanStatusUpdateResponse(BaseModel):
    loan_id: str
    status: str
    message: str

class LoanResponse(BaseModel):
    lender_id: str
    loan_id: str
    borrower_id: str
    product_type: ProductTypeEnum
    origination_date: date
    loan_amount: float
    maturity_date: date
    interest_rate: float
    currency: CurrencyEnum
    originator_id: Optional[str] = None
    origination_fee_amount: Optional[float] = None
    repayment_profile: RepaymentProfileEnum
    loan_status: LoanStatusEnum
    predecessor_loan_id: Optional[str] = None
    loan_grade: Optional[LoanGradeEnum] = None
    credit_bureau_score: Optional[Union[int, str]] = None
    internal_score: Optional[Union[int, str]] = None
    loan_use: LoanUseEnum
    total_loan_write_off_amount: Optional[float] = None

class LoanBulkCreate(BaseModel):
    loans: List[LoanCreateWithScheduleAndCollateral]

# Align loan bulk response with API responses
LoanBulkResponse = BulkResponse

class LoanBulkStatusUpdate(BaseModel):
    loan_updates: List[dict]  # List of {loan_id: str, status: LoanStatusEnum}

class LoanBulkStatusResponse(BaseModel):
    success_count: int
    failed_count: int
    updated_loans: List[dict]
    errors: List[str]

class LoanAdjustmentModifiedFields(BaseModel):
    maturity_date: Optional[str] = None
    interest_rate: Optional[float] = None
    loan_amount: Optional[float] = None
    loan_status: Optional[str] = None
    loan_grade: Optional[str] = None
    loan_purpose: Optional[str] = None
    origination_fee_amount: Optional[float] = None
    repayment_profile: Optional[str] = None
    credit_bureau_score: Optional[int] = None
    internal_score: Optional[float] = None
    total_loan_write_off_amount: Optional[int] = None

class ModifiedSchedule(BaseModel):
    action: str
    scheduled_instalment_date: str  # ISO date string (YYYY-MM-DD)
    scheduled_principal: Optional[float] = None
    scheduled_interest: Optional[float] = None
    scheduled_fees: Optional[float] = None
    scheduled_vat: Optional[float] = None

class LoanAdjustmentRequest(BaseModel):
    update_id: str
    effective_date: str  # ISO format datetime string
    new_loan_status: Optional[str] = None
    restructured: Optional[bool] = None
    restructure_reason: Optional[str] = None
    modified_fields: Optional[LoanAdjustmentModifiedFields] = None
    modified_schedule: Optional[List[ModifiedSchedule]] = None  # Will be handled later
    notes: Optional[str] = None
    

class LoanAdjustmentResponse(BaseModel):
    update_id: str
    loan_id: str
    status: str
    effective_date: str
    message: str 