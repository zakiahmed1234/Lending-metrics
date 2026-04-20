from typing import Dict, Any, Union, List, Optional
from datetime import date, datetime
import logging
from pydantic import ValidationError

from app.schemas.loan import LoanCreateWithScheduleAndCollateral
from app.schemas.borrower import BorrowerCreate
from app.schemas.collateral import CollateralCreate
from app.schemas.scheduled_repayment import ScheduledRepaymentCreate
from app.schemas.payment import PaymentCreate
from app.schemas.enums import CollateralTypeEnum

logger = logging.getLogger(__name__)

class ValidationService:
    """Service for comprehensive data validation and type conversion before queue processing"""
    
    @staticmethod
    def validate_and_convert_loan_data(data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validate and convert loan data to ensure proper types before queue processing
        
        Args:
            data: Raw loan data dictionary
            
        Returns:
            Converted and validated data dictionary
            
        Raises:
            ValueError: If validation fails
        """
        try:
            # Convert credit scores to strings if they are integers
            if 'credit_bureau_score' in data and data['credit_bureau_score'] is not None:
                if isinstance(data['credit_bureau_score'], int):
                    data['credit_bureau_score'] = str(data['credit_bureau_score'])
            
            if 'internal_score' in data and data['internal_score'] is not None:
                if isinstance(data['internal_score'], int):
                    data['internal_score'] = str(data['internal_score'])
            
            # Validate collateral types
            if 'collateral' in data:
                for collateral in data['collateral']:
                    if 'collateral_type' in collateral:
                        # Convert common variations to valid enum values
                        collateral_type = collateral['collateral_type']
                        if collateral_type == "Real Estate":
                            collateral['collateral_type'] = "Property"
                        elif collateral_type not in [e.value for e in CollateralTypeEnum]:
                            raise ValueError(f"Invalid collateral_type: {collateral_type}. Must be one of: {[e.value for e in CollateralTypeEnum]}")
            
            # Validate the data using Pydantic schema
            validated_data = LoanCreateWithScheduleAndCollateral(**data)
            
            # Return the validated data as dictionary
            return validated_data.model_dump(mode='json')
            
        except ValidationError as e:
            # Convert Pydantic validation errors to user-friendly messages
            error_messages = []
            for error in e.errors():
                field_path = " -> ".join(str(loc) for loc in error['loc'])
                error_messages.append(f"{field_path}: {error['msg']}")
            
            raise ValueError(f"Validation error - Check your input data: {'; '.join(error_messages)}")
        except Exception as e:
            raise ValueError(f"Data validation failed: {str(e)}")
    
    @staticmethod
    def validate_and_convert_borrower_data(data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validate and convert borrower data to ensure proper types before queue processing
        
        Args:
            data: Raw borrower data dictionary
            
        Returns:
            Converted and validated data dictionary
            
        Raises:
            ValueError: If validation fails
        """
        try:
            # Validate using Pydantic and return as dict (lender_id not expected here)
            validated_data = BorrowerCreate(**data)
            return validated_data.model_dump(mode='json')
            
        except ValidationError as e:
            # Convert Pydantic validation errors to user-friendly messages
            error_messages = []
            for error in e.errors():
                field_path = " -> ".join(str(loc) for loc in error['loc'])
                error_messages.append(f"{field_path}: {error['msg']}")
            
            raise ValueError(f"Validation error - Check your input data: {'; '.join(error_messages)}")
        except Exception as e:
            raise ValueError(f"Data validation failed: {str(e)}")
    
    @staticmethod
    def validate_and_convert_payment_data(data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validate and convert payment data to ensure proper types before queue processing
        
        Args:
            data: Raw payment data dictionary
            
        Returns:
            Converted and validated data dictionary
            
        Raises:
            ValueError: If validation fails
        """
        try:
            # Extract lender_id before validation
            lender_id = data.pop('lender_id', None)
            
            # Validate using Pydantic
            validated_data = PaymentCreate(**data)
            result = validated_data.model_dump(mode='json')
            
            # Add lender_id back to the result
            if lender_id:
                result['lender_id'] = lender_id
            
            return result
            
        except ValidationError as e:
            # Convert Pydantic validation errors to user-friendly messages
            error_messages = []
            for error in e.errors():
                field_path = " -> ".join(str(loc) for loc in error['loc'])
                error_messages.append(f"{field_path}: {error['msg']}")
            
            raise ValueError(f"Validation error - Check your input data: {'; '.join(error_messages)}")
        except Exception as e:
            raise ValueError(f"Data validation failed: {str(e)}")
    
    @staticmethod
    def validate_bulk_loan_data(loans_data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Validate and convert bulk loan data
        
        Args:
            loans_data: List of raw loan data dictionaries
            
        Returns:
            List of converted and validated data dictionaries
            
        Raises:
            ValueError: If validation fails for any loan
        """
        validated_loans = []
        errors = []
        
        for i, loan_data in enumerate(loans_data):
            try:
                validated_loan = ValidationService.validate_and_convert_loan_data(loan_data)
                validated_loans.append(validated_loan)
            except ValueError as e:
                loan_id = loan_data.get('loan_id', f'loan_{i}')
                errors.append(f"Loan {loan_id}: {str(e)}")
        
        if errors:
            raise ValueError(f"Bulk validation failed: {'; '.join(errors)}")
        
        return validated_loans
    
    @staticmethod
    def validate_loan_schema_compatibility(data: Dict[str, Any]) -> bool:
        """
        Quick validation to check if loan data structure is compatible
        without full Pydantic validation
        
        Args:
            data: Raw loan data dictionary
            
        Returns:
            True if structure is compatible, False otherwise
        """
        required_fields = [
            'loan_id', 'borrower_id', 'product_type', 'origination_date',
            'loan_amount', 'maturity_date', 'interest_rate',
            'currency', 'lender_id', 'repayment_profile', 'loan_status',
            'loan_use'
        ]
        
        for field in required_fields:
            if field not in data:
                return False
        
        return True

# Global validation service instance
validation_service = ValidationService() 