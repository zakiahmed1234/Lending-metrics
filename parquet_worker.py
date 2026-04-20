#!/usr/bin/env python3
"""
Standalone parquet queue worker script
"""

import asyncio
import os
import sys
import logging
from dotenv import load_dotenv

# Configure logging for better visibility
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)

# Set specific loggers to INFO level
logging.getLogger('app.services.parquet_queue_service').setLevel(logging.INFO)
logging.getLogger('botocore').setLevel(logging.WARNING)  # Reduce boto3 noise
logging.getLogger('urllib3').setLevel(logging.WARNING)   # Reduce HTTP noise

logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Add the app directory to Python path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'app'))

from app.services.parquet_queue_service import parquet_queue_service

async def main():
    """Main function to start the parquet worker"""
    
    logger.info("Starting Parquet Queue Worker...")
    logger.info("=" * 50)
    
    # Check configuration
    queue_url = os.getenv('PARQUET_SQS_QUEUE_URL')
    parquet_bucket = os.getenv('PARQUET_AWS_STORAGE_BUCKET', 'dev-waafir-parquet-storage')
    aws_region = os.getenv('AWS_REGION', 'us-east-1')
    aws_access_key = os.getenv('AWS_ACCESS_KEY_ID')
    
    logger.info(f"Configuration:")
    logger.info(f"  Queue URL: {queue_url}")
    logger.info(f"  Parquet Bucket: {parquet_bucket}")
    logger.info(f"  AWS Region: {aws_region}")
    logger.info(f"  AWS Access Key: {aws_access_key[:10]}...*** (if set)" if aws_access_key else "  AWS Access Key: NOT SET")
    logger.info("")
    
    if not queue_url:
        logger.error("ERROR: PARQUET_SQS_QUEUE_URL not configured")
        logger.error("Please set PARQUET_SQS_QUEUE_URL in your .env file")
        return
    
    if not parquet_bucket:
        logger.error("ERROR: PARQUET_AWS_STORAGE_BUCKET not configured")
        logger.error("Please set PARQUET_AWS_STORAGE_BUCKET in your .env file")
        return
    
    # In ECS, we use IAM roles instead of access keys
    # boto3 will automatically use the IAM role if credentials are not provided
    if not aws_access_key:
        logger.info("AWS_ACCESS_KEY_ID not set - will use IAM role credentials (ECS environment)")
    else:
        logger.info("AWS_ACCESS_KEY_ID is set - will use explicit credentials")
    
    logger.info("Worker configuration looks good!")
    logger.info("Press Ctrl+C to stop the worker")
    logger.info("=" * 50)
    
    try:
        # Start the worker
        await parquet_queue_service.start_worker()
    except KeyboardInterrupt:
        logger.info("\nWorker stopped by user")
    except Exception as e:
        logger.error(f"Worker error: {e}")

if __name__ == "__main__":
    asyncio.run(main())
