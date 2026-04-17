from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from .enums import CollateralTypeEnum

class CollateralCreate(BaseModel):
    lender_id: Optional[str] = None
    collateral_id: str
    loan_id: str
    collateral_type: CollateralTypeEnum
    additional_info: Optional[str] = None

class CollateralResponse(BaseModel):
    lender_id: str
    collateral_id: str
    loan_id: str
    collateral_type: CollateralTypeEnum
    additional_info: Optional[Dict[str, Any]] = None

class CollateralBulkCreate(BaseModel):
    collaterals: List[CollateralCreate]

class CollateralBulkResponse(BaseModel):
    success_count: int
    failed_count: int
    created_collaterals: List[CollateralResponse]
    errors: List[str] 