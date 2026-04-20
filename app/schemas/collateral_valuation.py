from pydantic import BaseModel, confloat
from datetime import date
from .enums import CurrencyEnum

class CollateralValuationCreate(BaseModel):
    valuation_id: str
    collateral_id: str
    valuation_date: date
    collateral_value: confloat(ge=0)
    value_currency: CurrencyEnum

class CollateralValuationResponse(BaseModel):
    lender_id: str
    valuation_id: str
    collateral_id: str
    valuation_date: date
    collateral_value: float
    value_currency: CurrencyEnum 