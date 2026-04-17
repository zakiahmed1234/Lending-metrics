import trino
import os
import re
from dotenv import load_dotenv

load_dotenv()

class TrinoSetupJob:
    def __init__(self):
        self.trino_host = os.getenv("TRINO_HOST", "trino")
        self.trino_port = int(os.getenv("TRINO_PORT", 8080))
        self.conn = self._setup_trino()
        self.cur = self.conn.cursor()

    def _setup_trino(self):
        return trino.dbapi.connect(
            host=self.trino_host,
            port=self.trino_port,
            user='trino',
            catalog='hive'
        )

    def execute_ddl(self, sql_file_path=None):
        print("🔨 Setting up Trino/Hive tables...")
        if not sql_file_path:
            sql_file_path = os.path.join(os.getcwd(), 'trino_etc', 'register_tables_trino.sql')

        if not os.path.exists(sql_file_path):
            raise FileNotFoundError(f"SQL file missing: {sql_file_path}")

        with open(sql_file_path, 'r') as f:
            full_sql = f.read()

        # Split by semicolon and execute
        statements = [s.strip() for s in full_sql.split(';') if s.strip()]
        for stmt in statements:
            # Clean up comments for cleaner logs
            clean_stmt = re.sub(r'--.*', '', stmt).strip()
            if not clean_stmt: continue
            
            action = "Executing"
            if "CREATE TABLE" in clean_stmt.upper():
                match = re.search(r"TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w.]+)", clean_stmt, re.IGNORECASE)
                action = f"🔨 Creating Table: {match.group(1)}" if match else "🔨 Creating Table"
            elif "CREATE SCHEMA" in clean_stmt.upper():
                action = "📁 Creating Schema"

            print(f"  {action}...")
            try:
                self.cur.execute(clean_stmt)
            except Exception as e:
                print(f"  ❌ Error: {e}")

        # Final Step: Sync Partitions
        print("\n🔄 Syncing partition metadata for all tables...")
        tables = ["lenders", "borrowers", "loans", "scheduled_repayments", "actual_payments", "collateral", "collateral_valuation"]
        for table in tables:
            print(f"  Syncing {table}...")
            try:
                self.cur.execute(f"CALL system.sync_partition_metadata(schema_name => 'waafir', table_name => '{table}', mode => 'FULL')")
            except Exception as e:
                print(f"  ⚠️ Warning syncing {table}: {e}")

        print("✅ Trino/Hive setup complete.")

if __name__ == "__main__":
    setup = TrinoSetupJob()
    setup.execute_ddl()
