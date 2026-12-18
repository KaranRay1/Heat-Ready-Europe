from datetime import date
import pandas as pd
from db import COUNTRIES, RAW_DIR, YEARS, get_pg_connection, run_parts
from ingest_weather import BOUNDARY_FILE, LABEL_FILE, load_regions, load_weather, session

DEATHS_FILE = "estat_demo_r_mwk3_20.tsv.gz"
POPULATION_FILE = "estat_demo_r_pjangrp3.tsv.gz"
MAP_URL = "https://gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/"
EUROSTAT_URL = "https://ec.europa.eu/eurostat/api/dissemination/sdmx/2.1/data/"
RAW_FILES = {
    BOUNDARY_FILE: MAP_URL + BOUNDARY_FILE,
    LABEL_FILE: MAP_URL + LABEL_FILE,
    DEATHS_FILE: EUROSTAT_URL + "demo_r_mwk3_20/?format=TSV&compressed=true",
    POPULATION_FILE: EUROSTAT_URL + "demo_r_pjangrp3/?format=TSV&compressed=true",
}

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
    if not parts:
        raise ValueError("Empty Eurostat cell")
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
        try:
            population, flag = split_value(row.value)
            if population is not None and population < 0:
                raise ValueError("Negative population")
        except ValueError as exc:
            raise ValueError(
                f"Invalid population {row.value!r} for {row.geo}, {row.age}, {row.period}"
            ) from exc
        rows.append((row.geo, row.age, int(row.period), population, flag))
    save_rows("""
        INSERT INTO raw_population (nuts_code, age_code, year, population, flag)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (nuts_code, age_code, year)
        DO UPDATE SET population = EXCLUDED.population, flag = EXCLUDED.flag
    """, rows)
    print("Population rows:", len(rows))
    return len(rows)

if __name__ == "__main__":
    run_parts({
        "files": download_files,
        "regions": load_regions,
        "deaths": load_deaths,
        "population": load_population,
        "weather": load_weather,
    })