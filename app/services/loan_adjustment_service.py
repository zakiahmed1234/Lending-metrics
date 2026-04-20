import os
import boto3
import pandas as pd
import logging
from typing import Dict, Any, Optional, List
from datetime import datetime
import awswrangler as wr

logger = logging.getLogger(__name__)

# Lazy import guard to avoid heavy imports at module import time
def _get_query_processing_worker():
    try:
        from query_processing_worker import QueryProcessingWorker
        return QueryProcessingWorker()
    except Exception as e:
        logger.warning(f"Could not import QueryProcessingWorker: {e}")
        return None

class LoanAdjustmentService:
    """Service for handling loan adjustments via Athena queries"""
    
    def __init__(self):
        self.aws_access_key_id = os.getenv('AWS_ACCESS_KEY_ID')
        self.aws_secret_access_key = os.getenv('AWS_SECRET_ACCESS_KEY')
        self.aws_region = os.getenv('AWS_REGION', 'eu-central-1')
        self.database_name = 'waafir_analytics'
        self.parquet_bucket = os.getenv('PARQUET_AWS_STORAGE_BUCKET', 'dev-waafir-parquet-storage')
        self.s3_output_location = f's3://{self.parquet_bucket}/athena-temp-results/'
        self.athena_workgroup = os.getenv('ATHENA_WORKGROUP_NAME', 'Waafir-Live-workgroup')
        
        # Initialize AWS clients
        self.athena_client = boto3.client(
            'athena',
            aws_access_key_id=self.aws_access_key_id,
            aws_secret_access_key=self.aws_secret_access_key,
            region_name=self.aws_region
        )
        
        # Support for LocalStack
        endpoint_url = os.getenv("AWS_ENDPOINT_URL")
        if endpoint_url:
            self.athena_client = boto3.client(
                'athena',
                aws_access_key_id=self.aws_access_key_id,
                aws_secret_access_key=self.aws_secret_access_key,
                region_name=self.aws_region,
                endpoint_url=endpoint_url
            )
    
    def _repair_table(self, table_name: str) -> None:
        """Run MSCK REPAIR TABLE for a specific table to refresh partitions quickly."""
        try:
            repair_query = f"MSCK REPAIR TABLE {self.database_name}.{table_name}"
            response = self.athena_client.start_query_execution(
                QueryString=repair_query,
                QueryExecutionContext={'Database': self.database_name},
                ResultConfiguration={'OutputLocation': self.s3_output_location},
                WorkGroup=self.athena_workgroup
            )
            self._wait_for_query(response['QueryExecutionId'])
            logger.info(f"Partitions repaired for table {table_name}")
        except Exception as e:
            logger.warning(f"Failed to repair partitions for {table_name}: {e}")

    def _wait_for_query(self, query_execution_id: str) -> Dict[str, Any]:
        """Wait for Athena query to complete and return results"""
        while True:
            response = self.athena_client.get_query_execution(QueryExecutionId=query_execution_id)
            state = response['QueryExecution']['Status']['State']
            
            if state in ['SUCCEEDED', 'FAILED', 'CANCELLED']:
                if state == 'FAILED':
                    error = response['QueryExecution']['Status'].get('StateChangeReason', 'Unknown error')
                    logger.error(f"Athena query failed: {error}")
                    raise Exception(f"Athena query failed: {error}")
                return response
            
            import time
            time.sleep(1)

    async def _ensure_athena_tables_current(self) -> None:
        """Ensure Athena tables (schema/partitions) are up-to-date before querying."""
        try:
            worker = _get_query_processing_worker()
            if worker is None:
                logger.info("QueryProcessingWorker not available; skipping table refresh.")
                return
            logger.info("Ensuring Athena tables and partitions are current before adjustment query...")
            ok = worker.fix_athena_partitions()
            if not ok:
                logger.warning("Failed to refresh Athena tables/partitions; proceeding anyway.")
        except Exception as e:
            logger.warning(f"Error refreshing Athena tables/partitions: {e}")
    
    async def debug_table_schema(self, table_name: str = 'loans') -> None:
        """
        Debug method to check table schema
        """
        try:
            query = f"DESCRIBE {self.database_name}.{table_name}"
            logger.info(f"Checking schema for {table_name}")
            logger.info(f"Executing query: {query}")
            
            response = self.athena_client.start_query_execution(
                QueryString=query,
                QueryExecutionContext={'Database': self.database_name},
                ResultConfiguration={'OutputLocation': self.s3_output_location},
                WorkGroup=self.athena_workgroup
            )
            
            query_execution_id = response['QueryExecutionId']
            self._wait_for_query(query_execution_id)
            
            results_response = self.athena_client.get_query_results(
                QueryExecutionId=query_execution_id,
                MaxResults=1000
            )
            
            rows = results_response.get('ResultSet', {}).get('Rows', [])
            logger.info(f"Table schema for {table_name}:")
            for row in rows:
                if row.get('Data'):
                    col_data = [col.get('VarCharValue', '') for col in row['Data']]
                    logger.info(f"   {col_data}")
                    
        except Exception as e:
            logger.error(f"Error checking table schema: {e}")

    async def get_loan_by_id(self, loan_id: str, lender_id: str) -> Optional[Dict[str, Any]]:
        """
        Get loan record by loan_id from Athena
        
        Args:
            loan_id: The loan ID to search for
            lender_id: The lender ID for partitioning
            
        Returns:
            Loan record as dictionary or None if not found
        """
        
        def _execute_and_parse() -> Optional[Dict[str, Any]]:
            logger.info(f"Searching for loan {loan_id} in lender {lender_id}")
            # Query to get the most recent loan record by effective_date
            query = f"""
            SELECT *
            FROM {self.database_name}.loans
            WHERE loan_id = '{loan_id}'
            AND lender_id = '{lender_id}'
            ORDER BY effective_date DESC
            LIMIT 1
            """
            logger.info(f"Executing Athena query: {query}")
            response = self.athena_client.start_query_execution(
                QueryString=query,
                QueryExecutionContext={'Database': self.database_name},
                ResultConfiguration={'OutputLocation': self.s3_output_location},
                WorkGroup=self.athena_workgroup
            )
            query_execution_id = response['QueryExecutionId']
            logger.info(f"🔍 Query execution ID: {query_execution_id}")
            self._wait_for_query(query_execution_id)
            results_response = self.athena_client.get_query_results(
                QueryExecutionId=query_execution_id,
                MaxResults=1000
            )
            rows = results_response.get('ResultSet', {}).get('Rows', [])
            if len(rows) <= 1:
                logger.warning(f"No loan found with ID {loan_id} for lender {lender_id}")
                return None
            columns = [col.get('VarCharValue', '') for col in rows[0]['Data']]
            logger.info(f"Columns: {columns}")
            data_row = rows[1]['Data']
            loan_data: Dict[str, Any] = {}
            for i, col in enumerate(columns):
                if i < len(data_row):
                    value = data_row[i].get('VarCharValue', '')
                    loan_data[col] = value
                else:
                    loan_data[col] = None
            logger.info(f"Found loan record: {loan_data.get('loan_id', 'Unknown')}")
            logger.info(f"Loan data keys: {list(loan_data.keys())}")
            logger.info(f"Available columns: {columns}")
            return loan_data
        
        try:
            # First attempt via Athena (fast path)
            result = _execute_and_parse()
            if result is not None:
                return result
        except Exception as e:
            logger.warning(f"First Athena query attempt failed: {e}")

        # Fallback: try reading directly from S3 parquet under the lender partition
        try:
            logger.info("Falling back to direct S3 parquet scan for loan record")
            s3_result = await self._read_loan_direct_from_s3(loan_id=loan_id, lender_id=lender_id)
            if s3_result is not None:
                # Opportunistically repair partitions for future queries
                try:
                    self._repair_table('loans')
                except Exception:
                    pass
                return s3_result
        except Exception as e:
            logger.warning(f"Direct S3 fallback failed: {e}")

        # Last resort: refresh partitions for the specific table, then retry Athena
        try:
            logger.info("Refreshing partitions for loans and retrying once...")
            self._repair_table('loans')
        except Exception as refresh_err:
            logger.warning(f"Failed to refresh Athena tables: {refresh_err}")
        try:
            return _execute_and_parse()
        except Exception as e2:
            logger.error(f"Error fetching loan from Athena after refresh: {e2}")
            logger.exception("Full error details:")
            return None

    async def _read_loan_direct_from_s3(self, loan_id: str, lender_id: str) -> Optional[Dict[str, Any]]:
        """Fallback: read parquet dataset directly from S3 under the lender partition and filter by loan_id."""
        try:
            prefix = f"s3://{self.parquet_bucket}/loans/lender_id={lender_id}/"
            logger.info(f"Reading parquet dataset directly from {prefix}")
            
            # Try to read with different options to handle data type issues
            try:
                df = wr.s3.read_parquet(path=prefix, dataset=True, ignore_columns=['year', 'month', 'day'])
            except Exception as e1:
                logger.warning(f"First read attempt failed: {e1}")
                try:
                    # Try without dataset=True
                    df = wr.s3.read_parquet(path=prefix, ignore_columns=['year', 'month', 'day'])
                except Exception as e2:
                    logger.warning(f"Second read attempt failed: {e2}")
                    # Try with minimal options
                    df = wr.s3.read_parquet(path=prefix)
            
            if df is None or df.empty:
                logger.info("No parquet data found for lender partition during fallback")
                return None
            
            logger.info(f"Read {len(df)} rows from S3")
            logger.info(f"Columns: {list(df.columns)}")
            
            # Filter by loan_id
            df = df[df['loan_id'] == loan_id]
            if df.empty:
                logger.info("Loan not found in lender partition during fallback")
                return None
            
            # Prefer the most recent by effective_date if present, else by created_at
            sort_cols = [col for col in ['effective_date', 'created_at'] if col in df.columns]
            if sort_cols:
                try:
                    df = df.sort_values(by=sort_cols, ascending=False)
                except Exception:
                    pass
            
            latest = df.iloc[0].to_dict()
            logger.info(f"Fallback found loan record: {latest.get('loan_id')}")
            
            # Convert any non-serializable types to strings
            for k, v in list(latest.items()):
                if not isinstance(v, (str, int, float, bool)) and v is not None:
                    latest[k] = str(v)
            
            return latest
        except Exception as e:
            logger.error(f"Error in direct S3 fallback: {e}")
            logger.exception("Full S3 fallback error details:")
            return None
    
    async def create_adjusted_loan_record(
        self, 
        original_loan: Dict[str, Any], 
        modified_fields: Dict[str, Any],
        lender_id: str,
        effective_date: str
    ) -> Dict[str, Any]:
        """
        Create adjusted loan record with updated fields
        
        Args:
            original_loan: Original loan record from Athena
            modified_fields: Fields to update
            lender_id: Lender ID
            effective_date: New effective date for the adjustment
            
        Returns:
            Updated loan record
        """
        try:
            logger.info(f"Creating adjusted loan record for {original_loan.get('loan_id', 'Unknown')}")
            
            # Start with original loan data
            adjusted_loan = original_loan.copy()
            
            # Update with modified fields
            for field, value in modified_fields.items():
                if value is not None and field in adjusted_loan:
                    adjusted_loan[field] = str(value)  # Convert to string for consistency
                    logger.info(f"Updated {field}: {original_loan.get(field, 'None')} → {value}")
            
            # Update effective_date to current timestamp (always add this field)
            current_timestamp = datetime.now().isoformat()
            adjusted_loan['effective_date'] = current_timestamp
            logger.info(f"Set effective_date: {current_timestamp}")
            
            # Ensure lender_id is present
            adjusted_loan['lender_id'] = lender_id
            
            # Add current timestamp for created_at
            adjusted_loan['created_at'] = current_timestamp
            
            # Add partitioning columns
            current_date = datetime.now()
            adjusted_loan['year'] = str(current_date.year)
            adjusted_loan['month'] = str(current_date.month)
            adjusted_loan['day'] = str(current_date.day)
            
            logger.info(f"Adjusted loan record created")
            logger.info(f"Updated fields: {list(modified_fields.keys())}")
            
            return adjusted_loan
            
        except Exception as e:
            logger.error(f"Error creating adjusted loan record: {e}")
            logger.exception("Full error details:")
            raise
    
    async def adjust_loan(
        self, 
        loan_id: str, 
        lender_id: str, 
        adjustment_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Main method to adjust a loan
        
        Args:
            loan_id: Loan ID to adjust
            lender_id: Lender ID
            adjustment_data: Adjustment request data
            
        Returns:
            Result of the adjustment operation
        """
        try:
            logger.info(f"Starting loan adjustment for {loan_id}")
            
            # Get original loan record
            original_loan = await self.get_loan_by_id(loan_id, lender_id)
            if not original_loan:
                raise ValueError(f"Loan {loan_id} not found for lender {lender_id}")
            
            # Extract modified fields and schedule
            modified_fields = adjustment_data.get('modified_fields', {})
            modified_schedule = adjustment_data.get('modified_schedule', [])
            
            # Validate that at least one type of modification is provided
            if not modified_fields and not modified_schedule:
                raise ValueError("No modifications provided (neither modified_fields nor modified_schedule)")
            
            result = {
                'success': True,
                'loan_id': loan_id,
                'update_id': adjustment_data.get('update_id'),
                'modified_fields': [],
                'schedule_modifications': {
                    'deleted_repayments': [],
                    'added_repayments': [],
                    'errors': []
                }
            }
            
            # Process loan field modifications
            if modified_fields:
                logger.info(f"Processing loan field modifications: {list(modified_fields.keys())}")
                
                # Create adjusted loan record
                adjusted_loan = await self.create_adjusted_loan_record(
                    original_loan=original_loan,
                    modified_fields=modified_fields,
                    lender_id=lender_id,
                    effective_date=adjustment_data.get('effective_date')
                )
                
                result['adjusted_loan'] = adjusted_loan
                result['modified_fields'] = list(modified_fields.keys())
            
            # Process schedule modifications
            if modified_schedule:
                logger.info(f"Processing schedule modifications: {len(modified_schedule)} items")
                
                schedule_result = await self.process_schedule_modifications(
                    loan_id, lender_id, modified_schedule
                )
                
                result['schedule_modifications'] = schedule_result
                
                # If there were errors in schedule modifications, mark as partial success
                if schedule_result['errors']:
                    result['success'] = False
                    result['error'] = f"Schedule modifications completed with errors: {schedule_result['errors']}"
            
            logger.info(f"Loan adjustment completed successfully")
            return result
            
        except Exception as e:
            logger.error(f"Loan adjustment failed: {e}")
            logger.exception("Full error details:")
            return {
                'success': False,
                'error': str(e),
                'loan_id': loan_id
            }

    async def get_scheduled_repayment_by_date(
        self, 
        loan_id: str, 
        lender_id: str, 
        scheduled_instalment_date: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get a specific scheduled repayment by loan_id and scheduled_instalment_date
        
        Args:
            loan_id: Loan ID
            lender_id: Lender ID
            scheduled_instalment_date: Scheduled instalment date
            
        Returns:
            Scheduled repayment record or None if not found
        """
        try:
            logger.info(f"Searching for scheduled repayment: loan_id={loan_id}, date={scheduled_instalment_date}")
            # Normalize date to YYYY-MM-DD to match how we store it in parquet/Athena
            try:
                if isinstance(scheduled_instalment_date, str) and len(scheduled_instalment_date) > 10:
                    scheduled_instalment_date = scheduled_instalment_date[:10]
            except Exception:
                pass
            
            query = f"""
            SELECT *
            FROM {self.database_name}.scheduled_repayments
            WHERE loan_id = '{loan_id}'
            AND lender_id = '{lender_id}'
            AND scheduled_instalment_date = '{scheduled_instalment_date}'
            AND valid = 'true'
            ORDER BY created_at DESC
            LIMIT 1
            """
            
            logger.info(f"Executing query: {query}")
            
            response = self.athena_client.start_query_execution(
                QueryString=query,
                QueryExecutionContext={'Database': self.database_name},
                ResultConfiguration={'OutputLocation': self.s3_output_location},
                WorkGroup=self.athena_workgroup
            )
            
            query_execution_id = response['QueryExecutionId']
            self._wait_for_query(query_execution_id)
            
            results_response = self.athena_client.get_query_results(
                QueryExecutionId=query_execution_id,
                MaxResults=1000
            )
            
            rows = results_response.get('ResultSet', {}).get('Rows', [])
            
            if len(rows) <= 1:  # Header row + data row
                logger.warning(f"No scheduled repayment found for loan_id={loan_id}, date={scheduled_instalment_date}")
                # Fallback: try reading directly from S3 parquet under the lender partition
                try:
                    logger.info("Falling back to direct S3 parquet scan for scheduled repayment")
                    s3_result = await self._read_scheduled_repayment_direct_from_s3(
                        loan_id=loan_id,
                        lender_id=lender_id,
                        scheduled_instalment_date=scheduled_instalment_date
                    )
                    if s3_result is not None:
                        return s3_result
                except Exception as e:
                    logger.warning(f"Direct S3 fallback for scheduled repayment failed: {e}")
                
                # Last resort: refresh partitions for the specific table, then retry
                try:
                    logger.info("Refreshing partitions for scheduled_repayments and retrying once...")
                    self._repair_table('scheduled_repayments')
                    # Retry query after refresh
                    response = self.athena_client.start_query_execution(
                        QueryString=query,
                        QueryExecutionContext={'Database': self.database_name},
                        ResultConfiguration={'OutputLocation': self.s3_output_location},
                        WorkGroup=self.athena_workgroup
                    )
                    query_execution_id = response['QueryExecutionId']
                    self._wait_for_query(query_execution_id)
                    results_response = self.athena_client.get_query_results(
                        QueryExecutionId=query_execution_id,
                        MaxResults=1000
                    )
                    rows = results_response.get('ResultSet', {}).get('Rows', [])
                    if len(rows) <= 1:
                        return None
                except Exception as e:
                    logger.warning(f"Failed to refresh/rehit scheduled_repayments: {e}")
                    return None
            
            # Parse the result
            columns = [col.get('VarCharValue', '') for col in rows[0]['Data']]
            data_row = rows[1]['Data']
            
            repayment_data = {}
            for i, col in enumerate(columns):
                if i < len(data_row):
                    value = data_row[i].get('VarCharValue', '')
                    repayment_data[col] = value
                else:
                    repayment_data[col] = None
            
            logger.info(f"Found scheduled repayment: {repayment_data.get('loan_id', 'Unknown')}")
            return repayment_data
            
        except Exception as e:
            logger.error(f"Error fetching scheduled repayment: {e}")
            logger.exception("Full error details:")
            return None

    async def _read_scheduled_repayment_direct_from_s3(
        self,
        loan_id: str,
        lender_id: str,
        scheduled_instalment_date: str
    ) -> Optional[Dict[str, Any]]:
        """Fallback: read scheduled_repayments parquet dataset directly under lender partition and filter."""
        try:
            prefix = f"s3://{self.parquet_bucket}/scheduled_repayments/lender_id={lender_id}/"
            logger.info(f"Reading scheduled_repayments dataset directly from {prefix}")
            df = wr.s3.read_parquet(path=prefix, dataset=True)
            if df is None or df.empty:
                return None
            # Normalize date
            if 'scheduled_instalment_date' in df.columns:
                try:
                    df['scheduled_instalment_date'] = pd.to_datetime(df['scheduled_instalment_date'], errors='coerce').dt.strftime('%Y-%m-%d')
                except Exception:
                    pass
            target_date = scheduled_instalment_date[:10] if isinstance(scheduled_instalment_date, str) else scheduled_instalment_date
            # Filter
            df = df[(df['loan_id'] == loan_id) & (df['scheduled_instalment_date'] == target_date) & (df.get('valid', 'true') == 'true')]
            if df.empty:
                return None
            # Prefer most recent
            sort_cols = [col for col in ['created_at'] if col in df.columns]
            if sort_cols:
                try:
                    df = df.sort_values(by=sort_cols, ascending=False)
                except Exception:
                    pass
            rec = df.iloc[0].to_dict()
            for k, v in list(rec.items()):
                if not isinstance(v, (str, int, float, bool)) and v is not None:
                    rec[k] = str(v)
            return rec
        except Exception as e:
            logger.error(f"Error in direct S3 fallback for scheduled_repayments: {e}")
            return None

    async def process_schedule_modifications(
        self, 
        loan_id: str, 
        lender_id: str, 
        modified_schedule: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Process schedule modifications (delete/add actions)
        
        Args:
            loan_id: Loan ID
            lender_id: Lender ID
            modified_schedule: List of schedule modifications
            
        Returns:
            Result of schedule modifications
        """
        try:
            logger.info(f"Processing schedule modifications for loan {loan_id}")
            logger.info(f"Schedule modifications count: {len(modified_schedule)}")
            
            results = {
                'deleted_repayments': [],
                'added_repayments': [],
                'errors': []
            }
            
            for i, modification in enumerate(modified_schedule):
                action = modification.get('action')
                logger.info(f"🔄 Processing modification {i+1}: action={action}")
                
                if action == 'delete':
                    result = await self._process_delete_action(loan_id, lender_id, modification)
                    if result['success']:
                        results['deleted_repayments'].append(result['data'])
                    else:
                        results['errors'].append(result['error'])
                        
                elif action == 'add':
                    result = await self._process_add_action(loan_id, lender_id, modification)
                    if result['success']:
                        results['added_repayments'].append(result['data'])
                    else:
                        results['errors'].append(result['error'])
                        
                else:
                    error_msg = f"Unknown action: {action}"
                    logger.error(f"{error_msg}")
                    results['errors'].append(error_msg)
            
            logger.info(f"Schedule modifications completed")
            logger.info(f"Results: {len(results['deleted_repayments'])} deleted, {len(results['added_repayments'])} added, {len(results['errors'])} errors")
            
            return results
            
        except Exception as e:
            logger.error(f"Error processing schedule modifications: {e}")
            logger.exception("Full error details:")
            return {
                'deleted_repayments': [],
                'added_repayments': [],
                'errors': [str(e)]
            }

    async def _process_delete_action(
        self, 
        loan_id: str, 
        lender_id: str, 
        modification: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Process delete action for scheduled repayment
        
        Args:
            loan_id: Loan ID
            lender_id: Lender ID
            modification: Delete modification data
            
        Returns:
            Result of delete action
        """
        try:
            scheduled_instalment_date = modification.get('scheduled_instalment_date')
            if not scheduled_instalment_date:
                return {
                    'success': False,
                    'error': 'Missing scheduled_instalment_date for delete action'
                }
            # Normalize date to YYYY-MM-DD to match Athena storage
            try:
                if len(scheduled_instalment_date) > 10:
                    scheduled_instalment_date = scheduled_instalment_date[:10]
            except Exception:
                pass
            
            # Get the original scheduled repayment
            original_repayment = await self.get_scheduled_repayment_by_date(
                loan_id, lender_id, scheduled_instalment_date
            )
            
            if not original_repayment:
                return {
                    'success': False,
                    'error': f'Scheduled repayment not found for date {scheduled_instalment_date}'
                }
            
            # Create a duplicate row with valid=false
            deleted_repayment = original_repayment.copy()
            deleted_repayment['valid'] = 'false'
            
            # Update timestamps
            current_timestamp = datetime.now().isoformat()
            deleted_repayment['created_at'] = current_timestamp
            
            # Add partitioning columns
            current_date = datetime.now()
            deleted_repayment['year'] = str(current_date.year)
            deleted_repayment['month'] = str(current_date.month)
            deleted_repayment['day'] = str(current_date.day)
            
            logger.info(f"Created delete record for scheduled repayment: {scheduled_instalment_date}")
            
            return {
                'success': True,
                'data': deleted_repayment,
                'original_date': scheduled_instalment_date
            }
            
        except Exception as e:
            logger.error(f"Error processing delete action: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    async def _process_add_action(
        self, 
        loan_id: str, 
        lender_id: str, 
        modification: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Process add action for scheduled repayment
        
        Args:
            loan_id: Loan ID
            lender_id: Lender ID
            modification: Add modification data
            
        Returns:
            Result of add action
        """
        try:
            # Create new scheduled repayment record
            # Normalize date to YYYY-MM-DD to match Athena storage
            scheduled_date = modification.get('scheduled_instalment_date')
            try:
                if isinstance(scheduled_date, str) and len(scheduled_date) > 10:
                    scheduled_date = scheduled_date[:10]
            except Exception:
                pass

            new_repayment = {
                'loan_id': loan_id,
                'lender_id': lender_id,
                'scheduled_instalment_date': scheduled_date,
                'scheduled_principal': modification.get('scheduled_principal'),
                'scheduled_interest': modification.get('scheduled_interest'),
                'scheduled_fees': modification.get('scheduled_fees'),
                'scheduled_vat': modification.get('scheduled_vat'),
                'valid': 'true'  # New records are valid by default
            }
            
            # Update timestamps
            current_timestamp = datetime.now().isoformat()
            new_repayment['created_at'] = current_timestamp
            
            # Add partitioning columns
            current_date = datetime.now()
            new_repayment['year'] = str(current_date.year)
            new_repayment['month'] = str(current_date.month)
            new_repayment['day'] = str(current_date.day)
            
            logger.info(f"Created add record for scheduled repayment: {new_repayment['scheduled_instalment_date']}")
            
            return {
                'success': True,
                'data': new_repayment
            }
            
        except Exception as e:
            logger.error(f"Error processing add action: {e}")
            return {
                'success': False,
                'error': str(e)
            }

# Global service instance
loan_adjustment_service = LoanAdjustmentService()
