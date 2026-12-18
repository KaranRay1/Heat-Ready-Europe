import uuid
from pathlib import Path
import matplotlib
import matplotlib.pyplot as plt
import pandas as pd
from scipy.stats import spearmanr
from sklearn.base import clone
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from clean import DEATHS_KEYS, TRAINING_YEARS
from db import get_pg_connection, run_parts, save_table
from model import (FEATURES, TARGET, baseline_predict, heat_scores, is_hot_week, load_data,
                   train_model, training_rows, training_weeks)

matplotlib.use("Agg")
RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"
TEST_YEARS = [2023, 2024]
HEATWAVE_WEEKS = [28, 29, 30]
COUNTRY_NAMES = {"EL": "Greece", "ES": "Spain", "FR": "France", "IT": "Italy"}
AGE_LABELS = {
    "Y_GE80": "80+",
    "Y60-79": "60-79",
    "Y40-59": "40-59",
    "Y20-39": "20-39",
    "Y_LT20": "under 20",
}
metrics = []

def add_metric(model_name, test_name, metric_name, subset_name, value):
    metrics.append((model_name, test_name, metric_name, subset_name, float(value)))

def add_errors(test_name, subset_name, rows):
    for name in ["baseline", "no_weather", "gradient_boosting"]:
        mae = mean_absolute_error(rows[TARGET], rows[name])
        rmse = root_mean_squared_error(rows[TARGET], rows[name])
        add_metric(name, test_name, "MAE", subset_name, mae)
        add_metric(name, test_name, "RMSE", subset_name, rmse)

def errors_e1_e2(model, data):
    train = training_rows(data)
    no_weather_model = clone(model).fit(train[DEATHS_KEYS], train[TARGET])
    test = data[data["iso_year"].isin(TEST_YEARS)].copy()
    test["baseline"] = baseline_predict(train, test)
    test["no_weather"] = no_weather_model.predict(test[DEATHS_KEYS])
    test["gradient_boosting"] = model.predict(test[FEATURES])
    hot = test[is_hot_week(data, test)]
    add_errors("E1", "all weeks", test)
    add_errors("E1", "80+, all weeks", test[test["age_group"] == "Y_GE80"])
    add_errors("E2", "hot weeks", hot)
    add_errors("E2", "80+, hot weeks", hot[hot["age_group"] == "Y_GE80"])
    hottest = training_weeks(data).groupby("nuts_code", observed=True)["temp_max"].max()
    new_heat = test[test["temp_max"] > test["nuts_code"].astype(str).map(hottest)]
    add_errors("Extra", "weeks hotter than 2015-2019", new_heat)
    add_errors("Extra", "final numbers only", test[~test["provisional"]])
    return test[["nuts_code", "age_group", "iso_year", "iso_week", "baseline",
                 "gradient_boosting"]]

def stability_e3(model, data, scores):
    train = training_rows(data)
    results = {group: [] for group in AGE_LABELS}
    for year in TRAINING_YEARS:
        part = train[train["iso_year"] != year]
        new_model = clone(model).fit(part[FEATURES], part[TARGET])
        new_scores = heat_scores(new_model, data)
        for group in AGE_LABELS:
            first = scores[scores["age_group"] == group]["pct_effect"]
            second = new_scores[new_scores["age_group"] == group]["pct_effect"]
            results[group].append(spearmanr(first, second).statistic)
    for group, label in AGE_LABELS.items():
        average = sum(results[group]) / len(results[group])
        add_metric("gradient_boosting", "E3", "Spearman", label, average)

def heatwave_e4(data, scores, subset):
    weeks = data[data["age_group"] == "Y_GE80"]
    weeks = weeks[weeks["iso_week"].isin(HEATWAVE_WEEKS)]
    july = weeks[weeks["iso_year"] == 2023]
    rate_2023 = july.groupby("nuts_code", observed=True)[TARGET].mean()
    rate_before = training_rows(weeks).groupby("nuts_code", observed=True)[TARGET].mean()
    rise = (rate_2023 - rate_before) / rate_before * 100
    hot_regions = july[is_hot_week(data, july)]["nuts_code"].unique()
    table = scores[scores["age_group"] == "Y_GE80"]
    table = table[table["nuts_code"].isin(hot_regions)].copy()
    table["rise"] = table["nuts_code"].astype(str).map(rise)
    spearman = spearmanr(table["pct_effect"], table["rise"]).statistic
    add_metric("gradient_boosting", "E4", "regions", subset, len(table))
    add_metric("gradient_boosting", "E4", "Spearman", subset, spearman)
    return table

def weather_use_e5(model, data):
    test = data[data["iso_year"].isin(TEST_YEARS)]
    hot = test[is_hot_week(data, test)]
    result = permutation_importance(model, hot[FEATURES], hot[TARGET], n_repeats=10,
                                    scoring="neg_mean_absolute_error", random_state=42)
    for name, value in zip(FEATURES, result.importances_mean):
        add_metric("gradient_boosting", "E5", "MAE rise", name, value)

def heatwave_chart(table):
    fig, ax = plt.subplots(layout="constrained")
    for code, name in COUNTRY_NAMES.items():
        part = table[table["nuts_code"].str.startswith(code)]
        ax.scatter(part["pct_effect"], part["rise"], label=name)
    ax.axhline(0, color="grey")
    ax.set_xlabel("Heat score, 80+ (%)")
    ax.set_ylabel("Rise in death rate, July 2023 vs 2015-2019 (%)")
    ax.set_title("E4: July 2023 heatwave")
    ax.legend()
    fig.savefig(RESULTS_DIR / "e4_heatwave.png", dpi=150)
    plt.close(fig)

def error_chart(table):
    mae = table[(table["metric_name"] == "MAE") & table["test_name"].isin(["E1", "E2"])]
    names = {"baseline": "Average 2015-2019", "no_weather": "Model without weather",
             "gradient_boosting": "Model"}
    heights = {}
    for name, label in names.items():
        heights[label] = list(mae[mae["model_name"] == name]["value"])
    fig, ax = plt.subplots(layout="constrained")
    bars = ax.grouped_bar(heights, tick_labels=list(mae["subset_name"].unique()),
                          colors=["#9c9c9c", "#84b9f3", "#257de0"])
    for container in bars.bar_containers:
        ax.bar_label(container, fmt="%.1f", padding=3)
    ax.margins(y=0.1)
    ax.set_ylabel("MAE (weekly deaths per 100,000)")
    ax.set_title("E1 and E2: error in 2023 and 2024")
    ax.legend()
    fig.savefig(RESULTS_DIR / "e1_e2_errors.png", dpi=150)
    plt.close(fig)

def save_metrics():
    run_id = str(uuid.uuid4())
    sql = """
        INSERT INTO model_metrics
        (run_id, model_name, test_name, metric_name, subset_name, value)
        VALUES (%s, %s, %s, %s, %s, %s)
    """
    with get_pg_connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, [(run_id, *metric) for metric in metrics])

def evaluate(mongo):
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    data = load_data()
    model = train_model(training_rows(data)).best_estimator_
    scores = heat_scores(model, data)
    predictions = errors_e1_e2(model, data)
    stability_e3(model, data, scores)
    heatwave = heatwave_e4(data, scores, "80+, July 2023")
    separate_scores = heat_scores(model, training_rows(data))
    separate = heatwave_e4(data, separate_scores, "80+, July 2023, separate score")
    heatwave["separate_score"] = heatwave["nuts_code"].map(
        separate.set_index("nuts_code")["pct_effect"])
    weather_use_e5(model, data)
    columns = ["model_name", "test_name", "metric_name", "subset_name", "value"]
    table = pd.DataFrame(metrics, columns=columns)
    heatwave_chart(heatwave)
    error_chart(table)
    save_metrics()
    save_table(mongo, "test_predictions", predictions)
    save_table(mongo, "heatwave_2023", heatwave)
    print(table.round(3).to_string(index=False))
    return len(metrics)

if __name__ == "__main__":
    run_parts({"evaluate": evaluate})