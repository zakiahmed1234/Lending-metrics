import os
import base64
import logging
from typing import Optional, Dict
from cryptography.fernet import Fernet
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

class ApiKeyService:
    def __init__(self):
        # Mirroring production decryption logic
        self.encryption_key = os.getenv("API_KEY_ENCRYPTION_KEY")
        if not self.encryption_key:
            raise RuntimeError("API_KEY_ENCRYPTION_KEY not configured")
        
        self.cipher = Fernet(self.encryption_key.encode())
        
        # Pre-populated cache for demo based on your api_keys_data.csv
        # We'll use the plaintext key associated with the encrypted one in your CSV
        # I'll decrypt it at startup to be sure we have it in cache
        self._api_key_cache: Dict[str, str] = {}
        self._load_demo_keys()

    def _load_demo_keys(self):
        # The encrypted key from your csv:
        enc_key = "Z0FBQUFBQnBramFnc2ZTZ0dMVkszcmRqSUM3b2ZUTHJkWko4RmI5NkNhSmtiZ0RKVVotZUdvZ000RVhJNlRqWjhQYVlZODJwbjMzT2F3bzljQTN3TWlzRlp2QVZjVmNUdm9vNEhXM2NwbTBVbmZDMFhOMF9qMmpKY1lnZ0xMa2xSdllCVXRwdnpUY1pkMmpVaTEtZEhBWEI4TVpRWDljU0MtdmdRZEdOQzZxR0hGN09JTk5FcHNzPQ=="
        try:
            lender_id, plain_key = self.decrypt_api_key(enc_key)
            self._api_key_cache[plain_key] = lender_id
            logger.info(f"Demo Key Loaded for lender: {lender_id}")
            # Printing key so you can use it in your test
            print(f"🔑 DEMO LENDER API KEY: {plain_key}")
        except Exception as e:
            logger.error(f"Failed to load demo keys: {e}")

    def decrypt_api_key(self, encrypted_api_key: str) -> tuple[str, str]:
        try:
            encrypted_data = base64.urlsafe_b64decode(encrypted_api_key.encode())
            decrypted_data = self.cipher.decrypt(encrypted_data)
            combined_data = decrypted_data.decode()
            lender_id, api_key = combined_data.split(":", 1)
            return lender_id, api_key
        except Exception as e:
            logger.error(f"Failed to decrypt API key: {str(e)}")
            raise ValueError("Invalid API key")
    
    async def validate_api_key(self, api_key: str) -> str:
        lender_id = self._api_key_cache.get(api_key)
        if lender_id:
            return lender_id
        raise ValueError("Invalid API key")

# Global instance
api_key_service = ApiKeyService()
