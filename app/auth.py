from fastapi import HTTPException, status, Depends, Request
from fastapi.security.api_key import APIKeyHeader
from typing import Optional
import os
import logging
from dotenv import load_dotenv

# Import the mirrored service
from .services.api_key_service import api_key_service

load_dotenv()

logger = logging.getLogger(__name__)

API_KEY_NAME = "X-API-Key"
MASTER_API_KEY_NAME = "X-Master-API-Key"
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)
master_api_key_header = APIKeyHeader(name=MASTER_API_KEY_NAME, auto_error=False)

async def get_dual_authentication(
    api_key: Optional[str] = Depends(api_key_header),
    master_api_key: Optional[str] = Depends(master_api_key_header)
) -> str:
    if not api_key or not master_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Both X-API-Key and X-Master-API-Key headers required."
        )
    
    # 1. Validate Master Key (from env)
    env_master_key = os.getenv("MASTER_API_KEY", "master_demo_key")
    if master_api_key != env_master_key:
        raise HTTPException(status_code=401, detail="Invalid Master API Key")
    
    # 2. Validate Lender Key (using production decryption logic)
    try:
        lender_id = await api_key_service.validate_api_key(api_key)
        return lender_id
    except Exception as e:
        logger.error(f"Auth error: {e}")
        raise HTTPException(status_code=401, detail="Invalid Lender API Key")
