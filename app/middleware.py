import time
import uuid
import logging
import traceback
from typing import Callable, Any
from fastapi import Request, Response, HTTPException, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from app.schemas.common import ErrorResponse, ResponseStatus
from app.services.api_key_service import api_key_service
import json

logger = logging.getLogger(__name__)

class ErrorHandlingMiddleware(BaseHTTPMiddleware):
    """Middleware for standardized error handling and response formatting"""
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Generate request ID for tracing
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        
        # Add request ID to response headers
        start_time = time.time()
        
        try:
            # Log incoming request
            logger.info(
                f"Request {request_id}: {request.method} {request.url.path} "
                f"from {request.client.host if request.client else 'unknown'}"
            )
            
            response = await call_next(request)
            
            # Log successful response
            process_time = time.time() - start_time
            logger.info(
                f"Request {request_id} completed in {process_time:.3f}s "
                f"with status {response.status_code}"
            )
            
            # Add standard headers
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Process-Time"] = f"{process_time:.3f}s"
            
            return response
            
        except HTTPException as e:
            # Handle FastAPI HTTP exceptions
            process_time = time.time() - start_time
            logger.warning(
                f"Request {request_id} failed with HTTPException: {e.status_code} - {e.detail}"
            )
            
            error_response = ErrorResponse(
                message=str(e.detail),
                error_code=f"HTTP_{e.status_code}",
                details={"status_code": e.status_code}
            )
            
            return JSONResponse(
                status_code=e.status_code,
                content=error_response.model_dump(mode='json'),
                headers={
                    "X-Request-ID": request_id,
                    "X-Process-Time": f"{process_time:.3f}s"
                }
            )
            
        except Exception as e:
            # Handle unexpected errors
            process_time = time.time() - start_time
            logger.error(
                f"Request {request_id} failed with unexpected error: {str(e)}\n"
                f"Traceback: {traceback.format_exc()}"
            )
            
            error_response = ErrorResponse(
                message="Internal server error",
                error_code="INTERNAL_SERVER_ERROR",
                details={
                    "error_type": type(e).__name__,
                    "request_id": request_id
                }
            )
            
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content=error_response.model_dump(mode='json'),
                headers={
                    "X-Request-ID": request_id,
                    "X-Process-Time": f"{process_time:.3f}s"
                }
            )

class ContentTypeMiddleware(BaseHTTPMiddleware):
    """Middleware to enforce JSON content type for POST/PUT/PATCH requests"""
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Check content type for data-modifying requests
        if request.method in ["POST", "PUT", "PATCH"]:
            content_type = request.headers.get("content-type", "")
            content_length = request.headers.get("content-length")
            
            # Skip content type check for health endpoint and file uploads
            if not request.url.path.startswith("/health") and "multipart" not in content_type:
                # Allow empty-body requests without enforcing JSON header
                if content_length in (None, "0"):
                    return await call_next(request)
                if not content_type.startswith("application/json"):
                    error_response = ErrorResponse(
                        message="Content-Type must be application/json",
                        error_code="INVALID_CONTENT_TYPE",
                        details={"received_content_type": content_type}
                    )
                    
                    return JSONResponse(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        content=error_response.model_dump(mode='json')
                    )
        
        return await call_next(request)

class ApiKeyAuthMiddleware(BaseHTTPMiddleware):
    """Middleware for API key authentication and lender_id context setting"""
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Skip authentication for health endpoint only
        # /lenders endpoint now has its own master API key authentication
        if request.url.path == "/health":
            return await call_next(request)
        
        # Get API key from header
        api_key = request.headers.get("X-API-Key")
        
        if api_key:
            try:
                # Validate API key and get lender_id
                lender_id = await api_key_service.validate_api_key(api_key)
                # Set lender_id in request context
                request.state.lender_id = lender_id
                logger.debug(f"Set lender_id in request context: {lender_id}")
            except ValueError:
                # Invalid API key - let the endpoint handle the error
                pass
            except Exception as e:
                logger.error(f"Error in API key authentication middleware: {str(e)}")
        
        response = await call_next(request)
        return response

class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Middleware for detailed request/response logging"""
    
    def __init__(self, app: Any, log_body: bool = False):
        super().__init__(app)
        self.log_body = log_body
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Log request details
        if self.log_body and request.method in ["POST", "PUT", "PATCH"]:
            try:
                body = await request.body()
                if body:
                    # Don't log sensitive data
                    if request.url.path.startswith("/auth") or "password" in str(body).lower():
                        logger.debug(f"Request body for {request.url.path}: [REDACTED]")
                    else:
                        logger.debug(f"Request body for {request.url.path}: {body.decode()[:1000]}")
            except Exception:
                pass
        
        response = await call_next(request)
        return response

def create_custom_http_exception_handler():
    """Create custom HTTP exception handler"""
    
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        request_id = getattr(request.state, 'request_id', str(uuid.uuid4()))
        
        # Map common HTTP exceptions to standardized responses
        error_messages = {
            400: "Bad Request - Invalid input data",
            401: "Unauthorized - Invalid or missing authentication",
            403: "Forbidden - Access denied",
            404: "Not Found - Resource does not exist",
            409: "Conflict - Resource already exists or constraint violation",
            422: "Unprocessable Entity - Validation error",
            429: "Too Many Requests - Rate limit exceeded",
            500: "Internal Server Error"
        }
        
        message = error_messages.get(exc.status_code, str(exc.detail))
        
        error_response = ErrorResponse(
            message=message,
            error_code=f"HTTP_{exc.status_code}",
            details={
                "original_detail": str(exc.detail),
                "status_code": exc.status_code,
                "request_id": request_id
            }
        )
        
        return JSONResponse(
            status_code=exc.status_code,
            content=error_response.model_dump(mode='json'),
            headers={"X-Request-ID": request_id}
        )
    
    return http_exception_handler

def create_validation_exception_handler():
    """Create custom validation exception handler for Pydantic validation errors"""
    
    async def validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, 'request_id', str(uuid.uuid4()))
        
        # Extract validation errors
        errors = []
        if hasattr(exc, 'errors'):
            for error in exc.errors():
                field = " -> ".join(str(loc) for loc in error['loc'])
                errors.append({
                    "field": field,
                    "message": error['msg'],
                    "type": error['type'],
                    "input": error.get('input')
                })
        
        error_response = ErrorResponse(
            message="Validation error - Check your input data",
            error_code="VALIDATION_ERROR",
            details={
                "validation_errors": errors,
                "request_id": request_id
            }
        )
        
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=error_response.model_dump(mode='json'),
            headers={"X-Request-ID": request_id}
        )
    
    return validation_exception_handler 