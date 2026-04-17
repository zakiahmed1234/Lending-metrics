import boto3
import asyncio
import os
import io
import logging
from typing import Optional, Dict, Any
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

class S3Service:
    def __init__(self):
        self.bucket_name = os.getenv("BUCKET_NAME", "zakis-parquet-storage")
        self.s3_endpoint = os.getenv("S3_ENDPOINT", "http://localhost:9000")
        self.s3_client = boto3.client(
            "s3",
            endpoint_url=self.s3_endpoint,
            aws_access_key_id=os.getenv("S3_ACCESS_KEY", "admin"),
            aws_secret_access_key=os.getenv("S3_SECRET_KEY", "password123"),
            region_name="us-east-1"
        )
    
    async def upload_file_with_key(self, local_file_path: str, s3_key: str, metadata: Optional[Dict[str, Any]] = None) -> str:
        extra_args = {'ContentType': 'text/csv'}
        if metadata:
            extra_args['Metadata'] = {k: str(v) for k, v in metadata.items()}
            
        with open(local_file_path, 'rb') as f:
            self.s3_client.upload_fileobj(f, self.bucket_name, s3_key, ExtraArgs=extra_args)
        
        logger.info(f"Mirrored S3 upload to local MinIO: {s3_key}")
        return s3_key

# Mirroring the exact production class structure
    async def upload_csv_file(self, local_file_path: str, startup_id: str, table_name: str, metadata: Optional[Dict[str, Any]] = None) -> str:
        s3_key = f"startup-{startup_id}/historical_data/{table_name}.csv"
        return await self.upload_file_with_key(local_file_path, s3_key, metadata)
