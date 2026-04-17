import os
import boto3
from botocore.client import Config

def upload_to_minio():
    endpoint_url = 'http://localhost:9000'
    access_key = 'admin'
    secret_key = 'password123'
    bucket_name = 'zakis-parquet-storage'
    source_dir = 'DemoFolder/FakeData'
    
    s3 = boto3.client(
        's3',
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        config=Config(signature_version='s3v4'),
        region_name='us-east-1' # Default for MinIO
    )
    
    # Ensure bucket exists
    try:
        s3.head_bucket(Bucket=bucket_name)
        print(f"Bucket {bucket_name} already exists.")
    except:
        s3.create_bucket(Bucket=bucket_name)
        print(f"Bucket {bucket_name} created.")
        
    for root, dirs, files in os.walk(source_dir):
        for file in files:
            if file.endswith('.parquet'):
                local_path = os.path.join(root, file)
                # S3 key: table_name/lender_id=.../year=.../month=.../day=.../file.parquet
                # We need to strip the 'DemoFolder/' part from the beginning
                s3_key = os.path.relpath(local_path, start='DemoFolder')
                
                print(f"Uploading {local_path} to s3://{bucket_name}/{s3_key}")
                s3.upload_file(local_path, bucket_name, s3_key)
                
    print("✅ All data uploaded to MinIO.")

if __name__ == "__main__":
    upload_to_minio()
