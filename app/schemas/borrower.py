from pydantic import BaseModel, Field, conint, confloat
from typing import Optional, List
from .enums import BorrowerTypeEnum, GenderEnum, EducationLevelEnum, CurrencyEnum

class BorrowerCreate(BaseModel):
    borrower_id: str
    borrower_type: BorrowerTypeEnum
    gender: GenderEnum
    age: Optional[conint(gt=0)] = None
    location_details: Optional[str] = None
    location_city: Optional[str] = None
    location_state_province: Optional[str] = None
    location_country: Optional[str] = None
    borrower_name: Optional[str] = None
    education_level: Optional[EducationLevelEnum] = None
    occupation: Optional[str] = None
    num_dependents: Optional[int] = None
    income_amount: Optional[confloat()] = None
    income_currency: Optional[CurrencyEnum] = None


class BorrowerResponse(BaseModel):
    lender_id: str
    borrower_id: str
    borrower_type: BorrowerTypeEnum
    gender: GenderEnum
    age: Optional[int] = None
    location_details: Optional[str] = None
    location_city: Optional[str] = None
    location_state_province: Optional[str] = None
    location_country: Optional[str] = None
    borrower_name: Optional[str] = None
    education_level: Optional[EducationLevelEnum] = None
    occupation: Optional[str] = None
    num_dependents: Optional[int] = None
    income_amount: Optional[float] = None
    income_currency: Optional[CurrencyEnum] = None

class BorrowerBulkCreate(BaseModel):
    borrowers: List[BorrowerCreate]

class BorrowerBulkResponse(BaseModel):
    success_count: int
    failed_count: int
    created_borrowers: List[BorrowerResponse]
    errors: List[str] 