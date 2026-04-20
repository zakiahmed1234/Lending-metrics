import os
import secrets
import base64
import logging
from typing import Optional, List, Dict, Any
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import awswrangler as wr
import boto3
import pandas as pd
from app.services.parquet_queue_service import parquet_queue_service

logger = logging.getLogger(__name__)

class ApiKeyService:
    def __init__(self):
        # Get encryption key from environment or generate one
        self.encryption_key = os.getenv("API_KEY_ENCRYPTION_KEY")
        if not self.encryption_key:
            raise RuntimeError("API_KEY_ENCRYPTION_KEY not configured")
        
        # Create Fernet cipher
        self.cipher = Fernet(self.encryption_key.encode())
        
        # Parquet/S3 configs
        self.parquet_bucket = os.getenv("PARQUET_AWS_STORAGE_BUCKET", "dev-waafir-parquet-storage")
        self.aws_region = os.getenv("AWS_REGION", "us-east-1")

        # Global wr configuration for MinIO/LocalStack
        endpoint_url = os.getenv("AWS_ENDPOINT_URL")
        if endpoint_url:
            wr.config.s3_endpoint_url = endpoint_url
            logger.info(f"Configured awswrangler global s3_endpoint_url: {endpoint_url}")

        # In-memory cache for API key validation to avoid frequent S3/parquet reads
        # Maps: api_key (plaintext) -> lender_id
        self._api_key_cache: Dict[str, str] = {}
        self._cache_loaded_at: float = 0.0
        self._cache_ttl_seconds: int = int(os.getenv("API_KEY_CACHE_TTL", "300"))  # 5 minutes default

    def generate_api_key(self) -> str:
        """Generate a new API key"""
        # Generate a 32-byte random key and encode as base64
        api_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
        return api_key
    
    def encrypt_api_key(self, api_key: str, lender_id: str) -> str:
        """Encrypt API key with lender_id as additional context"""
        # Combine lender_id with API key for encryption
        data_to_encrypt = f"{lender_id}:{api_key}".encode()
        encrypted_data = self.cipher.encrypt(data_to_encrypt)
        return base64.urlsafe_b64encode(encrypted_data).decode()
    
    def decrypt_api_key(self, encrypted_api_key: str) -> tuple[str, str]:
        """Decrypt API key and return (lender_id, api_key)"""
        try:
            encrypted_data = base64.urlsafe_b64decode(encrypted_api_key.encode())
            decrypted_data = self.cipher.decrypt(encrypted_data)
            combined_data = decrypted_data.decode()
            
            # Split lender_id and api_key
            lender_id, api_key = combined_data.split(":", 1)
            return lender_id, api_key
        except Exception as e:
            logger.error(f"Failed to decrypt API key: {str(e)}")
            raise ValueError("Invalid API key")
    
    async def create_api_key_for_lender(self, lender_id: str) -> str:
        """Create and store API key for a lender in parquet."""
        # Generate new API key
        api_key = self.generate_api_key()
        
        # Encrypt the API key
        encrypted_api_key = self.encrypt_api_key(api_key, lender_id)
        
        # Prepare payload for parquet
        payload = {
            "lender_id": lender_id,
            "encrypted_api_key": encrypted_api_key,
            "is_active": True
        }
        
        # Try queue first
        try:
            message_id = await parquet_queue_service.send_json_message(
                table_name="api_keys",
                lender_id=lender_id,
                payload=payload,
                message_type="json"
            )
            if message_id:
                logger.info(f"Queued API key to parquet for lender: {lender_id}, message_id: {message_id}")
            else:
                logger.warning("PARQUET_SQS_QUEUE_URL not configured; falling back to direct parquet write")
                await self._write_api_key_direct_to_parquet(lender_id, payload)
        except Exception as e:
            logger.error(f"Failed to enqueue API key parquet write, attempting direct write: {e}")
            await self._write_api_key_direct_to_parquet(lender_id, payload)
        
        logger.info(f"Created API key for lender: {lender_id}")
        # Optimistically update cache
        try:
            self._api_key_cache[api_key] = lender_id
        except Exception:
            pass
        return api_key
    
    async def validate_api_key(self, api_key: str) -> str:
        """Validate API key against api_keys parquet and return lender_id."""
        # Fast path: in-memory cache
        import time
        now = time.time()
        try:
            if (now - self._cache_loaded_at) > self._cache_ttl_seconds or not self._api_key_cache:
                await self._load_api_key_cache()
        except Exception as e:
            logger.warning(f"API key cache refresh failed: {e}")
        lender_id = self._api_key_cache.get(api_key)
        if lender_id:
            return lender_id
        raise ValueError("Invalid API key")

    async def _load_api_key_cache(self) -> None:
        """Load/refresh in-memory API key cache from parquet."""
        try:
            records = self._read_all_api_key_records()
            cache: Dict[str, str] = {}
            if records:
                # Only keep active records
                active_records = [r for r in records if str(r.get("is_active", "")).lower() in ["true", "1", "yes"] or r.get("is_active") is True]
                for rec in active_records:
                    enc = rec.get("encrypted_api_key")
                    if not enc:
                        continue
                    try:
                        stored_lender_id, stored_api_key = self.decrypt_api_key(enc)
                        cache[stored_api_key] = stored_lender_id
                    except Exception:
                        continue
            # Atomically swap cache
            self._api_key_cache = cache
            import time
            self._cache_loaded_at = time.time()
            logger.info(f"API key cache loaded: {len(cache)} keys")
        except Exception as e:
            logger.error(f"Failed to load API key cache: {e}")
            # Do not clear existing cache on failure
            raise
    
    async def deactivate_api_key(self, lender_id: str) -> bool:
        """Deactivate API key for a lender by appending a deactivation record to parquet."""
        # Find current active encrypted key for this lender
        try:
            lender_records = self._read_api_key_records_for_lender(lender_id)
            if not lender_records:
                return False
            # Prefer the latest by created_at if available
            def _created_at_val(r: Dict[str, Any]):
                return r.get("created_at") or ""
            # Get the last active record
            active_records = [r for r in lender_records if str(r.get("is_active", "")).lower() in ["true", "1", "yes"] or r.get("is_active") is True]
            if not active_records:
                return False
            latest_active = sorted(active_records, key=_created_at_val)[-1]
            encrypted_api_key = latest_active.get("encrypted_api_key")
            if not encrypted_api_key:
                return False
            payload = {
                "lender_id": lender_id,
                "encrypted_api_key": encrypted_api_key,
                "is_active": False
            }
            try:
                message_id = await parquet_queue_service.send_json_message(
                    table_name="api_keys",
                    lender_id=lender_id,
                    payload=payload,
                    message_type="json"
                )
                if not message_id:
                    await self._write_api_key_direct_to_parquet(lender_id, payload)
            except Exception:
                await self._write_api_key_direct_to_parquet(lender_id, payload)
            logger.info(f"Deactivated API key for lender: {lender_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to deactivate API key for {lender_id}: {e}")
            return False
    
    async def get_lender_api_key(self, lender_id: str) -> str:
        """Get the API key for a specific lender (for admin purposes) from parquet."""
        records = self._read_api_key_records_for_lender(lender_id)
        if not records:
            raise ValueError(f"No active API key found for lender: {lender_id}")
        # Choose latest active
        active_records = [r for r in records if str(r.get("is_active", "")).lower() in ["true", "1", "yes"] or r.get("is_active") is True]
        if not active_records:
            raise ValueError(f"No active API key found for lender: {lender_id}")
        def _created_at_val(r: Dict[str, Any]):
            return r.get("created_at") or ""
        latest_active = sorted(active_records, key=_created_at_val)[-1]
        enc = latest_active.get("encrypted_api_key")
        if not enc:
            raise ValueError(f"No active API key found for lender: {lender_id}")
        _, decrypted_api_key = self.decrypt_api_key(enc)
        return decrypted_api_key

    def _boto3_session(self) -> boto3.Session:
        return boto3.Session(
            aws_access_key_id=os.getenv("AWS_S3_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_S3_SECRET_ACCESS_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY"),
            region_name=self.aws_region
        )

    def _list_api_keys_objects(self, prefix: Optional[str] = None) -> List[str]:
        try:
            session = self._boto3_session()
            
            # Support for MinIO/LocalStack
            endpoint_url = os.getenv("AWS_ENDPOINT_URL")
            
            s3_client = session.client("s3", endpoint_url=endpoint_url)
            
            # Ensure bucket exists
            try:
                s3_client.head_bucket(Bucket=self.parquet_bucket)
            except Exception:
                logger.info(f"Creating bucket {self.parquet_bucket}")
                s3_client.create_bucket(Bucket=self.parquet_bucket)
            
            # Use boto3 to list objects
            list_prefix = "api_keys/" if not prefix else prefix
            response = s3_client.list_objects_v2(
                Bucket=self.parquet_bucket,
                Prefix=list_prefix
            )
            
            if 'Contents' not in response:
                return []
                
            return [f"s3://{self.parquet_bucket}/{obj['Key']}" for obj in response['Contents']]
        except Exception as e:
            logger.error(f"Failed to list api_keys objects: {e}")
            return []

    def _read_parquet_file(self, s3_uri: str) -> pd.DataFrame:
        try:
            session = self._boto3_session()
            return wr.s3.read_parquet(
                path=s3_uri, 
                boto3_session=session
            )
        except Exception as e:
            logger.error(f"Failed to read parquet file {s3_uri}: {e}")
            return pd.DataFrame()

    def _read_all_api_key_records(self) -> List[Dict[str, Any]]:
        """Read all api_keys records from parquet into list of dicts."""
        records: List[Dict[str, Any]] = []
        objects = self._list_api_keys_objects()
        # Only consider data files
        data_files = [o for o in objects if o.endswith("api_keys_data.parquet")]
        for uri in data_files:
            df = self._read_parquet_file(uri)
            if not df.empty:
                records.extend(df.to_dict(orient="records"))
        return records

    def _read_api_key_records_for_lender(self, lender_id: str) -> List[Dict[str, Any]]:
        """Read api_keys records for a specific lender from parquet."""
        # Read under lender-specific prefix
        prefix = f"api_keys/lender_id={lender_id}/"
        objects = self._list_api_keys_objects(prefix)
        data_files = [o for o in objects if o.endswith("api_keys_data.parquet")]
        records: List[Dict[str, Any]] = []
        for uri in data_files:
            df = self._read_parquet_file(uri)
            if not df.empty:
                records.extend(df.to_dict(orient="records"))
        return records

    async def _write_api_key_direct_to_parquet(self, lender_id: str, payload: Dict[str, Any]) -> None:
        try:
            # Single-record DataFrame
            df = pd.DataFrame([payload])
            await parquet_queue_service._process_dataframe_to_parquet("api_keys", lender_id, df)
        except Exception as e:
            logger.error(f"Direct parquet write failed for api_keys: {e}")
            raise

# Global instance
api_key_service = ApiKeyService() 