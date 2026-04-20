import aioboto3
import asyncio
import os
from typing import Optional, Dict, Any
from pathlib import Path
import logging
from dotenv import load_dotenv
from botocore.exceptions import ClientError
from botocore.config import Config

# Load environment variables
load_dotenv()

logger = logging.getLogger(__name__)

class S3Service:
    """Service for uploading CSV files to S3 with organized directory structure"""
    
    def __init__(self):
        self.aws_access_key_id = os.getenv('AWS_S3_ACCESS_KEY_ID')
        self.aws_secret_access_key = os.getenv('AWS_S3_SECRET_ACCESS_KEY')
        self.aws_region = os.getenv('AWS_S3_REGION_NAME')
        self.bucket_name = os.getenv('AWS_STORAGE_BUCKET_NAME')
        self.endpoint_url = os.getenv('AWS_ENDPOINT_URL')
        self.use_s3 = os.getenv('USE_S3', 'False').lower() == 'true'
        self.file_overwrite = os.getenv('AWS_S3_FILE_OVERWRITE', 'False').lower() == 'true'
        self.default_acl = os.getenv('AWS_DEFAULT_ACL', 'private')
        self.verify_ssl = os.getenv('AWS_S3_VERIFY', 'True').lower() == 'true'
        self.signature_version = os.getenv('AWS_S3_SIGNATURE_VERSION', 's3v4')

        # Only require bucket_name when S3 is enabled
        # Credentials are optional - will use IAM role if not provided (for ECS environment)
        if self.use_s3 and not self.bucket_name:
            raise ValueError("Missing required AWS/S3 configuration. Please set AWS_STORAGE_BUCKET_NAME environment variable.")

        # Log credential status
        creds_status = "explicit credentials" if (self.aws_access_key_id and self.aws_secret_access_key) else "IAM role"
        logger.info(f"S3 Service initialized - USE_S3: {self.use_s3}, Bucket: {self.bucket_name}, Region: {self.aws_region}, Endpoint: {self.endpoint_url}, Auth: {creds_status}")

    def is_s3_enabled(self) -> bool:
        """Check if S3 is enabled via environment variable"""
        return self.use_s3

    def _get_s3_session(self) -> aioboto3.Session:
        """
        Get configured aioboto3 Session
        Uses IAM role credentials if AWS_ACCESS_KEY_ID is not set (ECS environment)
        """
        session_kwargs = {
            'region_name': self.aws_region
        }
        # Only provide credentials if they are set (for local dev)
        # In ECS, aioboto3 will automatically use the IAM role
        if self.aws_access_key_id and self.aws_secret_access_key:
            session_kwargs['aws_access_key_id'] = self.aws_access_key_id
            session_kwargs['aws_secret_access_key'] = self.aws_secret_access_key

        return aioboto3.Session(**session_kwargs)

    def _get_s3_client_config(self) -> Optional[Config]:
        """
        Get boto3 Config with signature version if specified
        """
        if self.signature_version:
            return Config(signature_version=self.signature_version)
        return None

    async def file_exists(self, s3_key: str) -> bool:
        """Check if a file exists in S3"""
        if not self.use_s3:
            return False

        session = self._get_s3_session()
        config = self._get_s3_client_config()
        client_kwargs = {
            'verify': self.verify_ssl,
            'endpoint_url': self.endpoint_url
        }
        if config:
            client_kwargs['config'] = config

        try:
            async with session.client('s3', **client_kwargs) as s3_client:
                await s3_client.head_object(Bucket=self.bucket_name, Key=s3_key)
                return True
        except Exception:
            return False

    async def upload_csv_file(
        self, 
        local_file_path: str, 
        startup_id: str, 
        table_name: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Upload a CSV file to S3 with the directory structure: startup-{startup_id}/historical_data/{table_name}.csv

        Args:
            local_file_path: Path to the local CSV file
            startup_id: Startup ID for directory structure (from lenders table)
            table_name: Name of the table (used for filename)
            metadata: Optional metadata to attach to the S3 object

        Returns:
            S3 object key (path) of the uploaded file
        """
        if not self.use_s3:
            logger.warning("S3 is disabled. File upload skipped.")
            return f"startup-{startup_id}/historical_data/{table_name}.csv"

        # Construct the S3 key with the required directory structure
        s3_key = f"startup-{startup_id}/historical_data/{table_name}.csv"

        # Check if file exists and overwrite is disabled
        if not self.file_overwrite and await self.file_exists(s3_key):
            logger.warning(f"File {s3_key} already exists and overwrite is disabled")
            raise ValueError(f"File {s3_key} already exists and AWS_S3_FILE_OVERWRITE is False")

        session = self._get_s3_session()
        config = self._get_s3_client_config()
        client_kwargs = {
            'verify': self.verify_ssl,
            'endpoint_url': self.endpoint_url
        }
        if config:
            client_kwargs['config'] = config

        try:
            async with session.client('s3', **client_kwargs) as s3_client:
                # Prepare extra arguments for upload
                extra_args = {
                    'ContentType': 'text/csv'
                }

                # S3 usually requires ACL, but MinIO might not if it's a private bucket or uses different IAM
                if self.default_acl:
                    extra_args['ACL'] = self.default_acl

                # Add metadata if provided
                if metadata:
                    extra_args['Metadata'] = {k: str(v) for k, v in metadata.items()}

                # Upload the file
                with open(local_file_path, 'rb') as file_obj:
                    await s3_client.upload_fileobj(
                        file_obj,
                        self.bucket_name,
                        s3_key,
                        ExtraArgs=extra_args
                    )

                logger.info(f"Successfully uploaded {local_file_path} to s3://{self.bucket_name}/{s3_key}")
                return s3_key

        except Exception as e:
            logger.error(f"Failed to upload {local_file_path} to S3: {str(e)}")
            raise

    async def upload_multiple_csv_files(
        self,
        file_mappings: Dict[str, str],  # {table_name: local_file_path}
        startup_id: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Dict[str, str]:
        """
        Upload multiple CSV files to S3 concurrently

        Args:
            file_mappings: Dictionary mapping table names to local file paths
            startup_id: Startup ID for directory structure (from lenders table)
            metadata: Optional metadata to attach to all S3 objects

        Returns:
            Dictionary mapping table names to S3 keys
        """
        if not self.use_s3:
            logger.warning("S3 is disabled. Multiple file upload skipped.")
            return {table_name: f"startup-{startup_id}/historical_data/{table_name}.csv" 
                    for table_name in file_mappings.keys()}

        upload_tasks = []

        for table_name, local_file_path in file_mappings.items():
            task = self.upload_csv_file(
                local_file_path=local_file_path,
                startup_id=startup_id,
                table_name=table_name,
                metadata=metadata
            )
            upload_tasks.append((table_name, task))

        results = {}
        upload_results = await asyncio.gather(*[task for _, task in upload_tasks], return_exceptions=True)

        for (table_name, _), result in zip(upload_tasks, upload_results):
            if isinstance(result, Exception):
                logger.error(f"Failed to upload {table_name}: {str(result)}")
                raise result
            else:
                results[table_name] = result

        return results

    async def upload_file_with_key(
        self,
        local_file_path: str,
        s3_key: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Upload a local file to S3 using the provided S3 key.
        """
        if not self.use_s3:
            logger.warning("S3 is disabled. File upload skipped.")
            return s3_key

        session = self._get_s3_session()
        config = self._get_s3_client_config()
        client_kwargs = {
            'verify': self.verify_ssl,
            'endpoint_url': self.endpoint_url
        }
        if config:
            client_kwargs['config'] = config

        try:
            async with session.client('s3', **client_kwargs) as s3_client:
                extra_args = {
                    'ContentType': 'text/csv'
                }
                if self.default_acl:
                    extra_args['ACL'] = self.default_acl

                if metadata:
                    extra_args['Metadata'] = {k: str(v) for k, v in metadata.items()}
                with open(local_file_path, 'rb') as file_obj:
                    await s3_client.upload_fileobj(
                        file_obj,
                        self.bucket_name,
                        s3_key,
                        ExtraArgs=extra_args
                    )
                logger.info(f"Successfully uploaded {local_file_path} to s3://{self.bucket_name}/{s3_key}")
                return s3_key
        except Exception as e:
            logger.error(f"Failed to upload {local_file_path} to S3 with key {s3_key}: {str(e)}")
            raise

    async def check_bucket_exists(self) -> bool:
        """Check if the configured S3 bucket exists and is accessible"""
        if not self.use_s3:
            logger.warning("S3 is disabled. Bucket check skipped.")
            return False

        session = self._get_s3_session()
        config = self._get_s3_client_config()
        client_kwargs = {
            'verify': self.verify_ssl,
            'endpoint_url': self.endpoint_url
        }
        if config:
            client_kwargs['config'] = config

        try:
            async with session.client('s3', **client_kwargs) as s3_client:
                await s3_client.head_bucket(Bucket=self.bucket_name)
                return True
        except Exception as e:
            logger.error(f"Bucket {self.bucket_name} is not accessible: {str(e)}")
            return False

    def get_s3_url(self, s3_key: str) -> str:
        """Get the full S3 URL for a given key"""
        return f"s3://{self.bucket_name}/{s3_key}"

    async def download_file_content(self, s3_key: str) -> str:
        """
        Download file content from S3 as string

        Args:
            s3_key: S3 key of the file to download

        Returns:
            File content as string

        Raises:
            Exception: If download fails or S3 is disabled
        """
        if not self.use_s3:
            raise ValueError("S3 is disabled. Cannot download file content.")

        session = self._get_s3_session()
        config = self._get_s3_client_config()
        client_kwargs = {
            'verify': self.verify_ssl,
            'endpoint_url': self.endpoint_url
        }
        if config:
            client_kwargs['config'] = config

        try:
            async with session.client('s3', **client_kwargs) as s3_client:
                logger.info(f"Downloading file content from s3://{self.bucket_name}/{s3_key}")

                response = await s3_client.get_object(
                    Bucket=self.bucket_name,
                    Key=s3_key
                )

                # Read the content
                content_bytes = await response['Body'].read()
                content_str = content_bytes.decode('utf-8')

                logger.info(f"Successfully downloaded {len(content_str)} characters from {s3_key}")
                return content_str

        except Exception as e:
            logger.error(f"Failed to download file from S3: {str(e)}")
            raise ValueError(f"Failed to download file from S3: {str(e)}")

    async def download_file_to_path(self, s3_key: str, local_path: str) -> str:
        """
        Download file from S3 to local path

        Args:
            s3_key: S3 key of the file to download
            local_path: Local path where to save the file

        Returns:
            Local file path

        Raises:
            Exception: If download fails or S3 is disabled
        """
        if not self.use_s3:
            raise ValueError("S3 is disabled. Cannot download file.")

        content = await self.download_file_content(s3_key)

        # Write to local file
        with open(local_path, 'w', encoding='utf-8') as f:
            f.write(content)

        logger.info(f"Downloaded {s3_key} to {local_path}")
        return local_path

    async def delete_file(self, s3_key: str) -> bool:
        """
        Delete a file from S3

        Args:
            s3_key: S3 key of the file to delete

        Returns:
            True if file was deleted successfully, False if file doesn't exist

        Raises:
            Exception: If delete fails for reasons other than file not existing
        """
        if not self.use_s3:
            logger.warning("S3 is disabled. File deletion skipped.")
            return True

        session = self._get_s3_session()
        config = self._get_s3_client_config()
        client_kwargs = {
            'verify': self.verify_ssl,
            'endpoint_url': self.endpoint_url
        }
        if config:
            client_kwargs['config'] = config

        try:
            async with session.client('s3', **client_kwargs) as s3_client:
                # Check if file exists first
                try:
                    await s3_client.head_object(Bucket=self.bucket_name, Key=s3_key)
                except ClientError as e:
                    if e.response['Error']['Code'] == '404':
                        logger.info(f"File {s3_key} does not exist in S3, skipping deletion")
                        return False
                    else:
                        raise

                # Delete the file
                await s3_client.delete_object(
                    Bucket=self.bucket_name,
                    Key=s3_key
                )

                logger.info(f"Successfully deleted file from s3://{self.bucket_name}/{s3_key}")
                return True

        except Exception as e:
            logger.error(f"Failed to delete file from S3: {str(e)}")
            raise

    async def delete_all_objects(self) -> int:
        """
        Delete all objects in the configured S3 bucket.
        Useful for resetting the demo environment.
        """
        if not self.use_s3:
            logger.warning("S3 is disabled. Global deletion skipped.")
            return 0

        session = self._get_s3_session()
        client_kwargs = {
            'verify': self.verify_ssl,
            'endpoint_url': self.endpoint_url
        }

        deleted_count = 0
        try:
            async with session.client('s3', **client_kwargs) as s3_client:
                continuation_token = None
                while True:
                    list_kwargs = {'Bucket': self.bucket_name}
                    if continuation_token:
                        list_kwargs['ContinuationToken'] = continuation_token
                    
                    response = await s3_client.list_objects_v2(**list_kwargs)
                    if 'Contents' in response:
                        objects_to_delete = [{'Key': obj['Key']} for obj in response['Contents']]
                        if objects_to_delete:
                            await s3_client.delete_objects(
                                Bucket=self.bucket_name,
                                Delete={'Objects': objects_to_delete}
                            )
                            deleted_count += len(objects_to_delete)
                    
                    if not response.get('IsTruncated'):
                        break
                    continuation_token = response.get('NextContinuationToken')
                
                logger.info(f"Successfully deleted {deleted_count} objects from s3://{self.bucket_name}")
                return deleted_count
        except Exception as e:
            logger.error(f"Failed to delete all objects from S3: {str(e)}")
            raise
 