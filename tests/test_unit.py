import pytest
from app.services.csv_validation_service import CsvValidationService
from fastapi import HTTPException

def test_validate_csv_headers_success():
    service = CsvValidationService()
    csv_content = "borrower_id,borrower_type,gender,education_level\n1,individual,male,university"
    result = service.validate_csv_headers(csv_content, "borrowers")
    assert result["valid"] is True
    assert not result["missing_required"]

def test_validate_csv_headers_missing_required():
    service = CsvValidationService()
    # Missing 'gender'
    csv_content = "borrower_id,borrower_type,education_level\n1,individual,university"
    result = service.validate_csv_headers(csv_content, "borrowers")
    assert result["valid"] is False
    assert "gender" in result["missing_required"]

def test_validate_csv_headers_invalid_columns():
    service = CsvValidationService()
    # 'random_col' is not in schema
    csv_content = "borrower_id,borrower_type,gender,education_level,random_col\n1,individual,male,university,extra"
    result = service.validate_csv_headers(csv_content, "borrowers")
    assert result["valid"] is False
    assert "random_col" in result["invalid_columns"]

def test_validate_csv_file_raises_exception():
    service = CsvValidationService()
    csv_content = "invalid_header\nvalue"
    with pytest.raises(HTTPException) as excinfo:
        service.validate_csv_file(csv_content, "borrowers")
    assert excinfo.value.status_code == 400

def test_get_column_mapping_suggestions():
    service = CsvValidationService()
    csv_columns = ["borrowerid", "gender_type", "edu_level"]
    suggestions = service.get_column_mapping_suggestions(csv_columns, "borrowers")
    # 'borrowerid' should match 'borrower_id'
    assert suggestions.get("borrowerid") == "borrower_id"

def test_all_tables_supported():
    service = CsvValidationService()
    supported_tables = ["borrowers", "loans", "collateral", "collateral_valuation", "actual_payments", "scheduled_repayments"]
    for table in supported_tables:
        schema = service.get_expected_columns(table)
        assert "required_columns" in schema
