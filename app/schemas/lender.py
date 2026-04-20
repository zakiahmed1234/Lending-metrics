from pydantic import BaseModel
from typing import Optional
from uuid import UUID
from .common import CreationResponse

class LenderCreate(BaseModel):
    startup_id: UUID
    lender_name: str
    country: str  # ISO 3166-1
    status: str = "Active"

class LenderResponse(BaseModel):
    lender_id: str
    startup_id: UUID
    lender_name: str
    country: str
    status: str

# Align lender creation response with API responses
LenderCreateResponse = CreationResponse