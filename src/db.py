import os
import sys
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import psycopg
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()
RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
COUNTRIES = ["EL", "ES", "FR", "IT"]
COUNTRY_NAMES = {"EL": "Greece", "ES": "Spain", "FR": "France", "IT": "Italy"}
EXCLUDED_REGIONS = ["FRY1", "FRY2", "FRY3", "FRY4", "FRY5", "ES63", "ES64"]
YEARS = list(range(2015, 2025))
TRAINING_YEARS = [2015, 2016, 2017, 2018, 2019]
COVID_YEARS = [2020, 2021, 2022]
SUMMER_WEEKS = list(range(22, 40))
TEST_YEARS = [2023, 2024]
AGE_GROUPS = ["Y_LT20", "Y20-39", "Y40-59", "Y60-79", "Y_GE80"]
AGE_LABELS = {
    "Y_GE80": "80+",
    "Y60-79": "60-79",
    "Y40-59": "40-59",
    "Y20-39": "20-39",
    "Y_LT20": "under 20",
}
POPULATION_KEYS = ["nuts_code", "age_group", "year"]
WEATHER_KEYS = ["nuts_code", "iso_year", "iso_week"]
DEATHS_KEYS = ["nuts_code", "age_group", "iso_year", "iso_week"]
WEATHER_COLUMNS = [
    "temp_max", "temp_mean", "temp_min", "feels_like_max", "humidity_mean",
    "hot_day_count", "heatwave_length", "temp_max_lag1", "temp_max_lag2", "temp_max_lag3",
]
WEATHER_NAMES = {
    "temp_min": "Warm nights", "temp_mean": "Average temperature",
    "temp_max": "Highest temperature", "feels_like_max": "Feels-like temperature",
    "humidity_mean": "Humidity", "hot_day_count": "Number of hot days",
    "heatwave_length": "Longest hot run", "temp_max_lag1": "Heat 1 week before",
    "temp_max_lag2": "Heat 2 weeks before", "temp_max_lag3": "Heat 3 weeks before",
}

def get_setting(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing setting {name} in .env")
    return value

def get_pg_connection():
    return psycopg.connect(
        host=get_setting("PGHOST"),
        port=get_setting("PGPORT"),
        dbname=get_setting("PGDATABASE"),
        user=get_setting("PGUSER"),
        password=get_setting("PGPASSWORD"),
    )

def get_mongo_db():
    client = MongoClient(
        host=get_setting("MONGO_HOST"),
        port=int(get_setting("MONGO_PORT")),
        username=get_setting("MONGO_USER"),
        password=get_setting("MONGO_PASSWORD"),
        authSource="admin",
        serverSelectionTimeoutMS=3000,
    )
    client.admin.command("ping")
    return client[get_setting("MONGO_DB")]

def read_table(table, columns):
    sql = f"SELECT {', '.join(columns)} FROM {table}"
    with get_pg_connection() as conn:
        rows = conn.execute(sql).fetchall()
    return pd.DataFrame(rows, columns=columns)

def used_regions(mongo):
    return mongo["regions"].distinct("_id", {"in_scope": True})

def plain_values(table):
    return table.astype(object).where(table.notna(), None)

def save_table(mongo, name, table):
    mongo[name].delete_many({})
    mongo[name].insert_many(plain_values(table).to_dict("records"))

def log_step(mongo, part, started_at, rows, status, error=None):
    mongo["pipeline_log"].insert_one({
        "part": part,
        "started_at": started_at,
        "finished_at": datetime.now(timezone.utc),
        "rows": rows,
        "status": status,
        "error": error,
    })

def run_parts(parts):
    names = sys.argv[1:] or list(parts)
    for name in names:
        if name not in parts:
            sys.exit(f"Unknown part: {name}. Choose from: {', '.join(parts)}")
    try:
        mongo = get_mongo_db()
    except Exception as error:
        sys.exit(f"MongoDB failed. Check Docker and .env. {str(error)[:100]}")
    for name in names:
        started_at = datetime.now(timezone.utc)
        try:
            rows = parts[name](mongo)
        except (Exception, KeyboardInterrupt) as error:
            log_step(mongo, name, started_at, 0, "failed", repr(error))
            sys.exit(f"{name} failed: {error!r}")
        log_step(mongo, name, started_at, rows, "ok")

if __name__ == "__main__":
    with get_pg_connection() as conn:
        print("PostgreSQL version:", conn.info.server_version)
    mongo = get_mongo_db()
    print("MongoDB version:", mongo.client.server_info()["version"])