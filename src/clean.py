from datetime import date
import pandas as pd
from clean_weather import clean_weather
from db import (AGE_GROUPS, COVID_YEARS, DEATHS_KEYS, POPULATION_KEYS, SUMMER_WEEKS, WEATHER_COLUMNS,
                WEATHER_KEYS, YEARS, get_pg_connection, plain_values, read_table, run_parts,
                used_regions)

AGE_BANDS = {
    "Y_LT5": "Y_LT20", "Y5-9": "Y_LT20", "Y10-14": "Y_LT20", "Y15-19": "Y_LT20",
    "Y20-24": "Y20-39", "Y25-29": "Y20-39", "Y30-34": "Y20-39", "Y35-39": "Y20-39",
    "Y40-44": "Y40-59", "Y45-49": "Y40-59", "Y50-54": "Y40-59", "Y55-59": "Y40-59",
    "Y60-64": "Y60-79", "Y65-69": "Y60-79", "Y70-74": "Y60-79", "Y75-79": "Y60-79",
    "Y80-84": "Y_GE80", "Y85-89": "Y_GE80", "Y_GE90": "Y_GE80",
}
DEATHS_COLUMNS = (
    DEATHS_KEYS + ["week_start", "deaths", "population", "rate_per_100k"]
    + WEATHER_COLUMNS + ["covid_period", "provisional"]
)

def read_weather(mongo):
    return pd.DataFrame(list(mongo["weather_weekly"].find({}, {"_id": 0})))

def replace_table(name, table):
    columns = ", ".join(table.columns)
    marks = ", ".join(["%s"] * len(table.columns))
    rows = plain_values(table).values.tolist()
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"DELETE FROM {name}")
            cur.executemany(f"INSERT INTO {name} ({columns}) VALUES ({marks})", rows)
    print(f"{name} rows:", len(rows))
    return len(rows)

def group_ages(table):
    table = table.copy()
    table["age_group"] = table["age_code"].map(AGE_BANDS)
    table = table[table["age_group"].notna()]
    if table["population"].isna().any():
        raise ValueError("Some age bands have no population")
    if table.duplicated(["nuts_code", "year", "age_code"]).any():
        raise ValueError("Duplicate age band in population data")

    # A missing row can leave a plausible but incomplete population total.
    expected = pd.Series(AGE_BANDS).value_counts()
    counts = table.groupby(POPULATION_KEYS)["age_code"].transform("size")
    if (counts != table["age_group"].map(expected)).any():
        raise ValueError("Missing age band in population data")
    return table.groupby(POPULATION_KEYS, as_index=False)["population"].sum()

def clean_population(mongo):
    table = read_table("raw_population", ["nuts_code", "age_code", "year", "population"])
    table = table[table["nuts_code"].isin(used_regions(mongo))]
    return replace_table("population_clean", group_ages(table))

def join_tables(deaths, population, weather):
    table = deaths.merge(population, how="left", on=["nuts_code", "age_group", "iso_year"])
    table = table.merge(weather, how="left", on=WEATHER_KEYS)
    if table[["deaths", "population", "temp_max"]].isna().any().any():
        raise ValueError("Some rows have no deaths, population or weather")
    table["rate_per_100k"] = table["deaths"] / table["population"] * 100000
    return table

def clean_deaths(mongo):
    columns = ["nuts_code", "age_code", "iso_year", "iso_week", "deaths", "flag"]
    deaths = read_table("raw_weekly_deaths", columns)
    deaths = deaths.rename(columns={"age_code": "age_group"})
    deaths = deaths[deaths["nuts_code"].isin(used_regions(mongo))]
    deaths = deaths[deaths["age_group"].isin(AGE_GROUPS)]
    deaths = deaths[deaths["iso_week"].isin(SUMMER_WEEKS)]
    population = read_table("population_clean", POPULATION_KEYS + ["population"])
    population = population.rename(columns={"year": "iso_year"})
    table = join_tables(deaths, population, read_weather(mongo))
    table["covid_period"] = table["iso_year"].isin(COVID_YEARS)
    table["provisional"] = table["flag"] == "p"
    table["week_start"] = [
        date.fromisocalendar(year, week, 1)
        for year, week in zip(table["iso_year"], table["iso_week"])
    ]
    return replace_table("weekly_deaths_clean", table[DEATHS_COLUMNS])

def quality_row(name, table, keys, expected):
    return {
        "_id": name,
        "expected_rows": expected,
        "saved_rows": len(table),
        "duplicate_rows": int(table.duplicated(subset=keys).sum()),
        "empty_values": int(table.isnull().sum().sum()),
    }

def validate_quality(row):
    problems = []
    if row["saved_rows"] != row["expected_rows"]:
        problems.append(f"expected {row['expected_rows']} rows, saved {row['saved_rows']}")
    if row["duplicate_rows"]:
        problems.append(f"duplicate rows: {row['duplicate_rows']}")
    if row["empty_values"]:
        problems.append(f"empty values: {row['empty_values']}")
    if problems:
        raise ValueError(f"{row['_id']}: {', '.join(problems)}")


def check_quality(mongo):
    population = read_table("population_clean", POPULATION_KEYS + ["population"])
    deaths = read_table("weekly_deaths_clean", DEATHS_COLUMNS)
    weather = read_weather(mongo)
    region_years = len(used_regions(mongo)) * len(YEARS)
    weeks = region_years * len(SUMMER_WEEKS)
    rows = [
        quality_row("population_clean", population, POPULATION_KEYS, region_years * 5),
        quality_row("weather_weekly", weather, WEATHER_KEYS, weeks),
        quality_row("weekly_deaths_clean", deaths, DEATHS_KEYS, weeks * 5),
    ]
    mongo["data_quality"].delete_many({})
    mongo["data_quality"].insert_many(rows)
    for row in rows:
        print("Table:", row["_id"])
        print("Expected rows:", row["expected_rows"])
        print("Saved rows:", row["saved_rows"])
        print("Duplicate rows:", row["duplicate_rows"])
        print("Empty values:", row["empty_values"])
        print("-" * 50)
        validate_quality(row)
    return len(rows)

if __name__ == "__main__":
    run_parts({
        "population": clean_population,
        "weather": clean_weather,
        "deaths": clean_deaths,
        "quality": check_quality,
    })