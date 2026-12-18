from datetime import datetime, timezone
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GridSearchCV, LeaveOneGroupOut
from db import (COVID_YEARS, DEATHS_KEYS, TRAINING_YEARS, WEATHER_COLUMNS, plain_values, read_table,
                run_parts, save_table)

FEATURES = DEATHS_KEYS + WEATHER_COLUMNS
TARGET = "rate_per_100k"
SETTINGS = {
    "learning_rate": [0.05, 0.1],
    "max_leaf_nodes": [15, 31],
    "max_iter": [300, 600],
    "loss": ["squared_error", "poisson"],
}

def load_data():
    data = read_table("weekly_deaths_clean", FEATURES + ["population", "provisional", TARGET])
    data["nuts_code"] = data["nuts_code"].astype("category")
    data["age_group"] = data["age_group"].astype("category")
    return data

def training_rows(data):
    return data[data["iso_year"].isin(TRAINING_YEARS)]

def check_training_years(train):
    for year in train["iso_year"].unique():
        if year not in TRAINING_YEARS:
            raise ValueError(f"The year {year} must not be in the training rows")

def baseline_predict(train, rows):
    keys = ["nuts_code", "age_group", "iso_week"]
    average = train.groupby(keys, as_index=False, observed=True)[TARGET].mean()
    average = average.rename(columns={TARGET: "baseline"})
    return rows.merge(average, how="left", on=keys)["baseline"].to_numpy()

def train_model(train):
    check_training_years(train)
    model = HistGradientBoostingRegressor(early_stopping=False, random_state=42)
    search = GridSearchCV(
        model,
        SETTINGS,
        scoring="neg_mean_absolute_error",
        cv=LeaveOneGroupOut(),
    )
    search.fit(train[FEATURES], train[TARGET], groups=train["iso_year"])
    return search

def training_weeks(data):
    return training_rows(data).drop_duplicates(["nuts_code", "iso_year", "iso_week"])

def is_hot_week(data, rows):
    weeks = training_weeks(data)
    limits = weeks.groupby("nuts_code", observed=True)["temp_max"].quantile(0.9)
    return rows["temp_max"] > rows["nuts_code"].astype(str).map(limits)

def hot_week_effects(model, data):
    rows = data[~data["iso_year"].isin(COVID_YEARS)]
    hot = rows[is_hot_week(data, rows)].reset_index(drop=True)
    keys = ["nuts_code", "iso_week"]
    weeks = training_weeks(data)
    typical = weeks.groupby(keys, as_index=False, observed=True)[WEATHER_COLUMNS].mean()
    typical = hot.drop(columns=WEATHER_COLUMNS).merge(typical, how="left", on=keys)
    real_rate = model.predict(hot[FEATURES])
    typical_rate = model.predict(typical[FEATURES])
    difference = real_rate - typical_rate
    hot["real_rate"] = real_rate
    hot["typical_rate"] = typical_rate
    hot["pct_effect"] = difference / typical_rate * 100
    hot["extra_deaths"] = difference * hot["population"] / 100000
    return hot

def heat_scores(model, data):
    hot = hot_week_effects(model, data)
    scores = hot.groupby(["nuts_code", "age_group"], as_index=False, observed=True).agg(
        hot_weeks=("iso_week", "count"),
        pct_effect=("pct_effect", "mean"),
        extra_deaths_per_hot_week=("extra_deaths", "mean"),
    )
    groups = scores.groupby("age_group", observed=True)["pct_effect"]
    scores["rank"] = groups.rank(ascending=False, method="min").astype(int)
    return scores

def save_scores(mongo, scores, settings):
    documents = plain_values(scores).to_dict("records")
    for document in documents:
        code = document["nuts_code"]
        region = mongo["regions"].find_one({"_id": code})
        document["_id"] = code + "_" + document["age_group"]
        document["region_name"] = region["name"]
        document["country"] = region["country"]
        document["model_settings"] = settings
        document["created_at"] = datetime.now(timezone.utc)
    mongo["heat_sensitivity"].delete_many({})
    mongo["heat_sensitivity"].insert_many(documents)

def run_model(mongo):
    data = load_data()
    search = train_model(training_rows(data))
    scores = heat_scores(search.best_estimator_, data)
    save_scores(mongo, scores, search.best_params_)
    hot = hot_week_effects(search.best_estimator_, data)
    save_table(mongo, "hot_weeks", hot[DEATHS_KEYS + [
        "temp_max", "real_rate", "typical_rate", "pct_effect"]])
    print("Best settings:", search.best_params_)
    print("Cross-validation MAE:", round(-search.best_score_, 3))
    print("Heat scores:", len(scores))
    old = scores[scores["age_group"] == "Y_GE80"].sort_values("rank")
    print("Top regions for 80+:")
    print(old[["rank", "nuts_code", "pct_effect"]].head().round(1).to_string(index=False))
    return len(scores)

if __name__ == "__main__":
    run_parts({"model": run_model})