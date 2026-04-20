from fastapi import HTTPException, status, Depends, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.security.api_key import APIKeyHeader
from typing import Optional
import os
import logging
from dotenv import load_dotenv
from app.services.api_key_service import api_key_service

# Load environment variables
load_dotenv()

logger = logging.getLogger(__name__)

# API Key Authentication
API_KEY_NAME = "X-API-Key"
MASTER_API_KEY_NAME = "X-Master-API-Key"
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False, description="Lender API key")
master_api_key_header = APIKeyHeader(name=MASTER_API_KEY_NAME, auto_error=False, description="Master API key")

async def get_api_key(api_key: Optional[str] = Depends(api_key_header)) -> str:
    """
    Validate API key from header and return lender_id
    
    Args:
        api_key: API key from X-API-Key header
        
    Returns:
        Lender ID associated with the API key
        
    Raises:
        HTTPException: If API key is missing or invalid
    """
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required. Provide X-API-Key header.",
            headers={"WWW-Authenticate": "ApiKey"}
        )
    
    try:
        # Validate API key and get lender_id
        lender_id = await api_key_service.validate_api_key(api_key)
        logger.debug(f"Valid API key authenticated for lender: {lender_id}")
        return lender_id
    except ValueError as e:
        logger.warning(f"Invalid API key attempt: {api_key[:8] if api_key else 'None'}...")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "ApiKey"}
        )
    except Exception as e:
        logger.error(f"Error validating API key: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication service error"
        )

async def get_master_api_key(api_key: Optional[str] = Depends(master_api_key_header)) -> str:
    """
    Validate master API key for administrative operations like creating lenders
    
    Args:
        api_key: Master API key from X-Master-API-Key header
        
    Returns:
        The validated master API key
        
    Raises:
        HTTPException: If master API key is missing or invalid
    """
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Master API key required. Provide X-Master-API-Key header.",
            headers={"WWW-Authenticate": "ApiKey"}
        )
    
    # Get master API key from environment
    master_key = os.getenv("MASTER_API_KEY")
    if not master_key:
        logger.error("MASTER_API_KEY environment variable not set")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication service configuration error"
        )
    
    if api_key != master_key:
        logger.warning(f"Invalid master API key attempt: {api_key[:8] if api_key else 'None'}...")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid master API key",
            headers={"WWW-Authenticate": "ApiKey"}
        )
    
    logger.debug("Valid master API key authenticated")
    return api_key

async def get_dual_authentication(
    api_key: Optional[str] = Depends(api_key_header),
    master_api_key: Optional[str] = Depends(master_api_key_header)
) -> str:
    """
    Validate both lender API key and master API key
    
    Args:
        api_key: Lender API key from X-API-Key header
        master_api_key: Master API key from X-Master-API-Key header
        
    Returns:
        Lender ID extracted from the lender API key
        
    Raises:
        HTTPException: If either API key is missing or invalid
    """
    # Check if both keys are provided
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Lender API key required. Provide X-API-Key header.",
            headers={"WWW-Authenticate": "ApiKey"}
        )
    
    if not master_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Master API key required. Provide X-Master-API-Key header.",
            headers={"WWW-Authenticate": "ApiKey"}
        )
    
    # Validate master API key first
    env_master_key = os.getenv("MASTER_API_KEY")
    if not env_master_key:
        logger.error("MASTER_API_KEY environment variable not set")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication service configuration error"
        )
    
    if master_api_key != env_master_key:
        logger.warning(f"Invalid master API key attempt: {master_api_key[:8] if master_api_key else 'None'}...")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid master API key",
            headers={"WWW-Authenticate": "ApiKey"}
        )
    
    # Validate lender API key and extract lender_id
    try:
        lender_id = await api_key_service.validate_api_key(api_key)
        logger.debug(f"Dual authentication successful - Lender: {lender_id}")
        return lender_id
    except ValueError as e:
        logger.warning(f"Invalid lender API key attempt: {api_key[:8] if api_key else 'None'}...")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid lender API key",
            headers={"WWW-Authenticate": "ApiKey"}
        )
    except Exception as e:
        logger.error(f"Error validating lender API key: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication service error"
        )

async def get_api_key_with_master_support(api_key: Optional[str] = Depends(api_key_header)) -> str:
    """
    Validate API key (either regular lender API key or master API key)
    
    Args:
        api_key: API key from X-API-Key header
        
    Returns:
        Lender ID if regular API key, or "master" if master API key
        
    Raises:
        HTTPException: If API key is missing or invalid
    """
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required. Provide X-API-Key header.",
            headers={"WWW-Authenticate": "ApiKey"}
        )
    
    # Check if it's the master API key first
    master_key = os.getenv("MASTER_API_KEY")
    if master_key and api_key == master_key:
        logger.debug("Valid master API key authenticated")
        return "master"
    
    # If not master key, try regular API key validation
    try:
        lender_id = await api_key_service.validate_api_key(api_key)
        logger.debug(f"Valid API key authenticated for lender: {lender_id}")
        return lender_id
    except ValueError as e:
        logger.warning(f"Invalid API key attempt: {api_key[:8] if api_key else 'None'}...")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "ApiKey"}
        )
    except Exception as e:
        logger.error(f"Error validating API key: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication service error"
        )

def get_lender_id_from_request(request: Request) -> Optional[str]:
    """
    Extract lender ID from request context.
    
    Args:
        request: FastAPI request object
        
    Returns:
        Lender ID if available, None otherwise
    """
    return getattr(request.state, 'lender_id', None) 