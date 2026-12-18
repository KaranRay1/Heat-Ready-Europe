import logging
import subprocess
import sys
from time import perf_counter

sys.path.insert(0, "src")
from db import get_pg_connection

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

with open("database/create_tables.sql") as file:
    sql = file.read()
try:
    with get_pg_connection() as conn:
        conn.execute(sql)
except Exception as error:
    sys.exit(f"PostgreSQL failed. Check Docker and .env. {error}")
steps = ["src/ingest.py", "src/clean.py", "src/model.py", "src/evaluate.py"]
for step in steps:
    log.info("Starting %s", step)
    started = perf_counter()
    try:
        result = subprocess.run([sys.executable, step])
    except OSError as error:
        log.error("Could not start %s: %s", step, error)
        sys.exit(1)
    elapsed = perf_counter() - started
    if result.returncode != 0:
        log.error("Stopped at %s after %.2f s (exit code %d)", step, elapsed, result.returncode)
        sys.exit(result.returncode)
    log.info("Completed %s in %.2f s", step, elapsed)
print("Finished")
