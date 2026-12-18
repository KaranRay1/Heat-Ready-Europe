import pandas as pd
from db import SUMMER_WEEKS, TRAINING_YEARS, WEATHER_KEYS, YEARS, plain_values, used_regions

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
