import json
import time
from datetime import date, datetime, timezone
from pathlib import Path
import pandas as pd
from requests import Session
from requests.adapters import HTTPAdapter
from urllib3.util import Retry
from db import get_pg_connection, run_parts

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
BOUNDARY_FILE = "NUTS_RG_20M_2021_4326.geojson"
LABEL_FILE = "NUTS_LB_2021_4326.geojson"
DEATHS_FILE = "estat_demo_r_mwk3_20.tsv.gz"
POPULATION_FILE = "estat_demo_r_pjangrp3.tsv.gz"
MAP_URL = "https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/"
EUROSTAT_URL = "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/"
WEATHER_URL = "https://archive-api.open-meteo.com/v1/archive"
RAW_FILES = {
    BOUNDARY_FILE: MAP_URL + BOUNDARY_FILE,
    LABEL_FILE: MAP_URL + LABEL_FILE,
    DEATHS_FILE: EUROSTAT_URL + "demo_r_mwk3_20/?format=TSV&compressed=true",
    POPULATION_FILE: EUROSTAT_URL + "demo_r_pjangrp3/?format=TSV&compressed=true",
}
WEATHER_VARIABLES = [
    "temperature_2m_max",
    "temperature_2m_min",
    "temperature_2m_mean",
    "apparent_temperature_max",
    "relative_humidity_2m_mean",
]
COUNTRIES = ["EL", "ES", "FR", "IT"]
EXCLUDED_REGIONS = ["FRY1", "FRY2", "FRY3", "FRY4", "FRY5", "ES63", "ES64"]
YEARS = list(range(2015, 2025))
session = Session()
retries = Retry(total=5, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
session.mount("https://", HTTPAdapter(max_retries=retries))

def check_download(name, content):
    start = b"{"
    if name.endswith(".gz"):
        start = b"\x1f\x8b"
    if not content.startswith(start):
        raise ValueError(f"{name}: the website did not send a data file")

def download_files(mongo):
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in RAW_FILES.items():
        path = RAW_DIR / name
        if path.exists():
            print("Already there:", name)
            continue
        response = session.get(url, timeout=120)
        response.raise_for_status()
        check_download(name, response.content)
        with open(path, "wb") as file:
            file.write(response.content)
        print("Downloaded:", name)
    return len(RAW_FILES)

def read_map(name):
    with open(RAW_DIR / name, encoding="utf-8") as file:
        data = json.load(file)
    return data["features"]

def load_regions(mongo):
    points = {}
    for item in read_map(LABEL_FILE):
        code = item["properties"]["NUTS_ID"]
        points[code] = item["geometry"]
    saved = 0
    used = 0
    for item in read_map(BOUNDARY_FILE):
        code = item["properties"]["NUTS_ID"]
        level = item["properties"]["LEVL_CODE"]
        country = item["properties"]["CNTR_CODE"]
        if level != 2 or country not in COUNTRIES:
            continue
        region = {
            "_id": code,
            "name": item["properties"]["NAME_LATN"],
            "country": country,
            "boundary": item["geometry"],
            "point": points[code],
            "in_scope": code not in EXCLUDED_REGIONS,
        }
        mongo["regions"].replace_one({"_id": code}, region, upsert=True)
        saved += 1
        used += region["in_scope"]
    mongo["regions"].create_index([("point", "2dsphere")])
    print("Regions saved:", saved)
    print("Regions used:", used)
    return saved

def read_eurostat(path, periods):
    table = pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False)
    table.columns = table.columns.str.strip()
    for period in periods:
        if period not in table.columns:
            raise ValueError(f"The Eurostat file has no column for {period}")
    first = table.columns[0]
    names = first.split("\\")[0].split(",")
    table[names] = table[first].str.split(",", expand=True)
    table = table[table["sex"] == "T"]
    table = table[table["geo"].str.len() == 4]
    table = table[table["geo"].str[:2].isin(COUNTRIES)]
    return pd.melt(table, id_vars=["geo", "age"], value_vars=periods,
                   var_name="period", value_name="value")

def split_value(text):
    parts = text.split()
    if parts[0] == ":":
        return None, None
    if len(parts) == 2:
        return int(parts[0]), parts[1]
    return int(parts[0]), None

def save_rows(sql, rows):
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, rows)

def load_deaths(mongo):
    weeks = []
    for year in YEARS:
        last_week = date(year, 12, 28).isocalendar().week
        for week in range(1, last_week + 1):
            weeks.append(f"{year}-W{week:02d}")
    table = read_eurostat(RAW_DIR / DEATHS_FILE, weeks)
    rows = []
    for row in table.itertuples():
        year = int(row.period[:4])
        week = int(row.period[6:])
        deaths, flag = split_value(row.value)
        rows.append((row.geo, row.age, year, week, deaths, flag))
    save_rows("""
        INSERT INTO raw_weekly_deaths (nuts_code, age_code, iso_year, iso_week, deaths, flag)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (nuts_code, age_code, iso_year, iso_week)
        DO UPDATE SET deaths = EXCLUDED.deaths, flag = EXCLUDED.flag
    """, rows)
    print("Deaths rows:", len(rows))
    return len(rows)

def load_population(mongo):
    years = [str(year) for year in YEARS]
    table = read_eurostat(RAW_DIR / POPULATION_FILE, years)
    rows = []
    for row in table.itertuples():
        population, flag = split_value(row.value)
        rows.append((row.geo, row.age, int(row.period), population, flag))
    save_rows("""
        INSERT INTO raw_population (nuts_code, age_code, year, population, flag)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (nuts_code, age_code, year)
        DO UPDATE SET population = EXCLUDED.population, flag = EXCLUDED.flag
    """, rows)
    print("Population rows:", len(rows))
    return len(rows)

def download_weather(region, year):
    longitude, latitude = region["point"]["coordinates"]
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": date.fromisocalendar(year, 19, 1).isoformat(),
        "end_date": date.fromisocalendar(year, 39, 7).isoformat(),
        "daily": ",".join(WEATHER_VARIABLES),
        "timezone": "auto",
    }
    response = session.get(WEATHER_URL, params=params, timeout=30)
    response.raise_for_status()
    return response.json()

def load_weather(mongo):
    regions = list(mongo["regions"].find({"in_scope": True}).sort("_id"))
    saved = mongo["raw_weather"].distinct("_id")
    print("Weather already saved:", len(saved), "of", len(regions) * len(YEARS))
    for region in regions:
        for year in YEARS:
            key = f"{region['_id']}_{year}"
            if key in saved:
                continue
            mongo["raw_weather"].insert_one({
                "_id": key,
                "nuts_code": region["_id"],
                "year": year,
                "downloaded_at": datetime.now(timezone.utc),
                "response": download_weather(region, year),
            })
            print("Weather saved:", key)
            time.sleep(8)
    return mongo["raw_weather"].count_documents({})

if __name__ == "__main__":
    run_parts({
        "files": download_files,
        "regions": load_regions,
        "deaths": load_deaths,
        "population": load_population,
        "weather": load_weather,
    })