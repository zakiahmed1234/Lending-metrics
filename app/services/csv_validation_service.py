import csv
import io
from typing import Dict, List, Set, Optional, Union
from fastapi import HTTPException
import logging

logger = logging.getLogger(__name__)

class CsvValidationService:
    """Service for validating CSV file structures against expected table schemas"""
    
    # Define expected columns for each table based on the models
    TABLE_SCHEMAS = {
        "borrowers": {
            "required_columns": [
                "borrower_id", "borrower_type", "gender", "education_level"
            ],
            "optional_columns": [
                "age", "location_details", "location_city", "location_state_province", 
                "location_country", "borrower_name", "occupation", "num_dependents", 
                "income_amount", "income_currency"
            ]
        },
        "loans": {
            "required_columns": [
                "loan_id", "borrower_id", "product_type", "origination_date",
                "loan_amount", "maturity_date", "interest_rate", "currency",
                "repayment_profile", "loan_status", "loan_use"
            ],
            "optional_columns": [
                "originator_id", "origination_fee_amount", "predecessor_loan_id",
                "credit_bureau_score", "internal_score", "total_loan_write_off_amount",
                "loan_grade"
            ]
        },
        "collateral": {
            "required_columns": [
                "collateral_id", "loan_id", "collateral_type"
            ],
            "optional_columns": [
                "additional_info"
            ]
        },
        "collateral_valuation": {
            "required_columns": [
                "valuation_id", "collateral_id", "valuation_date",
                "collateral_value", "value_currency"
            ],
            "optional_columns": []
        },
        "actual_payments": {
            "required_columns": [
                "payment_id", "loan_id", "actual_payment_date"
            ],
            "optional_columns": [
                "actual_total_amount", "actual_principal", "actual_interest",
                "actual_fees", "actual_vat", "penalty_amount", "write_off_amount",
                "payment_notes"
            ]
        },
        "scheduled_repayments": {
            "required_columns": [
                "loan_id", "scheduled_instalment_date",
                "scheduled_principal", "scheduled_interest"
            ],
            "optional_columns": [
                "scheduled_fees", "scheduled_vat"
            ]
        }
    }
    
    def __init__(self):
        self._validate_schemas()
    
    def _validate_schemas(self):
        """Validate that all schemas are properly defined"""
        for table_name, schema in self.TABLE_SCHEMAS.items():
            if "required_columns" not in schema:
                raise ValueError(f"Schema for {table_name} missing required_columns")
            if "optional_columns" not in schema:
                raise ValueError(f"Schema for {table_name} missing optional_columns")
    
    def get_expected_columns(self, table_name: str) -> Dict[str, List[str]]:
        """
        Get expected columns for a table
        
        Args:
            table_name: Name of the table
            
        Returns:
            Dictionary with required_columns and optional_columns lists
            
        Raises:
            ValueError: If table_name is not supported
        """
        if table_name not in self.TABLE_SCHEMAS:
            raise ValueError(f"Unsupported table name: {table_name}. Supported tables: {list(self.TABLE_SCHEMAS.keys())}")
        
        return self.TABLE_SCHEMAS[table_name].copy()
    
    def get_all_valid_columns(self, table_name: str) -> Set[str]:
        """
        Get all valid columns (required + optional) for a table
        
        Args:
            table_name: Name of the table
            
        Returns:
            Set of all valid column names
        """
        schema = self.get_expected_columns(table_name)
        return set(schema["required_columns"] + schema["optional_columns"])
    
    def validate_csv_headers(
        self, 
        csv_content: Union[str, bytes], 
        table_name: str,
        strict_mode: bool = False
    ) -> Dict[str, Union[bool, List[str], str]]:
        """
        Validate CSV headers against expected table schema
        
        Args:
            csv_content: CSV content as string or bytes
            table_name: Name of the target table
            strict_mode: If True, only allows exact match of required columns
            
        Returns:
            Dictionary with validation results:
            {
                "valid": bool,
                "missing_required": List[str],
                "invalid_columns": List[str],
                "csv_columns": List[str],
                "error_message": str
            }
        """
        try:
            # Convert bytes to string if needed
            if isinstance(csv_content, bytes):
                csv_content = csv_content.decode('utf-8')
            
            # Read CSV headers
            csv_reader = csv.reader(io.StringIO(csv_content))
            csv_headers = next(csv_reader, [])
            
            if not csv_headers:
                return {
                    "valid": False,
                    "missing_required": [],
                    "invalid_columns": [],
                    "csv_columns": [],
                    "error_message": "CSV file is empty or has no headers"
                }
            
            # Normalize headers (strip whitespace, convert to lowercase for comparison)
            csv_columns = [col.strip() for col in csv_headers]
            csv_columns_lower = [col.lower() for col in csv_columns]
            
            # Get expected schema
            schema = self.get_expected_columns(table_name)
            required_columns = schema["required_columns"]
            all_valid_columns = self.get_all_valid_columns(table_name)
            all_valid_columns_lower = {col.lower() for col in all_valid_columns}
            
            # Check for missing required columns
            missing_required = []
            for req_col in required_columns:
                if req_col.lower() not in csv_columns_lower:
                    missing_required.append(req_col)
            
            # Check for invalid columns (columns not in schema)
            invalid_columns = []
            for csv_col in csv_columns:
                if csv_col.lower() not in all_valid_columns_lower:
                    invalid_columns.append(csv_col)
            
            # Generate error message if validation fails
            error_message = ""
            is_valid = len(missing_required) == 0 and len(invalid_columns) == 0
            
            if not is_valid:
                error_parts = []
                if missing_required:
                    error_parts.append(f"Missing required columns: {', '.join(missing_required)}")
                if invalid_columns:
                    error_parts.append(f"Invalid columns: {', '.join(invalid_columns)}")
                error_message = ". ".join(error_parts)
            
            return {
                "valid": is_valid,
                "missing_required": missing_required,
                "invalid_columns": invalid_columns,
                "csv_columns": csv_columns,
                "error_message": error_message
            }
            
        except Exception as e:
            logger.error(f"Error validating CSV headers: {str(e)}")
            return {
                "valid": False,
                "missing_required": [],
                "invalid_columns": [],
                "csv_columns": [],
                "error_message": f"Error reading CSV file: {str(e)}"
            }
    
    def validate_csv_file(
        self, 
        file_content: Union[str, bytes], 
        table_name: str,
        strict_mode: bool = False
    ) -> None:
        """
        Validate CSV file and raise HTTPException if validation fails
        
        Args:
            file_content: CSV content as string or bytes
            table_name: Name of the target table
            strict_mode: If True, only allows exact match of required columns
            
        Raises:
            HTTPException: If validation fails with detailed error message
        """
        validation_result = self.validate_csv_headers(file_content, table_name, strict_mode)
        
        if not validation_result["valid"]:
            schema = self.get_expected_columns(table_name)
            
            error_detail = {
                "message": f"CSV validation failed for table '{table_name}'",
                "errors": validation_result["error_message"],
                "csv_columns": validation_result["csv_columns"],
                "expected_required_columns": schema["required_columns"],
                "expected_optional_columns": schema["optional_columns"]
            }
            
            logger.warning(f"CSV validation failed for {table_name}: {validation_result['error_message']}")
            
            raise HTTPException(
                status_code=400,
                detail=error_detail
            )
    
    def get_column_mapping_suggestions(
        self, 
        csv_columns: List[str], 
        table_name: str
    ) -> Dict[str, str]:
        """
        Suggest column mappings for CSV columns that might be close matches
        
        Args:
            csv_columns: List of CSV column names
            table_name: Name of the target table
            
        Returns:
            Dictionary mapping CSV columns to suggested table columns
        """
        all_valid_columns = self.get_all_valid_columns(table_name)
        suggestions = {}
        
        for csv_col in csv_columns:
            csv_col_clean = csv_col.lower().strip().replace('_', '').replace(' ', '')
            
            for valid_col in all_valid_columns:
                valid_col_clean = valid_col.lower().replace('_', '')
                
                # Simple fuzzy matching - if 80% of characters match
                if len(csv_col_clean) > 3 and len(valid_col_clean) > 3:
                    common_chars = sum(1 for c in csv_col_clean if c in valid_col_clean)
                    similarity = common_chars / max(len(csv_col_clean), len(valid_col_clean))
                    
                    if similarity >= 0.8:
                        suggestions[csv_col] = valid_col
                        break
        
        return suggestions 