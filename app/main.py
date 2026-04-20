from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.security import APIKeyHeader
from fastapi.openapi.utils import get_openapi
from fastapi.middleware.cors import CORSMiddleware
import os
import logging
from dotenv import load_dotenv
from datetime import datetime
from app.routers import (
    borrowers, 
    lenders, 
    loans, 
    payments,
    csv_uploads,
    maintenance
)
from app.middleware import (
    ErrorHandlingMiddleware, 
    ContentTypeMiddleware, 
    RequestLoggingMiddleware,
    ApiKeyAuthMiddleware,
    create_custom_http_exception_handler,
    create_validation_exception_handler
)
from app.schemas.common import HealthResponse
import boto3

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

app = FastAPI(
    title="Demo Data Monitoring & Analysis API",
    description="FastAPI application for financial data monitoring and analysis with SQS queue processing. Regular endpoints require lender API key authentication, while administrative endpoints (like creating lenders) require master API key authentication via X-Master-API-Key header. CSV endpoints require both X-API-Key and X-Master-API-Key headers.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # For demo purposes, allow all. In production, restrict this.
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    
    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    
    # Add security schemes for both API keys to show in Swagger UI
    openapi_schema["components"]["securitySchemes"] = {
        "MasterApiKey": {
            "type": "apiKey",
            "in": "header",
            "name": "X-Master-API-Key", 
            "description": "Master API key for administrative operations"
        },
        "LenderApiKey": {
            "type": "apiKey",
            "in": "header", 
            "name": "X-API-Key",
            "description": "Lender API key for authentication"
        }
    }
    
    # Apply security requirements to specific endpoints
    for path, path_item in openapi_schema["paths"].items():
        for method, operation in path_item.items():
            if method.lower() in ["get", "post", "put", "delete", "patch"]:
                # Lenders endpoints use MasterApiKey only
                if path.startswith("/lenders"):
                    operation["security"] = [{"MasterApiKey": []}]
                # CSV upload endpoints use both keys
                elif path.startswith("/csv-uploads"):
                    operation["security"] = [{"LenderApiKey": [], "MasterApiKey": []}]
                # Maintenance endpoints use MasterApiKey only
                elif path.startswith("/maintenance"):
                    operation["security"] = [{"MasterApiKey": []}]
                # Other endpoints use LenderApiKey only
                elif path not in ["/health", "/docs", "/redoc", "/openapi.json"]:
                    operation["security"] = [{"LenderApiKey": []}]
    
    app.openapi_schema = openapi_schema
    return app.openapi_schema

app.openapi = custom_openapi

# Add middleware (order matters - first added is executed last)
app.add_middleware(ErrorHandlingMiddleware)
app.add_middleware(ContentTypeMiddleware)
app.add_middleware(ApiKeyAuthMiddleware)
app.add_middleware(RequestLoggingMiddleware, log_body=False)  # Set to True for debugging

# Add custom exception handlers
app.add_exception_handler(HTTPException, create_custom_http_exception_handler())
app.add_exception_handler(RequestValidationError, create_validation_exception_handler())

@app.on_event("startup")
async def startup():
    """Application startup event (DB-less)"""
    logging.info("Demo Data Monitoring & Analysis API started successfully (DB-less mode)")
    # Record start time for uptime reporting
    try:
        app.state.started_at_utc = datetime.utcnow()
    except Exception:
        pass

@app.on_event("shutdown")
async def shutdown():
    """Application shutdown event (DB-less)"""
    logging.info("Demo Data Monitoring & Analysis API shutdown complete")

@app.get("/", include_in_schema=False)
async def root():
    """Landing info for the API (unauthenticated)."""
    # SECURITY: Port number removed from response - internal implementation detail
    return {
        "name": app.title,
        "version": app.version,
        "description": "API is running. See docs for available endpoints.",
        "docs": "/docs",
        "redoc": "/redoc",
        "parquet_queue_configured": bool(os.getenv("PARQUET_SQS_QUEUE_URL")),
        "parquet_bucket": os.getenv("PARQUET_AWS_STORAGE_BUCKET", ""),
    }

@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    """Health check endpoint with service status (no authentication required)"""
    services = {}

    # Base config flags
    parquet_bucket = os.getenv("PARQUET_AWS_STORAGE_BUCKET", "")
    parquet_queue_url = os.getenv("PARQUET_SQS_QUEUE_URL", "")
    aws_region = os.getenv("AWS_REGION", "")
    aws_endpoint_url = os.getenv("AWS_ENDPOINT_URL")  # optional (LocalStack)
    parquet_aws_endpoint_url = os.getenv("PARQUET_AWS_ENDPOINT_URL")  # optional (LocalStack)

    # Check parquet SQS (configured + lightweight attribute read)
    sqs_status = {"configured": bool(parquet_queue_url)}
    if parquet_queue_url:
        try:
            client_cfg = {"region_name": aws_region} if aws_region else {}
            if parquet_aws_endpoint_url:
                client_cfg["endpoint_url"] = parquet_aws_endpoint_url
            sqs = boto3.client("sqs", **client_cfg)
            attrs = sqs.get_queue_attributes(
                QueueUrl=parquet_queue_url,
                AttributeNames=["ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"]
            )
            sqs_status.update({
                "status": "ok",
                "approx_messages": int(attrs["Attributes"].get("ApproximateNumberOfMessages", 0)),
                "approx_inflight": int(attrs["Attributes"].get("ApproximateNumberOfMessagesNotVisible", 0)),
            })
        except Exception as e:
            sqs_status.update({"status": "error", "error": str(e)})
    else:
        sqs_status.update({"status": "not_configured"})
    services["parquet_queue"] = sqs_status

    # Check S3 bucket access (head_bucket)
    s3_status = {"bucket": parquet_bucket, "configured": bool(parquet_bucket)}
    if parquet_bucket:
        try:
            client_cfg = {"region_name": aws_region} if aws_region else {}
            if aws_endpoint_url:
                client_cfg["endpoint_url"] = aws_endpoint_url
            s3 = boto3.client("s3", **client_cfg)
            s3.head_bucket(Bucket=parquet_bucket)
            s3_status.update({"status": "ok"})
        except Exception as e:
            s3_status.update({"status": "error", "error": str(e)})
    else:
        s3_status.update({"status": "not_configured"})
    services["parquet_storage"] = s3_status

    # Uptime and version
    uptime_seconds = None
    try:
        started = getattr(app.state, "started_at_utc", None)
        if started:
            uptime_seconds = (datetime.utcnow() - started).total_seconds()
    except Exception:
        pass

    return HealthResponse(
        status="ok",
        version=app.version,
        name=app.title,
        region=aws_region,
        uptime_seconds=uptime_seconds,
        docs="/docs",
        redoc="/redoc",
        services=services
    )

# Include all routers
app.include_router(borrowers.router)
app.include_router(lenders.router)
app.include_router(loans.router)
app.include_router(payments.router)
app.include_router(csv_uploads.router)
app.include_router(maintenance.router)
 