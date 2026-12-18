from datetime import date
import pandas as pd
from db import get_pg_connection, plain_values, read_table, run_parts

AGE_BANDS = {
    "Y_LT5": "Y_LT20", "Y5-9": "Y_LT20", "Y10-14": "Y_LT20", "Y15-19": "Y_LT20",
    "Y20-24": "Y20-39", "Y25-29": "Y20-39", "Y30-34": "Y20-39", "Y35-39": "Y20-39",
    "Y40-44": "Y40-59", "Y45-49": "Y40-59", "Y50-54": "Y40-59", "Y55-59": "Y40-59",
    "Y60-64": "Y60-79", "Y65-69": "Y60-79", "Y70-74": "Y60-79", "Y75-79": "Y60-79",
    "Y80-84": "Y_GE80", "Y85-89": "Y_GE80", "Y_GE90": "Y_GE80",
}
AGE_GROUPS = ["Y_LT20", "Y20-39", "Y40-59", "Y60-79", "Y_GE80"]
YEARS = list(range(2015, 2025))
TRAINING_YEARS = [2015, 2016, 2017, 2018, 2019]
COVID_YEARS = [2020, 2021, 2022]
SUMMER_WEEKS = list(range(22, 40))
POPULATION_KEYS = ["nuts_code", "age_group", "year"]
WEATHER_KEYS = ["nuts_code", "iso_year", "iso_week"]
DEATHS_KEYS = ["nuts_code", "age_group", "iso_year", "iso_week"]
WEATHER_COLUMNS = [
    "temp_max", "temp_mean", "temp_min", "feels_like_max", "humidity_mean",
    "hot_day_count", "heatwave_length", "temp_max_lag1", "temp_max_lag2", "temp_max_lag3",
]
DEATHS_COLUMNS = (
    DEATHS_KEYS + ["week_start", "deaths", "population", "rate_per_100k"]
    + WEATHER_COLUMNS + ["covid_period", "provisional"]
)

def used_regions(mongo):
    return mongo["regions"].distinct("_id", {"in_scope": True})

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
    return table.groupby(POPULATION_KEYS, as_index=False)["population"].sum()

def clean_population(mongo):
    table = read_table("raw_population", ["nuts_code", "age_code", "year", "population"])
    table = table[table["nuts_code"].isin(used_regions(mongo))]
    return replace_table("population_clean", group_ages(table))

def longest_hot_run(days):
    longest = 0
    count = 0
    for hot in days:
        if hot:
            count += 1
            longest = max(longest, count)
        else:
            count = 0
    return longest

def read_daily_weather(mongo):
    regions = used_regions(mongo)
    tables = []
    for document in mongo["raw_weather"].find({"nuts_code": {"$in": regions}}):
        table = pd.DataFrame(document["response"]["daily"])
        table["nuts_code"] = document["nuts_code"]
        tables.append(table)
    if len(tables) < len(regions) * len(YEARS):
        raise RuntimeError("The weather download is not finished")
    daily = pd.concat(tables, ignore_index=True)
    daily = daily.sort_values(["nuts_code", "time"])
    iso = pd.to_datetime(daily["time"]).dt.isocalendar()
    daily["iso_year"] = iso["year"].astype(int)
    daily["iso_week"] = iso["week"].astype(int)
    return daily

def clean_weather(mongo):
    daily = read_daily_weather(mongo)
    training = daily[daily["iso_year"].isin(TRAINING_YEARS)]
    training = training[training["iso_week"].isin(SUMMER_WEEKS)]
    limits = training.groupby("nuts_code")["temperature_2m_max"].quantile(0.9)
    daily["is_hot"] = daily["temperature_2m_max"] > daily["nuts_code"].map(limits)
    weekly = daily.groupby(WEATHER_KEYS, as_index=False).agg(
        temp_max=("temperature_2m_max", "max"),
        temp_mean=("temperature_2m_mean", "mean"),
        temp_min=("temperature_2m_min", "mean"),
        feels_like_max=("apparent_temperature_max", "max"),
        humidity_mean=("relative_humidity_2m_mean", "mean"),
        hot_day_count=("is_hot", "sum"),
        heatwave_length=("is_hot", longest_hot_run),
    )
    groups = weekly.groupby(["nuts_code", "iso_year"])["temp_max"]
    weekly["temp_max_lag1"] = groups.shift(1)
    weekly["temp_max_lag2"] = groups.shift(2)
    weekly["temp_max_lag3"] = groups.shift(3)
    weekly = weekly[weekly["iso_week"].isin(SUMMER_WEEKS)]
    documents = plain_values(weekly).to_dict("records")
    for document in documents:
        document["_id"] = "{nuts_code}_{iso_year}_{iso_week}".format(**document)
    mongo["weather_weekly"].delete_many({})
    mongo["weather_weekly"].insert_many(documents)
    print("weather_weekly records:", len(documents))
    return len(documents)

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
        if row["saved_rows"] != row["expected_rows"]:
            raise ValueError(f"{row['_id']} has the wrong number of rows")
        if row["duplicate_rows"] > 0 or row["empty_values"] > 0:
            raise ValueError(f"{row['_id']} has duplicate rows or empty values")
    return len(rows)

if __name__ == "__main__":
    run_parts({
        "population": clean_population,
        "weather": clean_weather,
        "deaths": clean_deaths,
        "quality": check_quality,
    })