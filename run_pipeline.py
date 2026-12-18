import subprocess
import sys
sys.path.insert(0, "src")
from db import get_pg_connection

with open("database/create_tables.sql") as file:
    sql = file.read()
try:
    with get_pg_connection() as conn:
        conn.execute(sql)
except Exception as error:
    sys.exit(f"PostgreSQL failed. Check Docker and .env. {error}")
steps = ["src/ingest.py", "src/clean.py", "src/model.py", "src/evaluate.py"]
for step in steps:
    print("Running:", step, flush=True)
    result = subprocess.run([sys.executable, step])
    if result.returncode != 0:
        sys.exit(f"Stopped at {step}")
print("Finished")