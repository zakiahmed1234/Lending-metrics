import os
import shutil
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

def hiveify_and_parquet():
    base_dir = 'FakeData'
    target_date = {'year': '2026', 'month': '04', 'day': '17'}
    
    # We walk the structure we just created to find all CSVs
    for root, dirs, files in os.walk(base_dir):
        for file in files:
            if file.endswith('.csv'):
                csv_path = os.path.join(root, file)
                parquet_path = csv_path.replace('.csv', '.parquet')
                
                print(f"Converting {csv_path} to Parquet...")
                try:
                    df = pd.read_csv(csv_path)
                    
                    # Special handling for column names if needed, 
                    # but usually Athena DDL handles mapping.
                    table = pa.Table.from_pandas(df)
                    pq.write_table(table, parquet_path, compression='SNAPPY')
                    
                    # Remove the original CSV
                    os.remove(csv_path)
                except Exception as e:
                    print(f"  ❌ Failed to convert {file}: {e}")

if __name__ == "__main__":
    # Work inside DemoFolder
    os.chdir('DemoFolder')
    hiveify_and_parquet()
    print("✅ All data converted to Parquet.")
