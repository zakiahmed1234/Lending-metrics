from fastapi import APIRouter, Depends, HTTPException, status, Query
import logging
import asyncio
from typing import Dict, Any
from app.auth import get_master_api_key
from app.services.s3_service import S3Service
from app.services.parquet_queue_service import parquet_queue_service
from app.writing.recursive_engine import BNPLJob
from app.writing.write_metrics_onto_s3 import BNPLAnalyticsJob

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/maintenance", tags=["Maintenance"])

@router.post("/clear-minio", status_code=200)
async def clear_minio_data(
    master_api_key: str = Depends(get_master_api_key)
):
    """
    Clear all data from both the raw CSV bucket and the Parquet data lake.
    
    **Security:**
    - Requires X-Master-API-Key header.
    """
    try:
        s3_service = S3Service()
        
        # Clear main CSV bucket
        raw_deleted = await s3_service.delete_all_objects()
        
        # Clear parquet bucket
        parquet_deleted = await parquet_queue_service.delete_all_objects()
        
        return {
            "message": "Data cleared successfully",
            "raw_objects_deleted": raw_deleted,
            "parquet_objects_deleted": parquet_deleted
        }
    except Exception as e:
        logger.error(f"Failed to clear MinIO data: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to clear MinIO data: {str(e)}"
        )

@router.post("/run-metrics/{lender_id}", status_code=200)
async def run_metrics_pipeline(
    lender_id: str,
    target_date: str = Query(None, description="Target date in YYYY-MM-DD format. Defaults to today."),
    master_api_key: str = Depends(get_master_api_key)
):
    """
    Run the full analytics pipeline for a specific lender.
    1. Runs DuckDB Recursive Engine to calculate loan states.
    2. Runs Trino Metrics Engine to generate financial reporting.
    
    **Security:**
    - Requires X-Master-API-Key header.
    """
    try:
        logger.info(f"Starting metrics pipeline for lender {lender_id} (target_date: {target_date})")
        
        # 1. Run DuckDB Recursive Engine
        def run_recursive_engine():
            job = BNPLJob(lender_id=lender_id, target_date=target_date)
            job.run_engine()
            job.export_to_athena()
            return True

        # Run synchronous DuckDB logic in a thread
        await asyncio.to_thread(run_recursive_engine)
        logger.info(f"DuckDB Recursive Engine completed for {lender_id}")
        
        # 2. Run Trino Metrics Engine
        def run_metrics_engine():
            analytics_job = BNPLAnalyticsJob(lender_id=lender_id, target_date=target_date)
            stats = analytics_job.execute_pipeline()
            return stats

        # Run synchronous Trino logic in a thread
        stats = await asyncio.to_thread(run_metrics_engine)
        logger.info(f"Trino Metrics Engine completed for {lender_id}")
        
        return {
            "message": "Metrics pipeline executed successfully",
            "lender_id": lender_id,
            "pipeline_stats": stats
        }
        
    except FileNotFoundError as e:
        logger.error(f"Metric SQL file missing: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Configuration error: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Failed to run metrics pipeline for {lender_id}: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Pipeline execution failed: {str(e)}"
        )
