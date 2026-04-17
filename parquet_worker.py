#!/usr/bin/env python3
"""
High-Fidelity Demo Parquet Worker - Mirrored from production structure
"""

import asyncio
import os
import sys
import logging
from dotenv import load_dotenv

load_dotenv()

# Mirror production log configuration
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
)
logger = logging.getLogger(__name__)

# Add the app directory to Python path correctly for the mirrored structure
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.services.parquet_queue_service import parquet_queue_service

async def main():
    logger.info("Starting High-Fidelity Demo Parquet Queue Worker...")
    logger.info("=" * 60)
    logger.info("This worker is a structural mirror of your production parquet_worker.py.")
    logger.info("For this demo, SQS is bypassed; processing happens in-app synchronously.")
    logger.info("Press Ctrl+C to stop.")
    
    try:
        await parquet_queue_service.start_worker()
    except KeyboardInterrupt:
        logger.info("\nWorker stopped by user")
    except Exception as e:
        logger.error(f"Worker crashed: {e}")

if __name__ == "__main__":
    asyncio.run(main())
