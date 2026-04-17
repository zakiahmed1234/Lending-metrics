from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from datetime import datetime
from uuid import UUID
from .enums import CsvTypeEnum, CsvStatusEnum

class CsvUploadCreate(BaseModel):
    lender_id: str
    csv_type: CsvTypeEnum
    s3_path: str

class CsvUploadResponse(BaseModel):
    id: UUID
    lender_id: str
    csv_type: CsvTypeEnum
    s3_path: str
    status: CsvStatusEnum
    failure_reason: Optional[str] = None
    records_loaded: int = 0
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

class CsvUploadStatusUpdate(BaseModel):
    status: CsvStatusEnum
    failure_reason: Optional[str] = None
    records_loaded: Optional[int] = None

class CsvUploadRequest(BaseModel):
    """Request model for CSV uploads with identifier validation"""
    lender_id: Optional[str] = None
    startup_id: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "lender_id": "LENDER123"
            }
        }

class CsvUploadListResponse(BaseModel):
    """Response model for listing CSV uploads"""
    total_uploads: int
    uploads: list[CsvUploadResponse]
    lender_filter: Optional[str] = None
    status_filter: Optional[str] = None

class PendingUploadsResponse(BaseModel):
    """Response model for pending uploads"""
    total_pending: int
    lender_filter: Optional[str] = None
    uploads: list[CsvUploadResponse]

# New schemas for CSV processing

class CsvProcessingRequest(BaseModel):
    """Request to process CSV uploads for a lender"""
    force_sync: bool = False  # Force synchronous processing
    upload_ids: Optional[List[str]] = None  # Process specific uploads only

    class Config:
        json_schema_extra = {
            "example": {
                "force_sync": False,
                "upload_ids": ["uuid1", "uuid2"]
            }
        }

class CsvProcessingResult(BaseModel):
    """Result of processing a single CSV upload"""
    upload_id: str
    csv_type: str
    status: str  # success, failed, queued
    record_count: int
    queue_message_id: Optional[str] = None
    error_message: Optional[str] = None

class CsvProcessingResponse(BaseModel):
    """Response from CSV processing operation"""
    status: str  # success, partial, error
    message: str
    lender_id: str
    processed_uploads: List[CsvProcessingResult]
    errors: List[str] = []
    total_records: int = 0
    queued_uploads: int = 0
    processing_time_seconds: Optional[float] = None

    class Config:
        json_schema_extra = {
            "example": {
                "status": "success",
                "message": "Processed 5 uploads successfully",
                "lender_id": "LENDER123",
                "processed_uploads": [
                    {
                        "upload_id": "uuid1",
                        "csv_type": "borrowers",
                        "status": "success",
                        "record_count": 1000
                    }
                ],
                "errors": [],
                "total_records": 5000,
                "queued_uploads": 1,
                "processing_time_seconds": 12.5
            }
        }

class SingleUploadProcessingRequest(BaseModel):
    """Request to process a single CSV upload"""
    upload_id: str
    force_sync: bool = False

class CsvProcessingStatusResponse(BaseModel):
    """Status of CSV processing for monitoring"""
    lender_id: str
    pending_uploads: int
    processing_uploads: int
    failed_uploads: int
    successful_uploads: int
    total_records_processed: int
    last_processed: Optional[datetime] = None 