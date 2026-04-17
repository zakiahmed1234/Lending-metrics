import os
import shutil
import pandas as pd

def hiveify():
    base_dir = 'FakeData'
    target_date = {'year': '2026', 'month': '04', 'day': '17'}
    
    # Subdirectories in FakeData (1, 2, 3)
    source_dirs = [d for d in os.listdir(base_dir) if os.path.isdir(os.path.join(base_dir, d))]
    
    for s_dir in source_dirs:
        s_path = os.path.join(base_dir, s_dir)
        lender_file = os.path.join(s_path, 'lender.csv')
        
        if not os.path.exists(lender_file):
            continue
            
        # Get lender_id from lender.csv
        df_lender = pd.read_csv(lender_file)
        lender_id = df_lender['startup_id'].iloc[0]
        
        print(f"Processing folder {s_dir} as lender_id={lender_id}")
        
        # Process each CSV in the source folder
        for file in os.listdir(s_path):
            if file.endswith('.csv') and file != 'lender.csv':
                table_name = file.replace('.csv', '')
                
                # New Hive path: table/lender_id=X/year=Y/month=M/day=D/data.csv
                hive_path = os.path.join(
                    base_dir, 
                    table_name, 
                    f"lender_id={lender_id}", 
                    f"year={target_date['year']}", 
                    f"month={target_date['month']}", 
                    f"day={target_date['day']}"
                )
                
                os.makedirs(hive_path, exist_ok=True)
                shutil.move(os.path.join(s_path, file), os.path.join(hive_path, file))
        
        # Special case for lender table itself
        hive_path_lender = os.path.join(
            base_dir, 
            'lenders', 
            f"lender_id={lender_id}", 
            f"year={target_date['year']}", 
            f"month={target_date['month']}", 
            f"day={target_date['day']}"
        )
        os.makedirs(hive_path_lender, exist_ok=True)
        shutil.move(lender_file, os.path.join(hive_path_lender, 'lender.csv'))
        
        # Remove empty source dir
        os.rmdir(s_path)

if __name__ == "__main__":
    # Work inside DemoFolder
    os.chdir('DemoFolder')
    hiveify()
    print("✅ Data reorganized into Hive-style partitions.")
