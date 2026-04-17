from pydantic import BaseModel, Field, validator
from typing import Optional, Any, Dict, List, Union
from datetime import datetime, date
from enum import Enum
import re

class ResponseStatus(str, Enum):
    SUCCESS = "success"
    ERROR = "error"
    PARTIAL = "partial"

class APIResponse(BaseModel):
    """Standardized API response format"""
    status: ResponseStatus
    message: str
    data: Optional[Any] = None
    errors: Optional[List[str]] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    request_id: Optional[str] = None

class CreationResponse(BaseModel):
    """Response for creation endpoints"""
    status: ResponseStatus = ResponseStatus.SUCCESS
    message: str = "Resource created successfully"
    resource_id: str
    data: Optional[Any] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class BulkResponse(BaseModel):
    """Response for bulk operations"""
    status: ResponseStatus
    message: str
    total_count: int
    success_count: int
    failed_count: int
    created_ids: List[str] = []
    updated_ids: List[str] = []
    errors: List[Dict[str, Any]] = []
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class ErrorResponse(BaseModel):
    """Error response format"""
    status: ResponseStatus = ResponseStatus.ERROR
    message: str
    error_code: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class HealthResponse(BaseModel):
    """Health check response"""
    status: str = "ok"
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    version: str = "1.0.0"
    name: Optional[str] = None
    region: Optional[str] = None
    uptime_seconds: Optional[float] = None
    docs: Optional[str] = None
    redoc: Optional[str] = None
    services: Dict[str, Any] = {}

class SimpleCreationResponse(BaseModel):
    loan_id: str

# Validation utilities
def validate_iso_date(value: Union[str, date]) -> date:
    """Validate and parse ISO 8601 date format"""
    if isinstance(value, date):
        return value
    
    if isinstance(value, str):
        # Match YYYY-MM-DD format
        if re.match(r'^\d{4}-\d{2}-\d{2}$', value):
            try:
                return datetime.strptime(value, '%Y-%m-%d').date()
            except ValueError:
                raise ValueError(f"Invalid date format: {value}")
    
    raise ValueError(f"Date must be in YYYY-MM-DD format, got: {value}")

def validate_iso_datetime(value: Union[str, datetime]) -> datetime:
    """Validate and parse ISO 8601 datetime format"""
    if isinstance(value, datetime):
        return value
    
    if isinstance(value, str):
        # Try different ISO 8601 formats
        formats = [
            '%Y-%m-%dT%H:%M:%SZ',
            '%Y-%m-%dT%H:%M:%S.%fZ',
            '%Y-%m-%dT%H:%M:%S%z',
            '%Y-%m-%dT%H:%M:%S.%f%z'
        ]
        
        for fmt in formats:
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue
        
        raise ValueError(f"Invalid datetime format: {value}")
    
    raise ValueError(f"Datetime must be in ISO 8601 format, got: {value}")

class IdempotencyKey(BaseModel):
    """Model for idempotency tracking"""
    key: str
    lender_id: str
    entity_type: str
    entity_id: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    
class QueueMessage(BaseModel):
    """Model for SQS queue messages"""
    message_id: str
    lender_id: str
    operation_type: str  # create, update, bulk_create
    entity_type: str     # borrower, loan, payment, etc.
    data: Dict[str, Any]
    retry_count: int = 0
    max_retries: int = 3
    created_at: datetime = Field(default_factory=datetime.utcnow)
    scheduled_at: Optional[datetime] = None 