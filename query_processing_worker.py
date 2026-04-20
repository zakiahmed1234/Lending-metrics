#!/usr/bin/env python3
"""
Query Processing Worker - Orchestrates table partition fixing, query execution, and S3 storage

This worker:
1. Fixes Athena table partitions
2. Executes predefined analytics queries 
3. Stores results to S3 with organized date-based structure
4. Supports easy addition of new queries
5. Runs automatically at 12:00 AM UTC daily
"""

import os
import sys
import boto3
import time
import pandas as pd
import json
import schedule
from datetime import datetime, timedelta
from dotenv import load_dotenv
from typing import Dict, List, Any, Optional
import logging
import signal
import threading

# Load environment variables
load_dotenv()

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class QueryProcessingWorker:
    """Worker for processing analytics queries and managing results"""
    
    def __init__(self):
        self.aws_access_key_id = os.getenv('AWS_ACCESS_KEY_ID')
        self.aws_secret_access_key = os.getenv('AWS_SECRET_ACCESS_KEY')
        self.aws_region = os.getenv('AWS_REGION', 'eu-central-1')
        self.database_name = 'waafir_analytics'
        self.parquet_bucket = os.getenv('PARQUET_AWS_STORAGE_BUCKET', 'dev-waafir-parquet-storage')
        self.s3_output_location = f's3://{self.parquet_bucket}/athena-temp-results/'
        self.athena_workgroup = os.getenv('ATHENA_WORKGROUP_NAME', 'Waafir-Live-workgroup')
        
        # Initialize AWS clients
        # In ECS, use IAM roles if credentials are not provided
        client_kwargs = {'region_name': self.aws_region}
        if self.aws_access_key_id and self.aws_secret_access_key:
            client_kwargs['aws_access_key_id'] = self.aws_access_key_id
            client_kwargs['aws_secret_access_key'] = self.aws_secret_access_key
        
        self.athena_client = boto3.client('athena', **client_kwargs)
        self.s3_client = boto3.client('s3', **client_kwargs)
        
        logger.info(f"Query Processing Worker initialized for database: {self.database_name}")
    
    def fix_athena_partitions(self) -> bool:
        """Fix Athena table partitions for all tables with improved error handling"""
        logger.info("Step 1: Fixing Athena table partitions....")
        
        # Define tables to create/fix
        tables_config = {
            'borrowers': {
                's3_location': f's3://{self.parquet_bucket}/borrowers/',
                'schema': """
                borrower_id string,
                borrower_type string,
                gender string,
                age bigint,
                location_details string,
                location_city string,
                location_state_province double,
                location_country string,
                borrower_name double,
                education_level string,
                occupation string,
                num_dependents bigint,
                income_amount double,
                income_currency string,
                created_at string
                """
            },
            'loans': {
                's3_location': f's3://{self.parquet_bucket}/loans/',
                'schema': """
                loan_id string,
                borrower_id string,
                product_type string,
                loan_amount double,
                loan_currency string,
                interest_rate double,
                origination_date string,
                maturity_date string,
                loan_purpose string,
                loan_status string,
                loan_grade string,
                origination_fee_amount double,
                repayment_profile string,
                originator_id string,
                predecessor_loan_id string,
                credit_bureau_score bigint,
                internal_score double,
                total_loan_write_off_amount bigint,
                effective_date string,
                created_at string
                """
            },
            'loan_updates': {
                's3_location': f's3://{self.parquet_bucket}/loan_updates/',
                'schema': """
                loan_id string,
                borrower_id string,
                product_type string,
                loan_amount double,
                loan_currency string,
                interest_rate double,
                origination_date string,
                maturity_date string,
                loan_purpose string,
                loan_status string,
                loan_grade string,
                origination_fee_amount double,
                repayment_profile string,
                originator_id string,
                predecessor_loan_id string,
                credit_bureau_score bigint,
                internal_score double,
                total_loan_write_off_amount bigint,
                effective_date string,
                created_at string
                """
            },
            'scheduled_repayments': {
                's3_location': f's3://{self.parquet_bucket}/scheduled_repayments/',
                'schema': """
                loan_id string,
                scheduled_instalment_date string,
                scheduled_principal double,
                scheduled_interest double,
                scheduled_fees bigint,
                scheduled_vat double,
                valid string,
                created_at string
                """
            },
            'collateral': {
                's3_location': f's3://{self.parquet_bucket}/collateral/',
                'schema': """
                collateral_id string,
                loan_id string,
                collateral_type string,
                additional_info string,
                created_at string
                """
            },
            'collateral_valuations': {
                's3_location': f's3://{self.parquet_bucket}/collateral_valuations/',
                'schema': """
                collateral_id string,
                valuation_date string,
                collateral_value double,
                valuation_method string,
                valuator_name string,
                created_at string
                """
            },
            'payment_cancellations': {
                's3_location': f's3://{self.parquet_bucket}/payment_cancellations/',
                'schema': """
                cancellation_id string,
                payment_id string,
                actual_payment_date string,
                reason string,
                cancelled_at string,
                request_id string
                """
            }
        }
        
        try:
            # Create database if it doesn't exist
            logger.info("Creating database if not exists...")
            create_db_query = f"CREATE DATABASE IF NOT EXISTS {self.database_name}"
            
            response = self.athena_client.start_query_execution(
                QueryString=create_db_query,
                ResultConfiguration={'OutputLocation': self.s3_output_location},
                WorkGroup=self.athena_workgroup
            )
            
            self._wait_for_query(response['QueryExecutionId'])
            logger.info("Database ready")
            
            # Track partition repair results
            partition_results = {}
            tables_processed = 0
            tables_with_partitions = 0
            
            # Process each table
            for table_name, table_config in tables_config.items():
                logger.info(f"Processing table: {table_name}")
                tables_processed += 1
                
                try:
                    # Check if table exists and has data before dropping
                    table_exists = self._check_table_exists(table_name)
                    has_data = False
                    
                    if table_exists:
                        has_data = self._check_table_has_data(table_name)
                        logger.info(f"Table {table_name} exists: {table_exists}, has data: {has_data}")
                    
                    # Only drop and recreate if table doesn't exist or has no data
                    if not table_exists or not has_data:
                        logger.info(f"Creating/recreating table: {table_name}")
                        
                        # Drop existing table if it exists
                        drop_table_query = f"DROP TABLE IF EXISTS {self.database_name}.{table_name}"
                        response = self.athena_client.start_query_execution(
                            QueryString=drop_table_query,
                            QueryExecutionContext={'Database': self.database_name},
                            ResultConfiguration={'OutputLocation': self.s3_output_location},
                            WorkGroup=self.athena_workgroup
                        )
                        self._wait_for_query(response['QueryExecutionId'])
                        
                        # Standard partitioning for all tables
                        partition_clause = """
                        lender_id string,
                        year string,
                        month string,
                        day string
                        """
                        
                        # Create new table
                        create_table_query = f"""
                        CREATE EXTERNAL TABLE {self.database_name}.{table_name} (
                            {table_config['schema']}
                        )
                        PARTITIONED BY (
                            {partition_clause}
                        )
                        STORED AS PARQUET
                        LOCATION '{table_config['s3_location']}'
                        TBLPROPERTIES ('has_encrypted_data'='false')
                        """
                        
                        response = self.athena_client.start_query_execution(
                            QueryString=create_table_query,
                            QueryExecutionContext={'Database': self.database_name},
                            ResultConfiguration={'OutputLocation': self.s3_output_location},
                            WorkGroup=self.athena_workgroup
                        )
                        self._wait_for_query(response['QueryExecutionId'])
                        logger.info(f"Table {table_name} created successfully")
                    else:
                        logger.info(f"Table {table_name} already exists with data, skipping recreation")
                    
                    # Always attempt to repair partitions
                    partition_count = self._repair_table_partitions(table_name)
                    partition_results[table_name] = partition_count
                    
                    if partition_count > 0:
                        tables_with_partitions += 1
                        logger.info(f"✅ Partitions discovered for {table_name}: {partition_count} partitions")
                    else:
                        logger.warning(f"⚠️ No partitions found for {table_name} - data may be accessible without partitions")
                        
                except Exception as e:
                    logger.error(f"❌ Error processing table {table_name}: {e}")
                    partition_results[table_name] = f"Error: {e}"
            
            # Summary
            logger.info("=" * 50)
            logger.info("PARTITION REPAIR SUMMARY")
            logger.info("=" * 50)
            logger.info(f"Tables processed: {tables_processed}")
            logger.info(f"Tables with partitions: {tables_with_partitions}")
            logger.info(f"Tables without partitions: {tables_processed - tables_with_partitions}")
            
            for table_name, result in partition_results.items():
                if isinstance(result, int):
                    logger.info(f"  {table_name}: {result} partitions")
                else:
                    logger.error(f"  {table_name}: {result}")
            
            # Consider successful if at least some tables have partitions or if tables exist
            success = tables_with_partitions > 0 or tables_processed > 0
            logger.info(f"Partition repair {'SUCCESSFUL' if success else 'FAILED'}")
            return success
            
        except Exception as e:
            logger.error(f"Critical error fixing partitions: {e}")
            return False
    
    def _check_table_exists(self, table_name: str) -> bool:
        """Check if a table exists in the database"""
        try:
            describe_query = f"DESCRIBE {self.database_name}.{table_name}"
            response = self.athena_client.start_query_execution(
                QueryString=describe_query,
                QueryExecutionContext={'Database': self.database_name},
                ResultConfiguration={'OutputLocation': self.s3_output_location},
                WorkGroup=self.athena_workgroup
            )
            self._wait_for_query(response['QueryExecutionId'], max_wait=30)
            return True
        except Exception:
            return False
    
    def _check_table_has_data(self, table_name: str) -> bool:
        """Check if a table has data by running a count query"""
        try:
            count_query = f"SELECT COUNT(*) as row_count FROM {self.database_name}.{table_name} LIMIT 1"
            response = self.athena_client.start_query_execution(
                QueryString=count_query,
                QueryExecutionContext={'Database': self.database_name},
                ResultConfiguration={'OutputLocation': self.s3_output_location},
                WorkGroup=self.athena_workgroup
            )
            self._wait_for_query(response['QueryExecutionId'], max_wait=30)
            
            # Get results
            athena_results = self.athena_client.get_query_results(QueryExecutionId=response['QueryExecutionId'])
            if athena_results['ResultSet']['Rows'] and len(athena_results['ResultSet']['Rows']) >= 2:
                row_count = int(athena_results['ResultSet']['Rows'][1]['Data'][0]['VarCharValue'])
                return row_count > 0
            return False
        except Exception as e:
            logger.warning(f"Could not check data for table {table_name}: {e}")
            return False
    
    def _repair_table_partitions(self, table_name: str) -> int:
        """Repair partitions for a specific table and return partition count"""
        try:
            logger.info(f"Repairing partitions for {table_name}...")
            repair_query = f"MSCK REPAIR TABLE {self.database_name}.{table_name}"
            
            response = self.athena_client.start_query_execution(
                QueryString=repair_query,
                QueryExecutionContext={'Database': self.database_name},
                ResultConfiguration={'OutputLocation': self.s3_output_location},
                WorkGroup=self.athena_workgroup
            )
            
            self._wait_for_query(response['QueryExecutionId'], max_wait=60)
            
            # Check partition count after repair
            show_partitions_query = f"SHOW PARTITIONS {self.database_name}.{table_name}"
            response = self.athena_client.start_query_execution(
                QueryString=show_partitions_query,
                QueryExecutionContext={'Database': self.database_name},
                ResultConfiguration={'OutputLocation': self.s3_output_location},
                WorkGroup=self.athena_workgroup
            )
            
            self._wait_for_query(response['QueryExecutionId'], max_wait=30)
            
            # Get partition results
            athena_results = self.athena_client.get_query_results(QueryExecutionId=response['QueryExecutionId'])
            if athena_results['ResultSet']['Rows']:
                # Subtract 1 for header row
                partition_count = len(athena_results['ResultSet']['Rows']) - 1
                return max(0, partition_count)
            else:
                return 0
                
        except Exception as e:
            logger.error(f"MSCK REPAIR TABLE failed for {table_name}: {e}")
            # Log the full error details for debugging
            logger.error(f"Full error details: {str(e)}")
            return 0
    
    def get_query_definitions(self) -> Dict[str, Dict[str, Any]]:
        """
        Define all analytics queries here. 
        Add new queries to this method for easy extensibility.
        """
        return {
            'borrower_location_analytics': {
                'description': 'Borrower analytics by location with loan metrics',
                'query': f"""
                SELECT 
                    b.location_country,
                    b.location_details,
                    COUNT(DISTINCT b.borrower_id) as borrower_count,
                    COUNT(l.loan_id) as total_loans,
                    SUM(l.loan_amount) as total_loan_amount,
                    AVG(l.loan_amount) as avg_loan_amount,
                    AVG(l.interest_rate) as avg_interest_rate
                FROM {self.database_name}.borrowers b
                LEFT JOIN {self.database_name}.loans l ON b.lender_id = l.lender_id AND b.borrower_id = l.borrower_id
                GROUP BY b.location_country, b.location_details
                ORDER BY borrower_count DESC
                """,
                'parameters': []
            },
            'borrower_demographics_summary': {
                'description': 'Overall borrower demographics summary',
                'query': f"""
                SELECT 
                    COUNT(DISTINCT borrower_id) as total_borrowers,
                    COUNT(DISTINCT lender_id) as total_lenders,
                    AVG(CAST(age AS DOUBLE)) as avg_age,
                    AVG(CAST(income_amount AS DOUBLE)) as avg_income,
                    COUNT(CASE WHEN gender = 'Male' THEN 1 END) as male_count,
                    COUNT(CASE WHEN gender = 'Female' THEN 1 END) as female_count,
                    COUNT(CASE WHEN borrower_type = 'Individual' THEN 1 END) as individual_count,
                    COUNT(CASE WHEN borrower_type = 'SME' THEN 1 END) as sme_count,
                    COUNT(DISTINCT location_country) as countries_count,
                    COUNT(DISTINCT location_city) as cities_count
                FROM {self.database_name}.borrowers
                """,
                'parameters': []
            },
            'daily_borrower_registrations': {
                'description': 'Daily borrower registration trends',
                'query': f"""
                SELECT 
                    DATE_FORMAT(DATE_PARSE(created_at, '%Y-%m-%dT%H:%i:%s.%f'), '%Y-%m-%d') as registration_date,
                    COUNT(DISTINCT borrower_id) as new_borrowers,
                    COUNT(CASE WHEN gender = 'Male' THEN 1 END) as male_registrations,
                    COUNT(CASE WHEN gender = 'Female' THEN 1 END) as female_registrations,
                    AVG(CAST(age AS DOUBLE)) as avg_age_daily,
                    AVG(CAST(income_amount AS DOUBLE)) as avg_income_daily
                                  FROM {self.database_name}.borrowers
                  GROUP BY DATE_FORMAT(DATE_PARSE(created_at, '%Y-%m-%dT%H:%i:%s.%f'), '%Y-%m-%d')
                  ORDER BY registration_date DESC
                  """,
                  'parameters': []
              },
              'pricing_trends': {
                  'description': 'Pricing trends analysis by month and loan purpose',
                  'query': f"""
                  SELECT 
                      DATE_FORMAT(DATE_PARSE(origination_date, '%Y-%m-%d'), '%Y-%m') as month,
                      loan_purpose,
                      loan_status,
                      AVG(interest_rate) as avg_interest_rate,
                      COUNT(*) as loan_count,
                      AVG(loan_amount) as avg_loan_amount,
                      MIN(loan_amount) as min_loan_amount,
                      MAX(loan_amount) as max_loan_amount
                  FROM {self.database_name}.loans
                  GROUP BY DATE_FORMAT(DATE_PARSE(origination_date, '%Y-%m-%d'), '%Y-%m'), loan_purpose, loan_status
                  ORDER BY month, loan_purpose, loan_status
                  """,
                  'parameters': []
              },
              'delinquency_analysis': {
                  'description': 'Delinquency analysis with loan status patterns',
                  'query': f"""
                  SELECT 
                      DATE_FORMAT(DATE_PARSE(l.origination_date, '%Y-%m-%d'), '%Y-%m') as month,
                      l.loan_status,
                      b.borrower_type,
                      b.location_country,
                      COUNT(*) as total_loans,
                      SUM(CASE WHEN l.loan_status = 'Defaulted' THEN 1 ELSE 0 END) as defaulted_loans,
                      SUM(CASE WHEN l.loan_status = 'WrittenOff' THEN 1 ELSE 0 END) as written_off_loans,
                      SUM(CASE WHEN l.loan_status = 'Active' THEN 1 ELSE 0 END) as active_loans,
                      SUM(CASE WHEN l.loan_status = 'PaidOff' THEN 1 ELSE 0 END) as paid_off_loans,
                      ROUND(
                          CAST(SUM(CASE WHEN l.loan_status IN ('Defaulted', 'WrittenOff') THEN 1 ELSE 0 END) AS DOUBLE) / 
                          COUNT(*) * 100, 2
                      ) as delinquency_rate
                  FROM {self.database_name}.loans l
                  JOIN {self.database_name}.borrowers b ON l.lender_id = b.lender_id AND l.borrower_id = b.borrower_id
                  GROUP BY DATE_FORMAT(DATE_PARSE(l.origination_date, '%Y-%m-%d'), '%Y-%m'), l.loan_status, b.borrower_type, b.location_country
                  ORDER BY month, delinquency_rate DESC
                  """,
                  'parameters': []
              },
              'loan_status_evolution': {
                  'description': 'Loan status evolution analysis by origination month',
                  'query': f"""
                  SELECT 
                      DATE_FORMAT(DATE_PARSE(origination_date, '%Y-%m-%d'), '%Y-%m') as origination_month,
                      loan_status,
                      loan_purpose,
                      COUNT(*) as loan_count,
                      SUM(loan_amount) as total_amount,
                      AVG(loan_amount) as avg_amount,
                      AVG(interest_rate) as avg_interest_rate,
                      MIN(loan_amount) as min_amount,
                      MAX(loan_amount) as max_amount
                  FROM {self.database_name}.loans
                  GROUP BY DATE_FORMAT(DATE_PARSE(origination_date, '%Y-%m-%d'), '%Y-%m'), loan_status, loan_purpose
                  ORDER BY origination_month, loan_status, loan_count DESC
                  """,
                  'parameters': []
              },
              'vintage_performance': {
                  'description': 'Vintage performance analysis by origination quarter',
                  'query': f"""
                  WITH loan_vintages AS (
                      SELECT 
                          CONCAT(CAST(YEAR(DATE_PARSE(origination_date, '%Y-%m-%d')) AS VARCHAR), '-Q', CAST(CEILING(MONTH(DATE_PARSE(origination_date, '%Y-%m-%d'))/3.0) AS VARCHAR)) as vintage_quarter,
                          loan_id,
                          lender_id,
                          loan_amount,
                          loan_status,
                          loan_purpose,
                          origination_date,
                          DATE_DIFF('day', DATE_PARSE(origination_date, '%Y-%m-%d'), CURRENT_DATE) as days_since_origination
                      FROM {self.database_name}.loans
                  ),
                  vintage_performance AS (
                      SELECT 
                          vintage_quarter,
                          loan_purpose,
                          COUNT(*) as total_loans,
                          SUM(loan_amount) as total_amount,
                          SUM(CASE WHEN loan_status = 'PaidOff' THEN 1 ELSE 0 END) as paid_off_count,
                          SUM(CASE WHEN loan_status IN ('Defaulted', 'WrittenOff') THEN 1 ELSE 0 END) as default_count,
                          SUM(CASE WHEN loan_status = 'Active' THEN 1 ELSE 0 END) as active_count,
                          AVG(days_since_origination) as avg_days_since_origination,
                          AVG(loan_amount) as avg_loan_amount
                      FROM loan_vintages
                      GROUP BY vintage_quarter, loan_purpose
                  )
                  SELECT 
                      vintage_quarter,
                      loan_purpose,
                      total_loans,
                      total_amount,
                      paid_off_count,
                      default_count,
                      active_count,
                      avg_days_since_origination,
                      avg_loan_amount,
                      ROUND(CAST(paid_off_count AS DOUBLE) / total_loans * 100, 2) as paid_off_rate,
                      ROUND(CAST(default_count AS DOUBLE) / total_loans * 100, 2) as default_rate,
                      ROUND(CAST(active_count AS DOUBLE) / total_loans * 100, 2) as active_rate
                  FROM vintage_performance
                  ORDER BY vintage_quarter, loan_purpose
                  """,
                  'parameters': []
              },
              'vintage_curves': {
                  'description': 'Vintage curves analysis showing cumulative default rates over time',
                  'query': f"""
                  WITH vintage_months AS (
                      SELECT 
                          CONCAT(CAST(YEAR(DATE_PARSE(origination_date, '%Y-%m-%d')) AS VARCHAR), '-Q', CAST(CEILING(MONTH(DATE_PARSE(origination_date, '%Y-%m-%d'))/3.0) AS VARCHAR)) as vintage_quarter,
                          loan_id,
                          loan_status,
                          origination_date,
                          CAST(DATE_DIFF('month', DATE_PARSE(origination_date, '%Y-%m-%d'), CURRENT_DATE) AS INTEGER) as months_on_books
                      FROM {self.database_name}.loans
                  ),
                  vintage_performance_by_age AS (
                      SELECT 
                          vintage_quarter,
                          months_on_books,
                          COUNT(*) as total_loans,
                          SUM(CASE WHEN loan_status IN ('Defaulted', 'WrittenOff') THEN 1 ELSE 0 END) as cumulative_defaults,
                          SUM(CASE WHEN loan_status = 'PaidOff' THEN 1 ELSE 0 END) as paid_off_loans,
                          SUM(CASE WHEN loan_status = 'Active' THEN 1 ELSE 0 END) as active_loans
                      FROM vintage_months
                      WHERE months_on_books <= 36  -- 3 years max
                      GROUP BY vintage_quarter, months_on_books
                  )
                  SELECT 
                      vintage_quarter,
                      months_on_books,
                      total_loans,
                      cumulative_defaults,
                      paid_off_loans,
                      active_loans,
                      ROUND(CAST(cumulative_defaults AS DOUBLE) / total_loans * 100, 2) as cumulative_default_rate,
                      ROUND(CAST(paid_off_loans AS DOUBLE) / total_loans * 100, 2) as paid_off_rate,
                      ROUND(CAST(active_loans AS DOUBLE) / total_loans * 100, 2) as active_rate
                  FROM vintage_performance_by_age
                  ORDER BY vintage_quarter, months_on_books
                  """,
                  'parameters': []
              },
              'pricing_comparison': {
                  'description': 'Pricing comparison analysis by demographics and loan characteristics',
                  'query': f"""
                  SELECT 
                      l.loan_purpose as loan_use,
                      l.product_type,
                      l.loan_grade,
                      b.gender,
                      b.borrower_type,
                      b.location_country,
                      CASE 
                          WHEN CAST(b.age AS INTEGER) < 25 THEN 'Under 25'
                          WHEN CAST(b.age AS INTEGER) BETWEEN 25 AND 34 THEN '25-34'
                          WHEN CAST(b.age AS INTEGER) BETWEEN 35 AND 44 THEN '35-44'
                          WHEN CAST(b.age AS INTEGER) BETWEEN 45 AND 54 THEN '45-54'
                          WHEN CAST(b.age AS INTEGER) >= 55 THEN '55+'
                          ELSE 'Unknown'
                      END as age_group,
                      CASE 
                          WHEN CAST(b.income_amount AS DOUBLE) < 30000 THEN 'Low (<30k)'
                          WHEN CAST(b.income_amount AS DOUBLE) BETWEEN 30000 AND 60000 THEN 'Medium (30k-60k)'
                          WHEN CAST(b.income_amount AS DOUBLE) BETWEEN 60000 AND 100000 THEN 'High (60k-100k)'
                          WHEN CAST(b.income_amount AS DOUBLE) > 100000 THEN 'Very High (>100k)'
                          ELSE 'Unknown'
                      END as income_bracket,
                      CASE 
                          WHEN l.loan_amount < 5000 THEN 'Small (<5k)'
                          WHEN l.loan_amount BETWEEN 5000 AND 25000 THEN 'Medium (5k-25k)'
                          WHEN l.loan_amount BETWEEN 25000 AND 100000 THEN 'Large (25k-100k)'
                          WHEN l.loan_amount > 100000 THEN 'Very Large (>100k)'
                          ELSE 'Unknown'
                      END as loan_size_bucket,
                      COUNT(*) as loan_count,
                      AVG(l.interest_rate) as avg_interest_rate,
                      AVG(l.origination_fee_amount / l.loan_amount * 100) as avg_origination_fee_pct,
                      AVG(l.loan_amount) as avg_loan_amount,
                      AVG(l.credit_bureau_score) as avg_credit_score,
                      AVG(l.internal_score) as avg_internal_score
                  FROM {self.database_name}.loans l
                  JOIN {self.database_name}.borrowers b ON l.lender_id = b.lender_id AND l.borrower_id = b.borrower_id
                  GROUP BY l.loan_purpose, l.product_type, l.loan_grade, b.gender, b.borrower_type, 
                           b.location_country, 
                           CASE 
                               WHEN CAST(b.age AS INTEGER) < 25 THEN 'Under 25'
                               WHEN CAST(b.age AS INTEGER) BETWEEN 25 AND 34 THEN '25-34'
                               WHEN CAST(b.age AS INTEGER) BETWEEN 35 AND 44 THEN '35-44'
                               WHEN CAST(b.age AS INTEGER) BETWEEN 45 AND 54 THEN '45-54'
                               WHEN CAST(b.age AS INTEGER) >= 55 THEN '55+'
                               ELSE 'Unknown'
                           END,
                           CASE 
                               WHEN CAST(b.income_amount AS DOUBLE) < 30000 THEN 'Low (<30k)'
                               WHEN CAST(b.income_amount AS DOUBLE) BETWEEN 30000 AND 60000 THEN 'Medium (30k-60k)'
                               WHEN CAST(b.income_amount AS DOUBLE) BETWEEN 60000 AND 100000 THEN 'High (60k-100k)'
                               WHEN CAST(b.income_amount AS DOUBLE) > 100000 THEN 'Very High (>100k)'
                               ELSE 'Unknown'
                           END,
                           CASE 
                               WHEN l.loan_amount < 5000 THEN 'Small (<5k)'
                               WHEN l.loan_amount BETWEEN 5000 AND 25000 THEN 'Medium (5k-25k)'
                               WHEN l.loan_amount BETWEEN 25000 AND 100000 THEN 'Large (25k-100k)'
                               WHEN l.loan_amount > 100000 THEN 'Very Large (>100k)'
                               ELSE 'Unknown'
                           END
                  ORDER BY loan_count DESC
                  """,
                  'parameters': []
              },
              'credit_score_pricing': {
                  'description': 'Credit score and pricing analysis with risk-based segmentation',
                  'query': f"""
                  SELECT 
                      CASE 
                          WHEN l.credit_bureau_score < 600 THEN 'Poor (<600)'
                          WHEN l.credit_bureau_score BETWEEN 600 AND 699 THEN 'Fair (600-699)'
                          WHEN l.credit_bureau_score BETWEEN 700 AND 749 THEN 'Good (700-749)'
                          WHEN l.credit_bureau_score BETWEEN 750 AND 799 THEN 'Very Good (750-799)'
                          WHEN l.credit_bureau_score >= 800 THEN 'Excellent (800+)'
                          ELSE 'Unknown'
                      END as credit_score_bucket,
                      CASE 
                          WHEN l.internal_score < 20 THEN 'Low (<20)'
                          WHEN l.internal_score BETWEEN 20 AND 39 THEN 'Medium-Low (20-39)'
                          WHEN l.internal_score BETWEEN 40 AND 59 THEN 'Medium (40-59)'
                          WHEN l.internal_score BETWEEN 60 AND 79 THEN 'Medium-High (60-79)'
                          WHEN l.internal_score >= 80 THEN 'High (80+)'
                          ELSE 'Unknown'
                      END as internal_score_bucket,
                      l.product_type,
                      COUNT(*) as loan_count,
                      AVG(l.interest_rate) as avg_interest_rate,
                      AVG(l.origination_fee_amount / l.loan_amount * 100) as avg_origination_fee_pct,
                      AVG(l.loan_amount) as avg_loan_amount
                  FROM {self.database_name}.loans l
                  WHERE l.credit_bureau_score IS NOT NULL
                  AND l.internal_score IS NOT NULL
                  GROUP BY 
                      CASE 
                          WHEN l.credit_bureau_score < 600 THEN 'Poor (<600)'
                          WHEN l.credit_bureau_score BETWEEN 600 AND 699 THEN 'Fair (600-699)'
                          WHEN l.credit_bureau_score BETWEEN 700 AND 749 THEN 'Good (700-749)'
                          WHEN l.credit_bureau_score BETWEEN 750 AND 799 THEN 'Very Good (750-799)'
                          WHEN l.credit_bureau_score >= 800 THEN 'Excellent (800+)'
                          ELSE 'Unknown'
                      END,
                      CASE 
                          WHEN l.internal_score < 20 THEN 'Low (<20)'
                          WHEN l.internal_score BETWEEN 20 AND 39 THEN 'Medium-Low (20-39)'
                          WHEN l.internal_score BETWEEN 40 AND 59 THEN 'Medium (40-59)'
                          WHEN l.internal_score BETWEEN 60 AND 79 THEN 'Medium-High (60-79)'
                          WHEN l.internal_score >= 80 THEN 'High (80+)'
                          ELSE 'Unknown'
                      END,
                      l.product_type
                  ORDER BY loan_count DESC
                  """,
                  'parameters': []
              },
              'risk_comparison': {
                  'description': 'Risk comparison analysis with payment behavior and delinquency metrics',
                  'query': f"""
                  WITH payment_analysis AS (
                      SELECT 
                          l.loan_id,
                          l.lender_id,
                          l.product_type,
                          l.loan_grade,
                          l.loan_status,
                          l.loan_amount,
                          l.interest_rate,
                          b.borrower_type,
                          b.gender,
                          b.location_country,
                          b.location_details,
                          CASE 
                              WHEN CAST(b.age AS INTEGER) < 25 THEN 'Under 25'
                              WHEN CAST(b.age AS INTEGER) BETWEEN 25 AND 34 THEN '25-34'
                              WHEN CAST(b.age AS INTEGER) BETWEEN 35 AND 44 THEN '35-44'
                              WHEN CAST(b.age AS INTEGER) BETWEEN 45 AND 54 THEN '45-54'
                              WHEN CAST(b.age AS INTEGER) >= 55 THEN '55+'
                              ELSE 'Unknown'
                          END as age_group,
                          CASE 
                              WHEN CAST(b.income_amount AS DOUBLE) < 30000 THEN 'Low (<30k)'
                              WHEN CAST(b.income_amount AS DOUBLE) BETWEEN 30000 AND 60000 THEN 'Medium (30k-60k)'
                              WHEN CAST(b.income_amount AS DOUBLE) BETWEEN 60000 AND 100000 THEN 'High (60k-100k)'
                              WHEN CAST(b.income_amount AS DOUBLE) > 100000 THEN 'Very High (>100k)'
                              ELSE 'Unknown'
                          END as income_bracket,
                          -- Note: Using simplified risk analysis since detailed payment tables may not be available
                          DATE_DIFF('day', DATE_PARSE(l.origination_date, '%Y-%m-%d'), CURRENT_DATE) as days_since_origination
                      FROM {self.database_name}.loans l
                      JOIN {self.database_name}.borrowers b ON l.lender_id = b.lender_id AND l.borrower_id = b.borrower_id
                  ),
                  risk_metrics AS (
                      SELECT 
                          product_type,
                          loan_grade,
                          borrower_type,
                          gender,
                          age_group,
                          income_bracket,
                          location_country,
                          location_details,
                          COUNT(*) as total_loans,
                          SUM(CASE WHEN loan_status IN ('Defaulted', 'WrittenOff') THEN 1 ELSE 0 END) as defaulted_loans,
                          SUM(CASE WHEN loan_status = 'Active' AND days_since_origination > 30 THEN 1 ELSE 0 END) as active_over_30_days,
                          SUM(CASE WHEN loan_status = 'Active' AND days_since_origination > 60 THEN 1 ELSE 0 END) as active_over_60_days,
                          SUM(CASE WHEN loan_status = 'Active' AND days_since_origination > 90 THEN 1 ELSE 0 END) as active_over_90_days,
                          AVG(loan_amount) as avg_loan_amount,
                          AVG(interest_rate) as avg_interest_rate,
                          AVG(days_since_origination) as avg_days_since_origination
                      FROM payment_analysis
                      GROUP BY product_type, loan_grade, borrower_type, gender, age_group, 
                               income_bracket, location_country, location_details
                  )
                  SELECT 
                      product_type,
                      loan_grade,
                      borrower_type,
                      gender,
                      age_group,
                      income_bracket,
                      location_country,
                      location_details,
                      total_loans,
                      defaulted_loans,
                      active_over_30_days,
                      active_over_60_days,
                      active_over_90_days,
                      avg_loan_amount,
                      avg_interest_rate,
                      avg_days_since_origination,
                      ROUND(CAST(defaulted_loans AS DOUBLE) / total_loans * 100, 2) as default_rate,
                      ROUND(CAST(active_over_30_days AS DOUBLE) / total_loans * 100, 2) as active_over_30_rate,
                      ROUND(CAST(active_over_60_days AS DOUBLE) / total_loans * 100, 2) as active_over_60_rate,
                      ROUND(CAST(active_over_90_days AS DOUBLE) / total_loans * 100, 2) as active_over_90_rate
                  FROM risk_metrics
                  WHERE total_loans >= 1
                  ORDER BY total_loans DESC
                  """,
                  'parameters': []
              },
              'collateral_analysis': {
                  'description': 'Comprehensive collateral performance analysis including LTV ratios and default rates',
                  'query': f"""
                  SELECT 
                      c.collateral_type,
                      l.product_type,
                      l.loan_grade,
                      l.loan_status,
                      COUNT(*) as loan_count,
                      AVG(l.loan_amount) as avg_loan_amount,
                      AVG(cv.collateral_value) as avg_collateral_value,
                      AVG(cv.collateral_value / l.loan_amount) as avg_ltv_ratio,
                      AVG(l.interest_rate) as avg_interest_rate,
                      SUM(CASE WHEN l.loan_status IN ('Defaulted', 'WrittenOff') THEN 1 ELSE 0 END) as default_count,
                      ROUND(CAST(SUM(CASE WHEN l.loan_status IN ('Defaulted', 'WrittenOff') THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*) * 100, 2) as default_rate,
                      SUM(CASE WHEN l.loan_status = 'PaidOff' THEN 1 ELSE 0 END) as paid_off_count,
                      ROUND(CAST(SUM(CASE WHEN l.loan_status = 'PaidOff' THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*) * 100, 2) as paid_off_rate,
                      AVG(l.total_loan_write_off_amount) as avg_write_off_amount,
                      SUM(l.total_loan_write_off_amount) as total_write_off_amount
                  FROM {self.database_name}.loans l
                  JOIN {self.database_name}.collateral c ON l.lender_id = c.lender_id AND l.loan_id = c.loan_id
                  JOIN {self.database_name}.collateral_valuations cv ON c.lender_id = cv.lender_id AND c.collateral_id = cv.collateral_id
                  WHERE cv.valuation_date = (
                      SELECT MAX(cv2.valuation_date) 
                      FROM {self.database_name}.collateral_valuations cv2 
                      WHERE cv2.lender_id = cv.lender_id 
                      AND cv2.collateral_id = cv.collateral_id
                      AND DATE_PARSE(cv2.valuation_date, '%Y-%m-%d') <= DATE_PARSE(l.origination_date, '%Y-%m-%d')
                  )
                  GROUP BY c.collateral_type, l.product_type, l.loan_grade, l.loan_status
                  ORDER BY loan_count DESC
                  """,
                  'parameters': []
              },
              'secured_vs_unsecured': {
                  'description': 'Comparison analysis between secured and unsecured loans performance',
                  'query': f"""
                  WITH loan_collateral_status AS (
                      SELECT 
                          l.loan_id,
                          l.lender_id,
                          l.product_type,
                          l.loan_grade,
                          l.loan_status,
                          l.loan_amount,
                          l.interest_rate,
                          l.total_loan_write_off_amount,
                          CASE 
                              WHEN c.loan_id IS NOT NULL THEN 'Secured'
                              ELSE 'Unsecured'
                          END as security_status,
                          c.collateral_type,
                          cv.collateral_value,
                          cv.collateral_value / l.loan_amount as ltv_ratio
                      FROM {self.database_name}.loans l
                      LEFT JOIN {self.database_name}.collateral c ON l.lender_id = c.lender_id AND l.loan_id = c.loan_id
                      LEFT JOIN {self.database_name}.collateral_valuations cv ON c.lender_id = cv.lender_id AND c.collateral_id = cv.collateral_id
                      WHERE (cv.valuation_date IS NULL OR cv.valuation_date = (
                          SELECT MAX(cv2.valuation_date) 
                          FROM {self.database_name}.collateral_valuations cv2 
                          WHERE cv2.lender_id = cv.lender_id 
                          AND cv2.collateral_id = cv.collateral_id
                          AND DATE_PARSE(cv2.valuation_date, '%Y-%m-%d') <= DATE_PARSE(l.origination_date, '%Y-%m-%d')
                      ))
                  )
                  SELECT 
                      security_status,
                      product_type,
                      loan_grade,
                      COUNT(*) as loan_count,
                      AVG(loan_amount) as avg_loan_amount,
                      AVG(interest_rate) as avg_interest_rate,
                      AVG(ltv_ratio) as avg_ltv_ratio,
                      SUM(CASE WHEN loan_status IN ('Defaulted', 'WrittenOff') THEN 1 ELSE 0 END) as default_count,
                      ROUND(CAST(SUM(CASE WHEN loan_status IN ('Defaulted', 'WrittenOff') THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*) * 100, 2) as default_rate,
                      SUM(CASE WHEN loan_status = 'PaidOff' THEN 1 ELSE 0 END) as paid_off_count,
                      ROUND(CAST(SUM(CASE WHEN loan_status = 'PaidOff' THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*) * 100, 2) as paid_off_rate,
                      AVG(total_loan_write_off_amount) as avg_write_off_amount,
                      SUM(total_loan_write_off_amount) as total_write_off_amount
                  FROM loan_collateral_status
                  GROUP BY security_status, product_type, loan_grade
                  ORDER BY loan_count DESC
                  """,
                  'parameters': []
              },
              'ltv_analysis': {
                  'description': 'Loan-to-Value ratio analysis with buckets and performance metrics',
                  'query': f"""
                  WITH ltv_buckets AS (
                      SELECT 
                          l.loan_id,
                          l.loan_status,
                          l.product_type,
                          l.loan_amount,
                          l.interest_rate,
                          c.collateral_type,
                          cv.collateral_value,
                          cv.collateral_value / l.loan_amount as ltv_ratio,
                          CASE 
                              WHEN cv.collateral_value / l.loan_amount < 0.5 THEN 'Very Low (<50%)'
                              WHEN cv.collateral_value / l.loan_amount BETWEEN 0.5 AND 0.7 THEN 'Low (50-70%)'
                              WHEN cv.collateral_value / l.loan_amount BETWEEN 0.7 AND 0.9 THEN 'Medium (70-90%)'
                              WHEN cv.collateral_value / l.loan_amount BETWEEN 0.9 AND 1.1 THEN 'High (90-110%)'
                              WHEN cv.collateral_value / l.loan_amount > 1.1 THEN 'Very High (>110%)'
                              ELSE 'Unknown'
                          END as ltv_bucket
                      FROM {self.database_name}.loans l
                      JOIN {self.database_name}.collateral c ON l.lender_id = c.lender_id AND l.loan_id = c.loan_id
                      JOIN {self.database_name}.collateral_valuations cv ON c.lender_id = cv.lender_id AND c.collateral_id = cv.collateral_id
                      WHERE cv.valuation_date = (
                          SELECT MAX(cv2.valuation_date) 
                          FROM {self.database_name}.collateral_valuations cv2 
                          WHERE cv2.lender_id = cv.lender_id 
                          AND cv2.collateral_id = cv.collateral_id
                          AND DATE_PARSE(cv2.valuation_date, '%Y-%m-%d') <= DATE_PARSE(l.origination_date, '%Y-%m-%d')
                      )
                  )
                  SELECT 
                      ltv_bucket,
                      collateral_type,
                      product_type,
                      COUNT(*) as loan_count,
                      AVG(loan_amount) as avg_loan_amount,
                      AVG(interest_rate) as avg_interest_rate,
                      AVG(ltv_ratio) as avg_ltv_ratio,
                      SUM(CASE WHEN loan_status IN ('Defaulted', 'WrittenOff') THEN 1 ELSE 0 END) as default_count,
                      ROUND(CAST(SUM(CASE WHEN loan_status IN ('Defaulted', 'WrittenOff') THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*) * 100, 2) as default_rate
                  FROM ltv_buckets
                  GROUP BY ltv_bucket, collateral_type, product_type
                  ORDER BY avg_ltv_ratio
                  """,
                  'parameters': []
              }
              # Add more queries here as needed
          }
    
    def execute_queries(self) -> Dict[str, Any]:
        """Execute all defined queries and return results"""
        logger.info("Step 2: Executing analytics queries...")
        
        query_definitions = self.get_query_definitions()
        results = {}
        
        for query_name, query_config in query_definitions.items():
            logger.info(f"Executing query: {query_name}")
            
            try:
                # Get query SQL (no parameter replacement needed)
                query_sql = query_config['query']
                
                # Execute query
                response = self.athena_client.start_query_execution(
                    QueryString=query_sql,
                    QueryExecutionContext={'Database': self.database_name},
                    ResultConfiguration={'OutputLocation': self.s3_output_location},
                    WorkGroup=self.athena_workgroup
                )
                
                query_execution_id = response['QueryExecutionId']
                logger.info(f"Query execution ID: {query_execution_id}")
                
                # Wait for completion
                self._wait_for_query(query_execution_id, max_wait=120)
                
                # Get results
                athena_results = self.athena_client.get_query_results(QueryExecutionId=query_execution_id)
                
                if not athena_results['ResultSet']['Rows']:
                    logger.warning(f"No results for query: {query_name}")
                    continue
                
                # Parse results into DataFrame
                rows = athena_results['ResultSet']['Rows']
                if len(rows) < 1:
                    logger.warning(f"No results for query: {query_name}")
                    continue
                
                if len(rows) < 2:
                    logger.warning(f"No data rows for query: {query_name} - creating empty file with headers")
                    # Create empty DataFrame with just headers
                    headers = [col.get('VarCharValue', '') for col in rows[0]['Data']]
                    df = pd.DataFrame(columns=headers)
                else:
                    # Process normal results
                    headers = [col.get('VarCharValue', '') for col in rows[0]['Data']]
                    data_rows = []
                    for row in rows[1:]:
                        data_rows.append([col.get('VarCharValue', '') for col in row['Data']])
                    
                    df = pd.DataFrame(data_rows, columns=headers)
                

                
                results[query_name] = {
                    'dataframe': df,
                    'query_execution_id': query_execution_id,
                    'description': query_config['description'],
                    'row_count': len(df)
                }
                
                logger.info(f"Query {query_name} completed successfully: {len(df)} rows")
                
            except Exception as e:
                logger.error(f"Error executing query {query_name}: {e}")
                results[query_name] = {
                    'error': str(e),
                    'description': query_config['description']
                }
        
        return results
    
    def store_results_to_s3(self, results: Dict[str, Any], execution_date: Optional[str] = None) -> Dict[str, str]:
        """
        Store query results to S3 with organized structure:
        athena-results/YYYY-MM-DD/query_name.csv
        """
        logger.info("Step 3: Storing results to S3...")
        
        if not execution_date:
            execution_date = datetime.now().strftime('%Y-%m-%d')
        
        uploaded_files = {}
        
        for query_name, result_data in results.items():
            if 'error' in result_data:
                logger.error(f"Skipping {query_name} due to error: {result_data['error']}")
                continue
            
            if 'dataframe' not in result_data:
                logger.warning(f"No dataframe found for {query_name}")
                continue
            
            try:
                df = result_data['dataframe']
                
                # Create local file in /tmp directory (writable by all users)
                temp_dir = '/tmp/query_processing_worker'
                os.makedirs(temp_dir, exist_ok=True)
                local_filename = f'{temp_dir}/{query_name}_{execution_date}.csv'
                df.to_csv(local_filename, index=False)
                
                # S3 key with date-based organization
                s3_key = f'athena-results/{execution_date}/{query_name}.csv'
                
                # Upload to S3 (this will overwrite if exists)
                self.s3_client.upload_file(local_filename, self.parquet_bucket, s3_key)
                
                s3_url = f's3://{self.parquet_bucket}/{s3_key}'
                uploaded_files[query_name] = s3_url
                
                logger.info(f"Uploaded {query_name} to: {s3_url}")
                
                # Create metadata file
                metadata = {
                    'query_name': query_name,
                    'description': result_data['description'],
                    'execution_date': execution_date,
                    'execution_timestamp': datetime.now().isoformat(),
                    'row_count': result_data['row_count'],
                    'query_execution_id': result_data['query_execution_id'],
                    's3_location': s3_url,
                    'columns': list(df.columns)
                }
                
                # Upload metadata
                metadata_key = f'athena-results/{execution_date}/{query_name}_metadata.json'
                metadata_local = f'{temp_dir}/{query_name}_metadata.json'
                
                with open(metadata_local, 'w') as f:
                    json.dump(metadata, f, indent=2)
                
                self.s3_client.upload_file(metadata_local, self.parquet_bucket, metadata_key)
                
                # Cleanup local files
                os.remove(local_filename)
                os.remove(metadata_local)
                
            except Exception as e:
                logger.error(f"Error storing {query_name} to S3: {e}")
        
        return uploaded_files
    
    def cleanup_athena_temp_files(self) -> None:
        """Clean up temporary Athena result files"""
        try:
            logger.info("Cleaning up temporary Athena files...")
            
            # List and delete objects in athena-temp-results/
            response = self.s3_client.list_objects_v2(
                Bucket=self.parquet_bucket,
                Prefix='athena-temp-results/'
            )
            
            if 'Contents' in response:
                objects_to_delete = [{'Key': obj['Key']} for obj in response['Contents']]
                
                if objects_to_delete:
                    self.s3_client.delete_objects(
                        Bucket=self.parquet_bucket,
                        Delete={'Objects': objects_to_delete}
                    )
                    logger.info(f"Cleaned up {len(objects_to_delete)} temporary files")
                else:
                    logger.info("No temporary files to clean up")
            else:
                logger.info("No temporary files found")
                
        except Exception as e:
            logger.warning(f"Could not clean up temporary files: {e}")
    
    def run_complete_workflow(self) -> Dict[str, Any]:
        """Run the complete query processing workflow"""
        logger.info("Starting Query Processing Workflow...")
        logger.info("=" * 70)
        
        workflow_start_time = datetime.now()
        execution_date = workflow_start_time.strftime('%Y-%m-%d')
        
        results_summary = {
            'execution_date': execution_date,
            'workflow_start_time': workflow_start_time.isoformat(),
            'steps_completed': [],
            'errors': [],
            'uploaded_files': {},
            'total_queries': 0,
            'successful_queries': 0
        }
        
        try:
            # Step 1: Fix partitions
            logger.info("🔧 Step 1: Fixing Athena table partitions...")
            if self.fix_athena_partitions():
                results_summary['steps_completed'].append('partition_fix')
                logger.info("Partitions fixed successfully")
            else:
                results_summary['errors'].append('Failed to fix partitions')
                logger.error("Failed to fix partitions")
            
            # Step 2: Execute queries
            logger.info("\nStep 2: Executing analytics queries...")
            query_results = self.execute_queries()
            results_summary['total_queries'] = len(query_results)
            results_summary['successful_queries'] = len([r for r in query_results.values() if 'error' not in r])
            
            if query_results:
                results_summary['steps_completed'].append('query_execution')
                logger.info(f"Executed {len(query_results)} queries")
            else:
                results_summary['errors'].append('No queries executed')
                logger.error("No queries executed")
            
            # Step 3: Store to S3
            logger.info("\nStep 3: Storing results to S3...")
            uploaded_files = self.store_results_to_s3(query_results, execution_date)
            results_summary['uploaded_files'] = uploaded_files
            
            if uploaded_files:
                results_summary['steps_completed'].append('s3_storage')
                logger.info(f"Stored {len(uploaded_files)} result files to S3")
            else:
                results_summary['errors'].append('No files uploaded to S3')
                logger.error("No files uploaded to S3")
            
            # Step 4: Clean up temporary files
            logger.info("\nStep 4: Cleaning up temporary files...")
            self.cleanup_athena_temp_files()
            results_summary['steps_completed'].append('cleanup')
            
            # Completion summary
            workflow_end_time = datetime.now()
            duration = workflow_end_time - workflow_start_time
            results_summary['workflow_end_time'] = workflow_end_time.isoformat()
            results_summary['duration_seconds'] = duration.total_seconds()
            
            logger.info("\n" + "=" * 70)
            logger.info("QUERY PROCESSING WORKFLOW COMPLETED!")
            logger.info("=" * 70)
            logger.info(f"Execution Date: {execution_date}")
            logger.info(f"Duration: {duration.total_seconds():.2f} seconds")
            logger.info(f"Steps Completed: {', '.join(results_summary['steps_completed'])}")
            logger.info(f"Queries Processed: {results_summary['successful_queries']}/{results_summary['total_queries']}")
            logger.info(f"Files Uploaded: {len(uploaded_files)}")
            
            if results_summary['errors']:
                logger.warning(f"Errors: {', '.join(results_summary['errors'])}")
            
            return results_summary
            
        except Exception as e:
            logger.error(f"Critical error in workflow: {e}")
            results_summary['errors'].append(f"Critical workflow error: {str(e)}")
            return results_summary
    
    def _wait_for_query(self, query_execution_id: str, max_wait: int = 60) -> None:
        """Wait for Athena query to complete"""
        total_wait = 0
        wait_interval = 3
        
        while total_wait < max_wait:
            query_status = self.athena_client.get_query_execution(QueryExecutionId=query_execution_id)
            status = query_status['QueryExecution']['Status']['State']
            
            if status == 'SUCCEEDED':
                return
            elif status in ['FAILED', 'CANCELLED']:
                error_reason = query_status['QueryExecution']['Status'].get('StateChangeReason', 'Unknown error')
                raise Exception(f"Query failed: {error_reason}")
            else:
                time.sleep(wait_interval)
                total_wait += wait_interval
        
        raise Exception("Query timed out")

def run_worker_once():
    """Run the worker once and return results"""
    print("\n" + "=" * 70)
    print("🚀 EXECUTING QUERY PROCESSING WORKER")
    print("=" * 70)
    print(f"Execution Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')}")
    
    # Check environment variables
    # In ECS, we use IAM roles instead of access keys
    # AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY are optional
    aws_access_key = os.getenv('AWS_ACCESS_KEY_ID')
    if not aws_access_key:
        print("AWS_ACCESS_KEY_ID not set - will use IAM role credentials (ECS environment)")
    else:
        print("AWS_ACCESS_KEY_ID is set - will use explicit credentials")
    
    try:
        # Create and run worker
        worker = QueryProcessingWorker()
        results = worker.run_complete_workflow()
        
        # Print final summary
        print("\n" + "=" * 70)
        print("WORKFLOW SUMMARY")
        print("=" * 70)
        print(f"Execution Date: {results['execution_date']}")
        print(f"Duration: {results.get('duration_seconds', 0):.2f} seconds")
        print(f"Steps Completed: {len(results['steps_completed'])}/4")
        print(f"Successful Queries: {results['successful_queries']}/{results['total_queries']}")
        print(f"Files Uploaded: {len(results['uploaded_files'])}")
        
        if results['uploaded_files']:
            print("\nUploaded Files:")
            for query_name, s3_url in results['uploaded_files'].items():
                print(f"   • {query_name}: {s3_url}")
        
        if results['errors']:
            print(f"\nErrors: {len(results['errors'])}")
            for error in results['errors']:
                print(f"   • {error}")
        
        print("\nQuery Processing Worker completed!")
        return results
        
    except Exception as e:
        print(f"Critical error in worker execution: {e}")
        return None

def run_scheduled_worker():
    """Run the worker on schedule every day at 12:00 AM UTC"""
    print(f"\nScheduled execution at {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')}")
    run_worker_once()

def setup_scheduler():
    """Setup the daily scheduler for every day at 12:00 AM UTC"""
    print("Setting up daily scheduler for every day at 12:00 AM UTC...")
    
    # Schedule the worker to run at 12:00 AM UTC daily
    schedule.every().day.at("00:00").do(run_scheduled_worker)
    
    print("Scheduler configured to run every day at 12:00 AM UTC")
    print("Next scheduled run: 12:00 AM UTC tomorrow")
    
    # Calculate next run time
    now = datetime.utcnow()
    tomorrow = now + timedelta(days=1)
    next_run = tomorrow.replace(hour=0, minute=0, second=0, microsecond=0)
    time_until_next = next_run - now
    
    print(f"Time until next run: {time_until_next}")
    
    return schedule

def run_scheduler():
    """Run the scheduler continuously"""
    print("\nStarting scheduler...")
    print("Press Ctrl+C to stop the scheduler")
    
    try:
        while True:
            print("Running scheduler")
            schedule.run_pending()
            time.sleep(2)  # Check every minute
            
    except KeyboardInterrupt:
        print("\n\nScheduler stopped by user")
        print("Query Processing Worker scheduler shutdown complete")

def main():
    """Main function to run the query processing worker"""
    print("Query Processing Worker")
    print("=" * 70)
    
    # Check command line arguments
    if len(sys.argv) > 1:
        mode = sys.argv[1].lower()
        
        if mode == "once":
            # Run once and exit
            print("Mode: Execute once")
            run_worker_once()
            
        elif mode == "schedule":
            # Run on schedule
            print("Mode: Run on schedule (12:00 AM UTC daily)")
            scheduler = setup_scheduler()
            run_scheduler()
            
        elif mode == "help":
            print_usage()
            
        else:
            print(f"Unknown mode: {mode}")
            print_usage()
            sys.exit(1)
    else:
        # Default: run once
        print("Mode: Execute once (default)")
        run_worker_once()

def print_usage():
    """Print usage instructions"""
    print("\nUSAGE:")
    print("  python3 query_processing_worker.py                # Execute once (default)")
    print("  python3 query_processing_worker.py once           # Execute once")
    print("  python3 query_processing_worker.py schedule       # Run on schedule (12:00 AM UTC daily)")
    print("  python3 query_processing_worker.py help           # Show this help")
    print("\nSCHEDULE:")
    print("  The worker runs automatically at 12:00 AM UTC every day")
    print("  Use 'schedule' mode to start the continuous scheduler")
    print("\nDEPENDENCIES:")
    print("  pip3 install schedule")

if __name__ == "__main__":
    main()
