import json
import uuid
import asyncio
from typing import Dict, Any, Optional
from datetime import datetime
import os
import aioboto3
from botocore.exceptions import ClientError
import logging
import pandas as pd
import awswrangler as wr
import tempfile

logger = logging.getLogger(__name__)

class ParquetQueueService:
    """Service for sending messages to PARQUET_SQS_QUEUE_URL for parquet file processing"""
    
    def __init__(self):
        self.region_name = os.getenv("AWS_REGION", "us-east-1")
        self.queue_url = os.getenv("PARQUET_SQS_QUEUE_URL")
        self.parquet_bucket = os.getenv("PARQUET_AWS_STORAGE_BUCKET", "dev-demo-parquet-storage")
        self.session = aioboto3.Session()
        
        # Sync mode for demo/local testing without SQS
        self.sync_mode = os.getenv("PARQUET_SYNC_MODE", "true").lower() == "true"
        
        # Global wr configuration for MinIO/LocalStack
        endpoint_url = os.getenv("AWS_ENDPOINT_URL")
        if endpoint_url:
            wr.config.s3_endpoint_url = endpoint_url
            logger.info(f"Configured awswrangler global s3_endpoint_url: {endpoint_url}")

        if not self.queue_url and not self.sync_mode:
            logger.warning("PARQUET_SQS_QUEUE_URL not configured and sync_mode is false - parquet processing will be skipped")
        elif self.sync_mode:
            logger.info("ParquetQueueService initialized in SYNC mode (direct processing)")
    
    async def _get_sqs_client(self):
        """Get async SQS client"""
        client_config = {
            'region_name': self.region_name,
            'aws_access_key_id': os.getenv("AWS_ACCESS_KEY_ID"),
            'aws_secret_access_key': os.getenv("AWS_SECRET_ACCESS_KEY"),
            'verify': False
        }
        
        # Support for localstack
        endpoint_url = os.getenv("PARQUET_AWS_ENDPOINT_URL")
        if endpoint_url:
            client_config['endpoint_url'] = endpoint_url
            
        return self.session.client('sqs', **client_config)
    
    def _get_s3_client(self):
        """Get async S3 client"""
        client_config = {
            'region_name': self.region_name,
            'aws_access_key_id': os.getenv("AWS_S3_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY_ID"),
            'aws_secret_access_key': os.getenv("AWS_S3_SECRET_ACCESS_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY"),
            'verify': False
        }
        
        # Support for MinIO/LocalStack
        endpoint_url = os.getenv("AWS_ENDPOINT_URL")
        if endpoint_url:
            client_config['endpoint_url'] = endpoint_url
            
        return self.session.client('s3', **client_config)
    
    async def send_csv_upload_notification(
        self,
        table_name: str,
        file_path_on_s3: str,
        lender_id: str,
        upload_id: str,
        csv_type: str,
        type: str,
        original_filename: Optional[str] = None
    ) -> Optional[str]:
        """
        Send CSV upload notification to parquet queue or process directly if in sync mode
        """
        message_id = str(uuid.uuid4())
        
        # Create the payload as specified - convert all values to strings to ensure JSON serialization
        payload = {
            'table_name': str(table_name),
            'file_path_on_s3': str(file_path_on_s3),
            'lender_id': str(lender_id),
            'upload_id': str(upload_id),
            'csv_type': str(csv_type),
            'type': str(type),
            'uploaded_at': datetime.utcnow().isoformat(),
            'message_id': message_id,
            'original_filename': str(original_filename) if original_filename else None
        }

        if self.sync_mode:
            logger.info(f"SYNC MODE: Directly processing CSV to Parquet for {table_name}")
            # Use background task for direct processing to not block the API
            asyncio.create_task(self.process_csv_to_parquet(payload))
            return message_id

        if not self.queue_url:
            logger.warning("PARQUET_SQS_QUEUE_URL not configured - skipping parquet notification")
            return None
        
        try:
            async with self._get_sqs_client() as sqs:
                message_attributes = {
                    'TableName': {
                        'StringValue': str(table_name),
                        'DataType': 'String'
                    },
                    'LenderId': {
                        'StringValue': str(lender_id),
                        'DataType': 'String'
                    },
                    'CsvType': {
                        'StringValue': str(csv_type),
                        'DataType': 'String'
                    },
                    'OperationType': {
                        'StringValue': 'csv_upload_notification',
                        'DataType': 'String'
                    }
                }
                
                # Prepare send_message parameters
                send_params = {
                    'QueueUrl': self.queue_url,
                    'MessageBody': json.dumps(payload),
                    'MessageAttributes': message_attributes
                }
                
                # Add FIFO-specific parameters only for FIFO queues
                if self.queue_url.endswith('.fifo'):
                    send_params['MessageGroupId'] = f"{lender_id}_{table_name}"
                    send_params['MessageDeduplicationId'] = message_id
                
                response = await sqs.send_message(**send_params)
                
                logger.info(f"Parquet notification sent to queue: {message_id} for {table_name}")
                return response.get('MessageId', message_id)
                
        except ClientError as e:
            logger.error(f"Failed to send parquet notification: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error sending parquet notification: {e}")
            return None
    
    async def send_json_message(
        self,
        table_name: str,
        lender_id: str,
        payload: Dict[str, Any],
        message_type: str = 'json'
    ) -> Optional[str]:
        """
        Send JSON message to parquet queue for processing or process directly if in sync mode
        """
        message_id = str(uuid.uuid4())
        
        # Create the payload for parquet processing
        message_payload = {
            'table_name': str(table_name),
            'lender_id': str(lender_id),
            'payload': payload,
            'type': str(message_type),
            'message_id': message_id,
            'timestamp': datetime.utcnow().isoformat()
        }

        if self.sync_mode:
            logger.info(f"SYNC MODE: Directly processing JSON to Parquet for {table_name} ({message_type})")
            # Process synchronously as it's typically faster for JSON payloads
            if message_type == 'loan_adjust':
                await self.process_loan_adjustment_to_parquet(message_payload)
            else:
                await self.process_json_to_parquet(message_payload)
            return message_id

        if not self.queue_url:
            logger.warning("PARQUET_SQS_QUEUE_URL not configured - skipping JSON message")
            return None
        
        try:
            async with self._get_sqs_client() as sqs:
                message_attributes = {
                    'TableName': {
                        'StringValue': str(table_name),
                        'DataType': 'String'
                    },
                    'LenderId': {
                        'StringValue': str(lender_id),
                        'DataType': 'String'
                    },
                    'MessageType': {
                        'StringValue': str(message_type),
                        'DataType': 'String'
                    },
                    'OperationType': {
                        'StringValue': 'json_message',
                        'DataType': 'String'
                    }
                }
                
                # Prepare send_message parameters
                send_params = {
                    'QueueUrl': self.queue_url,
                    'MessageBody': json.dumps(message_payload),
                    'MessageAttributes': message_attributes
                }
                
                # Add FIFO-specific parameters only for FIFO queues
                if self.queue_url.endswith('.fifo'):
                    send_params['MessageGroupId'] = f"{lender_id}_{table_name}"
                    send_params['MessageDeduplicationId'] = message_id
                
                response = await sqs.send_message(**send_params)
                
                logger.info(f"JSON message sent to parquet queue: {message_id} for {table_name} ({message_type})")
                return response.get('MessageId', message_id)
                
        except ClientError as e:
            logger.error(f"Failed to send JSON message to parquet queue: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error sending JSON message to parquet queue: {e}")
            return None
    
    async def process_json_to_parquet(self, message_data: Dict[str, Any]) -> bool:
        """
        Process JSON message and convert to parquet format
        
        Args:
            message_data: Message data containing JSON payload
            
        Returns:
            True if successful, False otherwise
        """
        try:
            table_name = message_data.get('table_name')
            lender_id = message_data.get('lender_id')
            payload = message_data.get('payload')
            message_type = message_data.get('type', 'json')
            
            logger.info(f"Processing JSON to parquet: {table_name} for lender {lender_id}")
            logger.info(f"Message type: {message_type}")
            logger.info(f"Payload type: {type(payload)}")
            
            if not payload:
                logger.error("No payload found in JSON message")
                return False
            
            # Handle different payload types
            if message_type == 'bulk' and isinstance(payload, list):
                logger.info(f"Processing bulk payload with {len(payload)} items")
                return await self._process_bulk_payload(table_name, lender_id, payload)
            elif message_type == 'json' and isinstance(payload, dict):
                logger.info(f"Processing single JSON payload")
                return await self._process_single_payload(table_name, lender_id, payload)
            else:
                logger.error(f"Unsupported payload type: {type(payload)} for message type: {message_type}")
                return False
                
        except Exception as e:
            logger.error(f"Error processing JSON message: {e}")
            logger.exception("Full error details:")
            return False
    
    async def process_loan_adjustment_to_parquet(self, message_data: Dict[str, Any]) -> bool:
        """
        Process loan adjustment message and convert to parquet format
        
        Args:
            message_data: Message data containing loan adjustment payload
            
        Returns:
            True if successful, False otherwise
        """
        try:
            table_name = message_data.get('table_name')
            lender_id = message_data.get('lender_id')
            payload = message_data.get('payload')
            message_type = message_data.get('type', 'loan_adjust')
            
            logger.info(f"Processing loan adjustment to parquet: {table_name} for lender {lender_id}")
            logger.info(f"Message type: {message_type}")
            logger.info(f"Payload type: {type(payload)}")
            
            if not payload:
                logger.error("No payload found in loan adjustment message")
                return False
            
            # For loan adjustments, the payload should be a single loan record
            if isinstance(payload, dict):
                logger.info(f"Processing loan adjustment payload")
                return await self._process_single_loan_adjustment(table_name, lender_id, payload)
            else:
                logger.error(f"Unsupported payload type for loan adjustment: {type(payload)}")
                return False
                
        except Exception as e:
            logger.error(f"Error processing loan adjustment message: {e}")
            logger.exception("Full error details:")
            return False
    
    async def _process_single_loan_adjustment(self, table_name: str, lender_id: str, payload: Dict[str, Any]) -> bool:
        """
        Process a single loan adjustment payload to parquet
        
        Args:
            table_name: Name of the table (should be 'loans')
            lender_id: Lender ID
            payload: Single loan adjustment record
            
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"Processing loan adjustment for table: {table_name}")
            
            # Convert single record to DataFrame and process
            df = pd.DataFrame([payload])
            
            # Push to loans table
            loans_success = await self._process_dataframe_to_parquet(table_name, lender_id, df)
            
            # Also push to loan_updates table
            loan_updates_success = await self._process_dataframe_to_parquet('loan_updates', lender_id, df)
            
            if loans_success and loan_updates_success:
                logger.info(f"Successfully pushed loan adjustment to both loans and loan_updates tables")
                return True
            else:
                logger.error(f"Failed to push loan adjustment to one or both tables. Loans: {loans_success}, Loan Updates: {loan_updates_success}")
                return False
                
        except Exception as e:
            logger.error(f"Error processing loan adjustment: {e}")
            return False
    
    async def _process_single_payload(self, table_name: str, lender_id: str, payload: Dict[str, Any]) -> bool:
        """
        Process a single JSON payload to parquet
        
        Args:
            table_name: Name of the table
            lender_id: Lender ID
            payload: Single record payload
            
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"Processing single payload for table: {table_name}")
            
            # Special handling for loans with scheduled payments and collateral
            if table_name == 'loans':
                return await self._process_loan_with_related_data(lender_id, payload)
            else:
                # Convert single record to DataFrame and process
                df = pd.DataFrame([payload])
                return await self._process_dataframe_to_parquet(table_name, lender_id, df)
                
        except Exception as e:
            logger.error(f"Error processing single payload: {e}")
            return False
    
    async def _process_bulk_payload(self, table_name: str, lender_id: str, payload: list) -> bool:
        """
        Process a bulk JSON payload to parquet
        
        Args:
            table_name: Name of the table
            lender_id: Lender ID
            payload: List of records
            
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"Processing bulk payload for table: {table_name} with {len(payload)} items")
            
            # Special handling for loans with scheduled payments and collateral
            if table_name == 'loans':
                return await self._process_bulk_loans_with_related_data(lender_id, payload)
            else:
                # Convert bulk records to DataFrame and process
                df = pd.DataFrame(payload)
                return await self._process_dataframe_to_parquet(table_name, lender_id, df)
                
        except Exception as e:
            logger.error(f"Error processing bulk payload: {e}")
            return False
    
    async def _process_loan_with_related_data(self, lender_id: str, loan_payload: Dict[str, Any]) -> bool:
        """
        Process a loan payload and extract scheduled payments and collateral to their respective tables
        
        Args:
            lender_id: Lender ID
            loan_payload: Loan record with scheduled payments and collateral
            
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"Processing loan with related data: {loan_payload.get('loan_id', 'Unknown')}")
            
            # Extract scheduled payments
            scheduled_repayments = loan_payload.get('scheduled_repayment_data', [])
            if scheduled_repayments:
                logger.info(f"Processing {len(scheduled_repayments)} scheduled repayments")
                await self._process_scheduled_repayments(lender_id, scheduled_repayments)
            
            # Extract collateral
            collateral_items = loan_payload.get('collateral', [])
            if collateral_items:
                logger.info(f"Processing {len(collateral_items)} collateral items")
                await self._process_collateral(lender_id, collateral_items)
            
            # Process the main loan record (without nested data)
            loan_record = {k: v for k, v in loan_payload.items() 
                          if k not in ['scheduled_repayment_data', 'collateral']}
            
            # Add lender_id if not present
            if 'lender_id' not in loan_record:
                loan_record['lender_id'] = lender_id
            
            # Convert to DataFrame and process
            df = pd.DataFrame([loan_record])
            return await self._process_dataframe_to_parquet('loans', lender_id, df)
            
        except Exception as e:
            logger.error(f"Error processing loan with related data: {e}")
            return False
    
    async def _process_bulk_loans_with_related_data(self, lender_id: str, loans_payload: list) -> bool:
        """
        Process bulk loans payload and extract scheduled payments and collateral to their respective tables
        
        Args:
            lender_id: Lender ID
            loans_payload: List of loan records with scheduled payments and collateral
            
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"Processing bulk loans with related data: {len(loans_payload)} loans")
            
            all_scheduled_repayments = []
            all_collateral_items = []
            loan_records = []
            
            # Extract all scheduled payments and collateral from all loans
            for loan_payload in loans_payload:
                # Extract scheduled payments
                scheduled_repayments = loan_payload.get('scheduled_repayment_data', [])
                if scheduled_repayments:
                    all_scheduled_repayments.extend(scheduled_repayments)
                
                # Extract collateral
                collateral_items = loan_payload.get('collateral', [])
                if collateral_items:
                    all_collateral_items.extend(collateral_items)
                
                # Prepare loan record (without nested data)
                loan_record = {k: v for k, v in loan_payload.items() 
                              if k not in ['scheduled_repayment_data', 'collateral']}
                
                # Add lender_id if not present
                if 'lender_id' not in loan_record:
                    loan_record['lender_id'] = lender_id
                
                loan_records.append(loan_record)
            
            # Process scheduled repayments if any
            if all_scheduled_repayments:
                logger.info(f"Processing {len(all_scheduled_repayments)} total scheduled repayments")
                await self._process_scheduled_repayments(lender_id, all_scheduled_repayments)
            
            # Process collateral if any
            if all_collateral_items:
                logger.info(f"Processing {len(all_collateral_items)} total collateral items")
                await self._process_collateral(lender_id, all_collateral_items)
            
            # Process all loan records
            if loan_records:
                df = pd.DataFrame(loan_records)
                return await self._process_dataframe_to_parquet('loans', lender_id, df)
            else:
                logger.warning("No loan records to process")
                return False
                
        except Exception as e:
            logger.error(f"Error processing bulk loans with related data: {e}")
            return False
    
    async def _process_scheduled_repayments(self, lender_id: str, scheduled_repayments: list) -> bool:
        """
        Process scheduled repayments to parquet
        
        Args:
            lender_id: Lender ID
            scheduled_repayments: List of scheduled repayment records
            
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"Processing {len(scheduled_repayments)} scheduled repayments")
            
            # Ensure lender_id exists on each scheduled repayment (handle missing or falsy)
            for repayment in scheduled_repayments:
                if not repayment.get('lender_id'):
                    repayment['lender_id'] = lender_id
            
            # Convert to DataFrame and process
            df = pd.DataFrame(scheduled_repayments)
            return await self._process_dataframe_to_parquet('scheduled_repayments', lender_id, df)
            
        except Exception as e:
            logger.error(f"Error processing scheduled repayments: {e}")
            return False
    
    async def _process_collateral(self, lender_id: str, collateral_items: list) -> bool:
        """
        Process collateral items to parquet
        
        Args:
            lender_id: Lender ID
            collateral_items: List of collateral records
            
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"Processing {len(collateral_items)} collateral items")
            
            # Ensure lender_id exists on each collateral item (handle missing or falsy)
            for collateral in collateral_items:
                if not collateral.get('lender_id'):
                    collateral['lender_id'] = lender_id
            
            # Convert to DataFrame and process
            df = pd.DataFrame(collateral_items)
            return await self._process_dataframe_to_parquet('collateral', lender_id, df)
            
        except Exception as e:
            logger.error(f"Error processing collateral: {e}")
            return False
    
    async def _process_dataframe_to_parquet(self, table_name: str, lender_id: str, df: pd.DataFrame) -> bool:
        """
        Process DataFrame to parquet format and upload to S3
        
        Args:
            table_name: Name of the table
            lender_id: Lender ID
            df: DataFrame to process
            
        Returns:
            True if successful, False otherwise
        """
        try:
            logger.info(f"Processing DataFrame to parquet for table: {table_name}")
            logger.info(f"DataFrame shape: {df.shape}")
            logger.info(f"Columns: {list(df.columns)}")
            
            # Convert date columns to proper datetime types
            logger.info("Converting date columns...")
            df = self._convert_date_columns(df, table_name)
            
            # Map column names to match Athena schema
            logger.info("Mapping column names...")
            df = self._map_column_names(df, table_name)
            
            # Ensure all ID fields are cast to strings for consistency
            logger.info("Converting ID fields to strings...")
            df = self._ensure_id_fields_as_strings(df, table_name)
            
            # Ensure consistent data types for Athena compatibility (JSON/bulk endpoints only)
            logger.info("Converting data types for Athena compatibility...")
            df = self._ensure_athena_compatible_types(df, table_name)
            
            # Normalize/ensure lender_id values
            if 'lender_id' in df.columns:
                try:
                    df['lender_id'] = df['lender_id'].astype(str)
                except Exception:
                    pass
                # Replace blank/None-like string values with actual lender_id
                df['lender_id'] = df['lender_id'].replace(['', 'None', 'nan', 'NaN'], str(lender_id))
                # Fill true NaN values
                df['lender_id'] = df['lender_id'].fillna(str(lender_id))
            else:
                # Add missing required column
                df['lender_id'] = lender_id
                logger.info(f"Added lender_id column with value: {lender_id}")
            
            # Add created_at timestamp for tracking
            current_date = datetime.now()
            if 'created_at' not in df.columns:
                df['created_at'] = current_date.isoformat()
                logger.info(f"Added created_at column with timestamp: {current_date.isoformat()}")
            
            # Add effective_date for loans table (current server timestamp)
            if table_name == 'loans' and 'effective_date' not in df.columns:
                df['effective_date'] = current_date.isoformat()
                logger.info(f"Added effective_date column for loans with timestamp: {current_date.isoformat()}")
            
            # Add valid field for scheduled_repayments table (default to 'true')
            if table_name == 'scheduled_repayments' and 'valid' not in df.columns:
                df['valid'] = 'true'
                logger.info(f"Added valid column for scheduled_repayments with default value: true")
            
            # Add date columns for automatic partitioning
            df['year'] = str(current_date.year)
            df['month'] = f"{current_date.month:02d}"
            df['day'] = f"{current_date.day:02d}"
            logger.info(f"Added partitioning columns: year={df['year'].iloc[0]}, month={df['month'].iloc[0]}, day={df['day'].iloc[0]}")
            
            # Show final DataFrame info
            logger.info(f"Final DataFrame: {df.shape[0]} rows, {df.shape[1]} columns")
            logger.info(f"Final columns: {list(df.columns)}")
            logger.info(f"Data types: {dict(df.dtypes)}")
            
            # Determine partitioning strategy based on table type
            partition_cols = self._get_partition_columns(table_name, df.columns)
            
            # Create the specific partition path for this data
            current_date = datetime.now()
            partition_path = f"{table_name}/lender_id={lender_id}/year={current_date.year}/month={current_date.month:02d}/day={current_date.day:02d}/"
            
            # Check if a file already exists in this partition
            import boto3
            # Add endpoint_url for MinIO support
            endpoint_url = os.getenv("AWS_ENDPOINT_URL")
            
            # Configure session for MinIO
            import botocore.config
            session_config = botocore.config.Config(
                signature_version='s3v4',
            )
            
            boto3_session = boto3.Session(
                aws_access_key_id=os.getenv("AWS_S3_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY_ID"),
                aws_secret_access_key=os.getenv("AWS_S3_SECRET_ACCESS_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY"),
                region_name=self.region_name
            )
            
            # Ensure bucket exists for MinIO
            if endpoint_url:
                try:
                    s3_client = boto3_session.client("s3", endpoint_url=endpoint_url, config=session_config)
                    s3_client.head_bucket(Bucket=self.parquet_bucket)
                except Exception:
                    logger.info(f"Creating bucket {self.parquet_bucket}")
                    s3_client.create_bucket(Bucket=self.parquet_bucket)
            
            # Check if files exist in this partition
            existing_files = []
            try:
                # awswrangler uses global wr.config.s3_endpoint_url if set
                existing_files = wr.s3.list_objects(
                    f"s3://{self.parquet_bucket}/{partition_path}",
                    boto3_session=boto3_session
                )
                logger.info(f"Found {len(existing_files)} existing files in partition: {partition_path}")
            except Exception as e:
                logger.info(f"No existing files found in partition: {partition_path} (new partition)")
            
            # Determine upload strategy based on whether files exist
            if existing_files:
                # Files exist - read existing data, concatenate, and overwrite
                logger.info(f"Appending to existing files in partition: {partition_path}")
                
                try:
                    # Filter to only include files with _data.parquet pattern
                    data_files = [f for f in existing_files if f.endswith(f"{table_name}_data.parquet")]
                    
                    if not data_files:
                        logger.warning(f"No existing _data.parquet files found, creating new file")
                        # Create new file
                        default_filename = f"{table_name}_data.parquet"
                        full_path = f"{partition_path}{default_filename}"
                        wr.s3.to_parquet(
                            df=df,
                            path=f"s3://{self.parquet_bucket}/{full_path}",
                            dataset=False,
                            boto3_session=boto3_session
                        )
                        return True
                    
                    # Read the first existing _data.parquet file - extract just the key part
                    existing_file_key = data_files[0].replace(f"s3://{self.parquet_bucket}/", "")
                    logger.info(f"Reading existing _data.parquet file: {existing_file_key}")
                    
                    existing_df = wr.s3.read_parquet(
                        f"s3://{self.parquet_bucket}/{existing_file_key}",
                        boto3_session=boto3_session
                    )
                    logger.info(f"Read existing data: {existing_df.shape[0]} rows")
                    
                    # Concatenate new data with existing data
                    combined_df = pd.concat([existing_df, df], ignore_index=True)
                    logger.info(f"🔗 Combined data: {combined_df.shape[0]} rows (existing: {existing_df.shape[0]}, new: {df.shape[0]})")
                    
                    # Overwrite the existing file with combined data
                    wr.s3.to_parquet(
                        df=combined_df,
                        path=f"s3://{self.parquet_bucket}/{existing_file_key}",
                        dataset=False,  # Single file, not dataset
                        boto3_session=boto3_session
                    )
                    logger.info(f"Successfully appended data to existing file")
                    
                except Exception as e:
                    logger.error(f"Failed to append to existing file: {e}")
                    logger.info(f"Falling back to creating new file")
                    # Fallback: create new file
                    default_filename = f"{table_name}_data.parquet"
                    full_path = f"{partition_path}{default_filename}"
                    wr.s3.to_parquet(
                        df=df,
                        path=f"s3://{self.parquet_bucket}/{full_path}",
                        dataset=False,
                        boto3_session=boto3_session
                    )
            else:
                # No files exist - create new file with default filename
                default_filename = f"{table_name}_data.parquet"
                full_path = f"{partition_path}{default_filename}"
                logger.info(f"Creating new file: {full_path}")
                
                wr.s3.to_parquet(
                    df=df,
                    path=f"s3://{self.parquet_bucket}/{full_path}",
                    dataset=False,  # Single file, not dataset
                    boto3_session=boto3_session
                )
            
            logger.info(f"Parquet data successfully uploaded!")
            logger.info(f"Partition path: {partition_path}")
            logger.info(f"Uploaded {df.shape[0]} rows to {table_name} table")
            logger.info(f"Final S3 location: s3://{self.parquet_bucket}/{partition_path}")
            
            return True
            
        except Exception as e:
            logger.error(f"Error processing DataFrame to parquet: {e}")
            logger.exception("Full error details:")
            return False
    
    async def process_csv_to_parquet(self, message_data: Dict[str, Any]) -> bool:
        """
        Process CSV file and convert to parquet format
        
        Args:
            message_data: Message data containing file information
            
        Returns:
            True if successful, False otherwise
        """
        try:
            table_name = message_data.get('table_name')
            file_path_on_s3 = message_data.get('file_path_on_s3')
            lender_id = message_data.get('lender_id')
            csv_type = message_data.get('csv_type')
            upload_id = message_data.get('upload_id')
            original_filename = message_data.get('original_filename')

            logger.info(f"AWS_S3_ACCESS_KEY_ID: {os.getenv('AWS_S3_ACCESS_KEY_ID') or os.getenv('AWS_ACCESS_KEY_ID')}")
            logger.info(f"AWS_S3_SECRET_ACCESS_KEY: {'Set' if os.getenv('AWS_S3_SECRET_ACCESS_KEY') or os.getenv('AWS_SECRET_ACCESS_KEY') else 'Not set'}")
            logger.info(f"region_name: {self.region_name}")
            
            logger.info(f"Processing CSV to parquet: {table_name} for lender {lender_id}")
            logger.info(f"File path on S3: {file_path_on_s3}")
            
            # Append processing status
            try:
                if upload_id and lender_id:
                    await self.append_csv_upload_status(
                        lender_id=lender_id,
                        status_record={
                            'upload_id': str(upload_id),
                            'csv_type': str(csv_type),
                            'file_name': str(file_path_on_s3),
                            'original_filename': original_filename,
                            'status': 'processing',
                            'failure_reason': None,
                            'created_at': datetime.utcnow().isoformat(),
                            'updated_at': datetime.utcnow().isoformat()
                        }
                    )
            except Exception as e:
                logger.warning(f"Failed to append processing status for upload {upload_id}: {e}")
            
            # Extract S3 key from full S3 URL if needed
            if file_path_on_s3.startswith('s3://'):
                # Format: s3://bucket/path/to/file.csv
                parts = file_path_on_s3.replace('s3://', '').split('/', 1)
                source_bucket = parts[0]
                s3_key = parts[1] if len(parts) > 1 else parts[0]
                logger.info(f"Extracted bucket: {source_bucket}, key: {s3_key}")
            else:
                # Assume it's already an S3 key
                source_bucket = os.getenv("AWS_STORAGE_BUCKET_NAME")
                s3_key = file_path_on_s3
                if not source_bucket:
                    logger.error("AWS_STORAGE_BUCKET_NAME not configured")
                    return False
            
            logger.info(f"Source bucket: {source_bucket}")
            logger.info(f"S3 key: {s3_key}")
            logger.info(f"Full S3 path: s3://{source_bucket}/{s3_key}")
            
            # Create temporary file for CSV
            with tempfile.NamedTemporaryFile(mode='w+b', suffix='.csv', delete=False) as temp_csv:
                temp_csv_path = temp_csv.name
            
            try:
                # Download CSV from S3
                async with self._get_s3_client() as s3_client:
                    logger.info(f"Downloading CSV from s3://{source_bucket}/{s3_key}")
                    
                    # First check if the file exists
                    try:
                        await s3_client.head_object(Bucket=source_bucket, Key=s3_key)
                        logger.info(f"File exists at s3://{source_bucket}/{s3_key}")
                    except Exception as e:
                        logger.error(f"File does not exist at s3://{source_bucket}/{s3_key}")
                        logger.error(f"Error: {e}")
                        
                        # List files in the bucket to debug
                        try:
                            logger.info("Listing files in bucket for debugging:")
                            response = await s3_client.list_objects_v2(Bucket=source_bucket, MaxKeys=10)
                            objects = response.get('Contents', [])
                            for obj in objects:
                                logger.info(f"  - {obj['Key']}")
                        except Exception as list_error:
                            logger.error(f"Failed to list bucket contents: {list_error}")
                        
                        return False
                    
                    response = await s3_client.get_object(Bucket=source_bucket, Key=s3_key)
                    csv_content = await response['Body'].read()
                    
                    # Write to temporary file
                    with open(temp_csv_path, 'wb') as f:
                        f.write(csv_content)
                
                # Read CSV with pandas
                logger.info(f"Reading CSV file: {temp_csv_path}")
                df = pd.read_csv(temp_csv_path)
                logger.info(f"Loaded DataFrame: {df.shape[0]} rows, {df.shape[1]} columns")
                logger.info(f"Original columns: {list(df.columns)}")
                
                # Convert date columns to proper datetime types
                logger.info("Converting date columns...")
                df = self._convert_date_columns(df, table_name)
                
                # Map column names to match Athena schema
                logger.info("Mapping column names...")
                df = self._map_column_names(df, table_name)
                
                # Ensure all ID fields are cast to strings for consistency
                logger.info("Converting ID fields to strings...")
                df = self._ensure_id_fields_as_strings(df, table_name)
                
                # Add missing required columns from message payload
                # Ensure lender_id is present for all tables for proper partitioning
                if 'lender_id' not in df.columns:
                    df['lender_id'] = lender_id
                    logger.info(f"Added lender_id column with value: {lender_id}")
                
                # loan_id will be preserved if present in the data, but not required for partitioning
                
                # Add created_at timestamp for tracking
                current_date = datetime.now()
                if 'created_at' not in df.columns:
                    df['created_at'] = current_date.isoformat()
                    logger.info(f"Added created_at column with timestamp: {current_date.isoformat()}")
                
                # Add effective_date for loans table (current server timestamp)
                if table_name == 'loans' and 'effective_date' not in df.columns:
                    df['effective_date'] = current_date.isoformat()
                    logger.info(f"Added effective_date column for loans with timestamp: {current_date.isoformat()}")
                
                # Add valid field for scheduled_repayments table (default to 'true')
                if table_name == 'scheduled_repayments' and 'valid' not in df.columns:
                    df['valid'] = 'true'
                    logger.info(f"Added valid column for scheduled_repayments with default value: true")
                
                # Add date columns for automatic partitioning
                df['year'] = str(current_date.year)
                df['month'] = f"{current_date.month:02d}"
                df['day'] = f"{current_date.day:02d}"
                logger.info(f"Added partitioning columns: year={df['year'].iloc[0]}, month={df['month'].iloc[0]}, day={df['day'].iloc[0]}")
                
                # Show final DataFrame info
                logger.info(f"Final DataFrame: {df.shape[0]} rows, {df.shape[1]} columns")
                logger.info(f"Final columns: {list(df.columns)}")
                logger.info(f"Data types: {dict(df.dtypes)}")
                
                # Determine partitioning strategy based on table type
                partition_cols = self._get_partition_columns(table_name, df.columns)
                
                # Create the specific partition path for this data
                partition_path = f"{table_name}/lender_id={lender_id}/year={current_date.year}/month={current_date.month:02d}/day={current_date.day:02d}/"
                
                # Configure boto3 session for awswrangler
                import boto3
                
                boto3_session = boto3.Session(
                    aws_access_key_id=os.getenv("AWS_S3_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY_ID"),
                    aws_secret_access_key=os.getenv("AWS_S3_SECRET_ACCESS_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY"),
                    region_name=self.region_name
                )

                logger.info(f"AWS_S3_ACCESS_KEY_ID: {os.getenv('AWS_S3_ACCESS_KEY_ID') or os.getenv('AWS_ACCESS_KEY_ID')}")
                logger.info(f"AWS_S3_SECRET_ACCESS_KEY: {'Set' if os.getenv('AWS_S3_SECRET_ACCESS_KEY') or os.getenv('AWS_SECRET_ACCESS_KEY') else 'Not set'}")
                logger.info(f"region_name: {self.region_name}")
                
                # Support for LocalStack
                endpoint_url = os.getenv("AWS_ENDPOINT_URL")
                if endpoint_url:
                    boto3_session = boto3.Session(
                        aws_access_key_id=os.getenv("AWS_S3_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY_ID"),
                        aws_secret_access_key=os.getenv("AWS_S3_SECRET_ACCESS_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY"),
                        region_name=self.region_name
                    )
                
                # Check if files exist in this partition
                existing_files = []
                try:
                    existing_files = wr.s3.list_objects(
                        f"s3://{self.parquet_bucket}/{partition_path}",
                        boto3_session=boto3_session
                    )
                    logger.info(f"Found {len(existing_files)} existing files in partition: {partition_path}")
                except Exception as e:
                    logger.info(f"No existing files found in partition: {partition_path} (new partition)")
                
                # Determine upload strategy based on whether files exist
                if existing_files:
                    # Files exist - read existing data, concatenate, and overwrite
                    logger.info(f"Appending to existing files in partition: {partition_path}")
                    
                    try:
                        # Find the existing file to read - only look for _data.parquet files
                        existing_files = wr.s3.list_objects(
                            f"s3://{self.parquet_bucket}/{partition_path}",
                            boto3_session=boto3_session
                        )
                        
                        # Filter to only include files with _data.parquet pattern
                        data_files = [f for f in existing_files if f.endswith(f"{table_name}_data.parquet")]
                        
                        if not data_files:
                            logger.warning(f"No existing _data.parquet files found, creating new file")
                            # Create new file
                            default_filename = f"{table_name}_data.parquet"
                            full_path = f"{partition_path}{default_filename}"
                            wr.s3.to_parquet(
                                df=df,
                                path=f"s3://{self.parquet_bucket}/{full_path}",
                                dataset=False,
                                boto3_session=boto3_session
                            )
                            return True
                        
                        # Read the first existing _data.parquet file - extract just the key part
                        existing_file_key = data_files[0].replace(f"s3://{self.parquet_bucket}/", "")
                        logger.info(f"Reading existing _data.parquet file: {existing_file_key}")
                        
                        existing_df = wr.s3.read_parquet(
                            f"s3://{self.parquet_bucket}/{existing_file_key}",
                            boto3_session=boto3_session
                        )
                        logger.info(f"Read existing data: {existing_df.shape[0]} rows")
                        
                        # Concatenate new data with existing data
                        combined_df = pd.concat([existing_df, df], ignore_index=True)
                        logger.info(f"Combined data: {combined_df.shape[0]} rows (existing: {existing_df.shape[0]}, new: {df.shape[0]})")
                        
                        # Overwrite the existing file with combined data
                        wr.s3.to_parquet(
                            df=combined_df,
                            path=f"s3://{self.parquet_bucket}/{existing_file_key}",
                            dataset=False,  # Single file, not dataset
                            boto3_session=boto3_session
                        )
                        logger.info(f"Successfully appended data to existing file")
                        
                    except Exception as e:
                        logger.error(f"Failed to append to existing file: {e}")
                        logger.info(f"Falling back to creating new file")
                        # Fallback: create new file
                        default_filename = f"{table_name}_data.parquet"
                        full_path = f"{partition_path}{default_filename}"
                        wr.s3.to_parquet(
                            df=df,
                            path=f"s3://{self.parquet_bucket}/{full_path}",
                            dataset=False,
                            boto3_session=boto3_session
                        )
                else:
                    # No files exist - create new file with default filename
                    default_filename = f"{table_name}_data.parquet"
                    full_path = f"{partition_path}{default_filename}"
                    logger.info(f"Creating new file: {full_path}")
                    
                    wr.s3.to_parquet(
                        df=df,
                        path=f"s3://{self.parquet_bucket}/{full_path}",
                        dataset=False,  # Single file, not dataset
                        boto3_session=boto3_session
                    )
                logger.info(f"Parquet data successfully uploaded!")
                logger.info(f"Partition path: {partition_path}")
                logger.info(f"Uploaded {df.shape[0]} rows to {table_name} table")
                logger.info(f"Final S3 location: s3://{self.parquet_bucket}/{partition_path}")
                
                logger.info(f"Successfully converted CSV to parquet: {partition_path}")
                # Append success status
                try:
                    if upload_id and lender_id:
                        await self.append_csv_upload_status(
                            lender_id=lender_id,
                            status_record={
                                'upload_id': str(upload_id),
                                'csv_type': str(csv_type),
                                'file_name': str(file_path_on_s3),
                                'original_filename': original_filename,
                                'status': 'success',
                                'failure_reason': None,
                                'created_at': datetime.utcnow().isoformat(),
                                'updated_at': datetime.utcnow().isoformat()
                            }
                        )
                except Exception as e:
                    logger.warning(f"Failed to append success status for upload {upload_id}: {e}")
                return True
                
            finally:
                # Clean up temporary file
                try:
                    os.unlink(temp_csv_path)
                except Exception as e:
                    logger.warning(f"Failed to clean up temporary file: {e}")
                    
        except Exception as e:
            logger.error(f"Failed to process CSV to parquet: {e}")
            # Append failed status
            try:
                if message_data.get('upload_id') and message_data.get('lender_id'):
                    await self.append_csv_upload_status(
                        lender_id=message_data['lender_id'],
                        status_record={
                            'upload_id': str(message_data['upload_id']),
                            'csv_type': str(message_data.get('csv_type')),
                            'file_name': str(message_data.get('file_path_on_s3')),
                            'original_filename': message_data.get('original_filename'),
                            'status': 'failed',
                            'failure_reason': str(e),
                            'created_at': datetime.utcnow().isoformat(),
                            'updated_at': datetime.utcnow().isoformat()
                        }
                    )
            except Exception as e2:
                logger.warning(f"Failed to append failed status for CSV upload: {e2}")
            return False

    async def append_csv_upload_status(self, lender_id: str, status_record: Dict[str, Any]) -> bool:
        """
        Append a status record to the csv_uploads parquet table for the given lender.
        """
        try:
            import pandas as pd
            df = pd.DataFrame([status_record])
            return await self._process_dataframe_to_parquet('csv_uploads', lender_id, df)
        except Exception as e:
            logger.error(f"Failed to append csv_uploads status: {e}")
            return False

    async def read_csv_upload_status(self, lender_id: str, csv_type: Optional[str] = None, limit: int = 20) -> list[dict]:
        """
        Read latest csv_uploads status records for a lender from parquet storage.
        Returns the latest record per upload_id ordered by updated_at desc.
        """
        try:
            import boto3
            import pandas as pd
            # Prefix for lender partition
            prefix = f"csv_uploads/lender_id={lender_id}/"
            boto3_session = boto3.Session(
                aws_access_key_id=os.getenv("AWS_S3_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY_ID"),
                aws_secret_access_key=os.getenv("AWS_S3_SECRET_ACCESS_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY"),
                region_name=self.region_name
            )
            # Add endpoint_url for MinIO support
            endpoint_url = os.getenv("AWS_ENDPOINT_URL")
            wr_config = {}
            if endpoint_url:
                wr_config["endpoint_url"] = endpoint_url
            # List objects under the lender partition
            try:
                file_keys = wr.s3.list_objects(
                    f"s3://{self.parquet_bucket}/{prefix}",
                    boto3_session=boto3_session,
                    **wr_config
                )
            except Exception:
                return []
            # Keep only data files
            data_files = [k for k in file_keys if k.endswith("csv_uploads_data.parquet")]
            if not data_files:
                return []
            # Read and concatenate
            df_list = []
            for key in data_files:
                try:
                    part_df = wr.s3.read_parquet(path=key, boto3_session=boto3_session)
                    df_list.append(part_df)
                except Exception:
                    continue
            if not df_list:
                return []
            df_all = pd.concat(df_list, ignore_index=True)
            # Optional filter by csv_type
            if csv_type and 'csv_type' in df_all.columns:
                df_all = df_all[df_all['csv_type'] == csv_type]
            if df_all.empty:
                return []
            # Ensure updated_at is datetime
            if 'updated_at' in df_all.columns:
                try:
                    df_all['updated_at'] = pd.to_datetime(df_all['updated_at'], errors='coerce')
                except Exception:
                    pass
            # Pick latest per upload_id
            if 'upload_id' in df_all.columns and 'updated_at' in df_all.columns:
                df_all = df_all.sort_values('updated_at').groupby('upload_id', as_index=False).tail(1)
            # Sort desc and limit
            if 'updated_at' in df_all.columns:
                df_all = df_all.sort_values('updated_at', ascending=False)
            df_all = df_all.head(limit)
            # Select fields
            fields = ['upload_id','csv_type','file_name','original_filename','status','failure_reason','created_at','updated_at']
            present = [c for c in fields if c in df_all.columns]
            return df_all[present].to_dict(orient='records')
        except Exception as e:
            logger.error(f"Failed to read csv_uploads status: {e}")
            return []
    
    async def get_lender_by_id(self, lender_id: str) -> Optional[Dict[str, Any]]:
        """
        Get lender data by lender_id from parquet storage.
        
        Args:
            lender_id: The lender ID to look up
            
        Returns:
            Lender record as dictionary with startup_id, or None if not found
        """
        try:
            import boto3
            # Prefix for lender partition - search recursively
            # FIX: Ensure trailing slash for prefix-based listing
            prefix = f"lenders/lender_id={lender_id}/"
            
            boto3_session = boto3.Session(
                aws_access_key_id=os.getenv("AWS_S3_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY_ID"),
                aws_secret_access_key=os.getenv("AWS_S3_SECRET_ACCESS_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY"),
                region_name=self.region_name
            )
            
            # Support for MinIO/LocalStack
            endpoint_url = os.getenv("AWS_ENDPOINT_URL")
            wr_config = {}
            if endpoint_url:
                wr_config["endpoint_url"] = endpoint_url
                logger.info(f"Using endpoint_url for awswrangler: {endpoint_url}")
            
            search_path = f"s3://{self.parquet_bucket}/{prefix}"
            logger.info(f"Searching for lender data at: {search_path}")
            
            # List objects under the lender partition
            try:
                # awswrangler uses global wr.config.s3_endpoint_url if set
                file_keys = wr.s3.list_objects(
                    search_path,
                    boto3_session=boto3_session
                )
                logger.info(f"Found {len(file_keys)} keys for lender {lender_id}: {file_keys}")
            except Exception as e:
                logger.warning(f"Error listing objects for lender {lender_id}: {e}")
                import traceback
                logger.warning(traceback.format_exc())
                return None
            # Keep only data files
            data_files = [k for k in file_keys if k.endswith(".parquet")]
            if not data_files:
                logger.warning(f"No parquet files found for lender_id={lender_id}")
                return None
                
            logger.info(f"Reading first available parquet file: {data_files[0]}")
            # Read the first data file (lenders should have one record per lender_id)
            try:
                # awswrangler uses global wr.config.s3_endpoint_url if set
                df = wr.s3.read_parquet(path=data_files[0], boto3_session=boto3_session)
                if df.empty:
                    logger.warning(f"Empty lender data for lender_id={lender_id}")
                    return None
                # Filter by lender_id to be sure
                if 'lender_id' in df.columns:
                    df = df[df['lender_id'] == lender_id]
                if df.empty:
                    logger.warning(f"Lender {lender_id} not found in filtered data")
                    return None
                # Get the first (should be only) record
                lender_record = df.iloc[0].to_dict()
                logger.info(f"Successfully retrieved lender record for {lender_id}")
                return lender_record
            except Exception as e:
                logger.error(f"Failed to read lender data: {e}")
                return None
        except Exception as e:
            logger.error(f"Failed to get lender by id: {e}")
            return None
    
    def _convert_date_columns(self, df: pd.DataFrame, table_name: str) -> pd.DataFrame:
        """
        Convert date columns to proper datetime types to avoid binary storage in parquet
        
        Args:
            df: DataFrame to process
            table_name: Name of the table to determine which columns are dates
            
        Returns:
            DataFrame with properly typed date columns
        """
        # Define date columns for each table type
        date_column_mappings = {
            'borrowers': {
                # borrowers typically don't have date columns other than created_at
            },
            'loans': {
                'origination_date': '%Y-%m-%d',
                'maturity_date': '%Y-%m-%d',
            },
            'payments': {
                'payment_date': '%Y-%m-%d',
                'due_date': '%Y-%m-%d',
            },
            'scheduled_repayment': {
                'scheduled_instalment_date': '%Y-%m-%d',
            },
            'collateral': {
                'valuation_date': '%Y-%m-%d',
            },
            'collateral_valuation': {
                'valuation_date': '%Y-%m-%d',
            }
        }
        
        # Get date columns for this table
        date_columns = date_column_mappings.get(table_name, {})
        
        logger.info(f"Converting date columns for {table_name}: {list(date_columns.keys())}")
        
        # Convert each date column
        for column, date_format in date_columns.items():
            if column in df.columns:
                try:
                    logger.info(f"Converting column '{column}' to string format for Athena compatibility")
                    # Convert to datetime first to validate, then back to string for Athena
                    temp_datetime = pd.to_datetime(df[column], format=date_format, errors='coerce')
                    
                    # Check for any conversion failures
                    null_count = temp_datetime.isnull().sum()
                    if null_count > 0:
                        logger.warning(f"Failed to convert {null_count} values in column '{column}' - they will be stored as NULL")
                    
                    # Convert back to string format for Athena compatibility (YYYY-MM-DD)
                    df[column] = temp_datetime.dt.strftime('%Y-%m-%d')
                    # Handle NaT values by replacing them with None
                    df[column] = df[column].replace('NaT', None)
                    
                    logger.info(f"Successfully converted column '{column}' to string format (YYYY-MM-DD) for Athena")
                    
                except Exception as e:
                    logger.warning(f"Failed to convert column '{column}' to datetime: {e}")
                    # If conversion fails, try a more flexible approach
                    try:
                        df[column] = pd.to_datetime(df[column], errors='coerce', infer_datetime_format=True)
                        logger.info(f"Successfully converted column '{column}' using inferred format")
                    except Exception as e2:
                        logger.error(f"Failed to convert column '{column}' even with inferred format: {e2}")
            else:
                logger.debug(f"Column '{column}' not found in DataFrame - skipping conversion")
        
        return df
    
    def _map_column_names(self, df: pd.DataFrame, table_name: str) -> pd.DataFrame:
        """
        Map CSV column names to match Athena schema expectations
        
        Args:
            df: DataFrame to process
            table_name: Name of the table to determine column mappings
            
        Returns:
            DataFrame with properly mapped column names
        """
        # Define column name mappings for each table
        column_mappings = {
            'loans': {
                'loan_use': 'loan_purpose',
                'currency': 'loan_currency',
                # Add any other mappings as needed
            },
            'borrowers': {
                # Add borrowers mappings if needed
            },
            'payments': {
                # Add payments mappings if needed  
            },
            'scheduled_repayment': {
                # Add scheduled_repayment mappings if needed
            },
            'collateral': {
                # Add collateral mappings if needed
            },
            'collateral_valuation': {
                # Add collateral_valuation mappings if needed
            }
        }
        
        # Get mappings for this table
        mappings = column_mappings.get(table_name, {})
        
        if mappings:
            logger.info(f"Applying column mappings for {table_name}: {mappings}")
            # Rename columns
            df = df.rename(columns=mappings)
            logger.info(f"Columns after mapping: {list(df.columns)}")
        else:
            logger.info(f"No column mappings defined for {table_name}")
        
        return df
    
    def _ensure_id_fields_as_strings(self, df: pd.DataFrame, table_name: str) -> pd.DataFrame:
        """
        Ensure all ID fields are cast to strings for consistency
        
        Args:
            df: DataFrame to process
            table_name: Name of the table for ID field identification
            
        Returns:
            DataFrame with ID fields as strings
        """
        try:
            # Define ID fields for each table
            id_fields = {
                'borrowers': ['borrower_id', 'lender_id'],
                'loans': ['loan_id', 'borrower_id', 'originator_id', 'predecessor_loan_id', 'lender_id'],
                'loan_updates': ['loan_id', 'borrower_id', 'originator_id', 'predecessor_loan_id', 'lender_id'],
                'scheduled_repayments': ['loan_id', 'lender_id'],
                'collateral': ['collateral_id', 'loan_id', 'lender_id'],
                'collateral_valuations': ['collateral_id', 'lender_id'],
                'payments': ['payment_id', 'loan_id', 'lender_id'],
                'payment_cancellations': ['cancellation_id', 'payment_id', 'lender_id'],
                'api_keys': ['lender_id'],
                'csv_uploads': ['upload_id', 'lender_id']
            }
            
            # Get ID fields for this table
            table_id_fields = id_fields.get(table_name, [])
            
            if not table_id_fields:
                logger.info(f"No ID fields defined for table {table_name}")
                return df
            
            # Cast ID fields to strings
            for field in table_id_fields:
                if field in df.columns:
                    # Convert to string, handling NaN values
                    df[field] = df[field].astype(str)
                    logger.info(f"Cast {field} to string for {table_name} table")
                else:
                    logger.debug(f"Field {field} not found in {table_name} table")
            
            return df
            
        except Exception as e:
            logger.warning(f"Failed to cast ID fields to strings: {e}")
            return df
    
    def _ensure_athena_compatible_types(self, df: pd.DataFrame, table_name: str) -> pd.DataFrame:
        """
        Ensure DataFrame has data types compatible with Athena schema
        This method ensures JSON/bulk JSON endpoints produce the same data types as CSV endpoints
        NOTE: ID fields should already be converted to strings by _ensure_id_fields_as_strings
        
        Args:
            df: DataFrame to process
            table_name: Name of the table
            
        Returns:
            DataFrame with Athena-compatible data types
        """
        logger.info(f"Ensuring Athena-compatible data types for {table_name}")
        
        # Define ID fields that should remain as strings (already converted)
        id_fields = {
            'borrowers': ['borrower_id', 'lender_id'],
            'loans': ['loan_id', 'borrower_id', 'originator_id', 'predecessor_loan_id', 'lender_id'],
            'loan_updates': ['loan_id', 'borrower_id', 'originator_id', 'predecessor_loan_id', 'lender_id'],
            'scheduled_repayments': ['loan_id', 'lender_id'],
            'collateral': ['collateral_id', 'loan_id', 'lender_id'],
            'collateral_valuations': ['collateral_id', 'lender_id'],
            'payments': ['payment_id', 'loan_id', 'lender_id'],
            'payment_cancellations': ['cancellation_id', 'payment_id', 'lender_id'],
            'api_keys': ['lender_id']
        }
        
        # Get ID fields for this table
        table_id_fields = id_fields.get(table_name, [])
        
        # Define expected data types for each table (excluding ID fields)
        type_mappings = {
            'borrowers': {
                'borrower_type': 'string',
                'gender': 'string',
                'age': 'bigint',
                'location_details': 'string',
                'location_city': 'string',
                'location_state_province': 'double',
                'location_country': 'string',
                'borrower_name': 'double',
                'education_level': 'string',
                'occupation': 'string',
                'num_dependents': 'bigint',
                'income_amount': 'double',
                'income_currency': 'string',
                'created_at': 'string'
            },
            'loans': {
                'product_type': 'string',
                'origination_date': 'string',
                'loan_amount': 'double',
                'maturity_date': 'string',
                'loan_currency': 'string',
                'origination_fee_amount': 'double',
                'repayment_profile': 'string',
                'loan_status': 'string',
                'loan_grade': 'string',
                'loan_purpose': 'string',
                'interest_rate': 'double',
                'credit_bureau_score': 'bigint',
                'internal_score': 'double',
                'total_loan_write_off_amount': 'bigint',
                'effective_date': 'string',
                'created_at': 'string'
            },
            'loan_updates': {
                'product_type': 'string',
                'origination_date': 'string',
                'loan_amount': 'double',
                'maturity_date': 'string',
                'loan_currency': 'string',
                'origination_fee_amount': 'double',
                'repayment_profile': 'string',
                'loan_status': 'string',
                'loan_grade': 'string',
                'loan_purpose': 'string',
                'interest_rate': 'double',
                'credit_bureau_score': 'bigint',
                'internal_score': 'double',
                'total_loan_write_off_amount': 'bigint',
                'effective_date': 'string',
                'created_at': 'string'
            },
            'scheduled_repayments': {
                'scheduled_instalment_date': 'string',
                'scheduled_principal': 'double',
                'scheduled_interest': 'double',
                'scheduled_fees': 'bigint',
                'scheduled_vat': 'double',
                'valid': 'string',
                'created_at': 'string'
            },
            'collateral': {
                'collateral_type': 'string',
                'additional_info': 'string',
                'created_at': 'string'
            },
            'collateral_valuations': {
                'valuation_date': 'string',
                'collateral_value': 'double',
                'valuation_method': 'string',
                'valuator_name': 'string',
                'created_at': 'string'
            },
            'payment_cancellations': {
                'actual_payment_date': 'string',
                'reason': 'string',
                'cancelled_at': 'string',
                'request_id': 'string'
            },
            'api_keys': {
                'encrypted_api_key': 'string',
                'is_active': 'string',
                'created_at': 'string'
            },
            'csv_uploads': {
                'upload_id': 'string',
                'csv_type': 'string',
                'file_name': 'string',
                'original_filename': 'string',
                'status': 'string',
                'failure_reason': 'string',
                'created_at': 'string',
                'updated_at': 'string'
            }
        }
        
        # Get type mapping for this table
        table_types = type_mappings.get(table_name, {})
        
        if not table_types:
            logger.warning(f"No type mapping defined for table {table_name}")
            return df
        
        logger.info(f"Applying type conversions for {table_name}")
        
        # Log which ID fields will be preserved as strings
        if table_id_fields:
            logger.info(f"ID fields preserved as strings: {table_id_fields}")
        
        # Apply type conversions (excluding ID fields which should remain as strings)
        for column, expected_type in table_types.items():
            if column in df.columns:
                # Skip ID fields - they should already be strings
                if column in table_id_fields:
                    logger.info(f"Skipping ID field {column} - keeping as string")
                    continue
                    
                try:
                    current_type = str(df[column].dtype)
                    logger.info(f"Converting {column}: {current_type} → {expected_type}")
                    
                    if expected_type == 'string':
                        # Convert to string, handling None/NaN values
                        df[column] = df[column].astype(str)
                        # Replace 'nan' and 'None' with None for proper NULL handling
                        df[column] = df[column].replace(['nan', 'None', 'null'], None)
                        
                    elif expected_type in ['int64', 'bigint']:
                        # Convert to int64/bigint, handling None/NaN values
                        df[column] = pd.to_numeric(df[column], errors='coerce').astype('Int64')  # pandas nullable integer
                        
                    elif expected_type in ['float64', 'double']:
                        # Convert to float64/double, handling None/NaN values
                        df[column] = pd.to_numeric(df[column], errors='coerce').astype('float64')
                        
                    else:
                        logger.warning(f"Unknown expected type: {expected_type} for column {column}")
                        
                except Exception as e:
                    logger.warning(f"Failed to convert column {column} to {expected_type}: {e}")
                    # Keep original type if conversion fails
            else:
                logger.debug(f"Column {column} not found in DataFrame - skipping type conversion")
        
        # Log final data types
        logger.info(f"Final data types for {table_name}:")
        for col, dtype in df.dtypes.items():
            logger.info(f"   {col}: {dtype}")
        
        return df
    
    def _get_partition_columns(self, table_name: str, columns: list) -> list:
        """
        Determine partitioning columns based on table type
        
        Args:
            table_name: Name of the table
            columns: List of available columns
            
        Returns:
            List of columns to use for partitioning
        """
        # Hierarchical partition strategy optimized for each table type
        partition_strategies = {
            'borrowers': ['lender_id', 'year', 'month', 'day'],
            'loans': ['lender_id', 'year', 'month', 'day'],
            'payments': ['lender_id', 'year', 'month', 'day'],
            'collateral': ['lender_id', 'year', 'month', 'day'],
            'scheduled_repayment': ['lender_id', 'year', 'month', 'day'],
            'scheduled_repayments': ['lender_id', 'year', 'month', 'day'],  # Handle plural form
            'collateral_valuation': ['lender_id', 'year', 'month', 'day'],
            'api_keys': ['lender_id', 'year', 'month', 'day']
        }
        
        desired_partition_cols = partition_strategies.get(table_name, ['lender_id', 'year', 'month', 'day'])
        
        # Filter partition columns to only include those that exist in the DataFrame
        available_partition_cols = [col for col in desired_partition_cols if col in columns]
        
        logger.info(f"Using hierarchical partition columns for {table_name}: {available_partition_cols}")
        return available_partition_cols
    
    def _create_parquet_path(self, table_name: str, lender_id: str, startup_id: str) -> str:
        """
        Create parquet file path for automatic partitioning
        
        Args:
            table_name: Name of the table
            lender_id: Lender ID
            startup_id: Startup ID (kept for backward compatibility but not used in path)
            
        Returns:
            S3 key for parquet file
        """
        # Simple structure: {table_name}/
        # awswrangler will handle partitioning automatically
        return f"{table_name}"
    
    async def start_worker(self):
        """
        Start the parquet queue worker to continuously listen for messages
        """
        if not self.queue_url:
            logger.error("PARQUET_SQS_QUEUE_URL not configured - worker cannot start")
            return
        
        logger.info(f"Starting parquet queue worker for queue: {self.queue_url}")
        
        while True:
            try:
                # Receive messages from queue (one at a time)
                async with self._get_sqs_client() as sqs:
                    response = await sqs.receive_message(
                        QueueUrl=self.queue_url,
                        MaxNumberOfMessages=1,
                        WaitTimeSeconds=20,
                        MessageAttributeNames=['All']
                    )
                    
                    messages = response.get('Messages', [])

                    if messages:
                        # Since MaxNumberOfMessages=1, we should only get one message
                        message = messages[0]
                        logger.info(f"Received 1 message from parquet queue")
                        logger.info(f"Message ID: {message.get('MessageId', 'Unknown')}")
                        
                        try:
                            # Parse message body
                            message_body = json.loads(message['Body'])
                            message_type = message_body.get('type')
                            table_name = message_body.get('table_name', 'Unknown')
                            lender_id = message_body.get('lender_id', 'Unknown')
                            
                            logger.info(f"Processing message:")
                            logger.info(f"  Type: {message_type}")
                            logger.info(f"  Table: {table_name}")
                            logger.info(f"  Lender ID: {lender_id}")
                            logger.info(f"  File: {message_body.get('file_path_on_s3', 'Unknown')}")
                            
                            # Process based on message type
                            if message_type == 'csv':
                                logger.info("🔄 Starting CSV to Parquet conversion...")
                                success = await self.process_csv_to_parquet(message_body)
                                if success:
                                    # Delete message after successful processing
                                    await sqs.delete_message(
                                        QueueUrl=self.queue_url,
                                        ReceiptHandle=message['ReceiptHandle']
                                    )
                                    logger.info("✅ CSV message processed and deleted successfully")
                                else:
                                    logger.error("❌ Failed to process CSV message - keeping in queue for retry")
                            elif message_type in ['json', 'bulk']:
                                logger.info(f"🔄 Starting JSON to Parquet conversion for {message_type} message...")
                                success = await self.process_json_to_parquet(message_body)
                                if success:
                                    # Delete message after successful processing
                                    await sqs.delete_message(
                                        QueueUrl=self.queue_url,
                                        ReceiptHandle=message['ReceiptHandle']
                                    )
                                    logger.info(f"✅ {message_type} message processed and deleted successfully")
                                else:
                                    logger.error(f"❌ Failed to process {message_type} message - keeping in queue for retry")
                            elif message_type == 'loan_adjust':
                                logger.info("🔄 Starting Loan Adjustment to Parquet conversion...")
                                success = await self.process_loan_adjustment_to_parquet(message_body)
                                if success:
                                    # Delete message after successful processing
                                    await sqs.delete_message(
                                        QueueUrl=self.queue_url,
                                        ReceiptHandle=message['ReceiptHandle']
                                    )
                                    logger.info("Loan adjustment message processed and deleted successfully")
                                else:
                                    logger.error("Failed to process loan adjustment message - keeping in queue for retry")
                            else:
                                logger.warning(f"Unknown message type: {message_type} - deleting message")
                                await sqs.delete_message(
                                    QueueUrl=self.queue_url,
                                    ReceiptHandle=message['ReceiptHandle']
                                )
                                
                        except json.JSONDecodeError as e:
                            logger.error(f"Failed to parse message body: {e}")
                            logger.error(f"Raw message body: {message.get('Body', 'N/A')}")
                        except Exception as e:
                            logger.error(f"Error processing message: {e}")
                            logger.exception("Full error details:")
                    else:
                        logger.info("No messages received from queue - waiting...")
                        
            except Exception as e:
                logger.error(f"Error in worker loop: {e}")
                await asyncio.sleep(5)  # Wait before retrying
    
    async def is_enabled(self) -> bool:
        """Check if parquet queue is enabled"""
        return bool(self.queue_url)

    async def delete_all_objects(self) -> int:
        """
        Delete all objects in the configured parquet S3 bucket.
        Useful for resetting the demo environment.
        """
        deleted_count = 0
        try:
            async with self._get_s3_client() as s3_client:
                continuation_token = None
                while True:
                    list_kwargs = {'Bucket': self.parquet_bucket}
                    if continuation_token:
                        list_kwargs['ContinuationToken'] = continuation_token
                    
                    response = await s3_client.list_objects_v2(**list_kwargs)
                    if 'Contents' in response:
                        objects_to_delete = [{'Key': obj['Key']} for obj in response['Contents']]
                        if objects_to_delete:
                            await s3_client.delete_objects(
                                Bucket=self.parquet_bucket,
                                Delete={'Objects': objects_to_delete}
                            )
                            deleted_count += len(objects_to_delete)
                    
                    if not response.get('IsTruncated'):
                        break
                    continuation_token = response.get('NextContinuationToken')
                
                logger.info(f"Successfully deleted {deleted_count} objects from s3://{self.parquet_bucket}")
                return deleted_count
        except Exception as e:
            logger.error(f"Failed to delete all objects from parquet bucket: {str(e)}")
            raise

# Global parquet queue service instance
parquet_queue_service = ParquetQueueService()
