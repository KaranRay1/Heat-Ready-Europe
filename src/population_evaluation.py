"""E6: evaluate saved weekly predictions by age-specific population size."""
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from db import (AGE_GROUPS, DEATHS_KEYS, SUMMER_WEEKS, TEST_YEARS,
                get_mongo_db, get_pg_connection, used_regions)

SQL = """
    SELECT d.nuts_code, d.age_group, d.iso_year, d.iso_week,
           p.population, d.population, d.deaths, d.rate_per_100k
    FROM weekly_deaths_clean d
    LEFT JOIN population_clean p
      ON p.nuts_code = d.nuts_code AND p.age_group = d.age_group AND p.year = d.iso_year
    WHERE d.iso_year = ANY(%s)
"""
FIELDS = DEATHS_KEYS + ["population", "stored_population", "deaths", "rate"]
PREDICTIONS = DEATHS_KEYS + ["baseline", "gradient_boosting"]


def align(actual, predictions, expected):
    for table, columns in [(actual, FIELDS), (predictions, PREDICTIONS)]:
        if not set(columns).issubset(table) or table[columns].isna().any().any():
            raise ValueError("Missing E6 inputs. Check the pipeline and run evaluation first.")
        keys = pd.MultiIndex.from_frame(table[DEATHS_KEYS])
        if not keys.is_unique or len(keys) != len(expected) or not keys.isin(expected).all():
            raise ValueError("Duplicate, missing or unexpected region/age/year/week keys")
    data = actual.merge(predictions, on=DEATHS_KEYS, validate="one_to_one")
    values = data[["population", "deaths", "rate", "gradient_boosting", "baseline"]]
    if not np.isfinite(values.to_numpy(dtype=float)).all() or (data.deaths < 0).any():
        raise ValueError("Invalid E6 numeric inputs")
    if (data.population <= 0).any() or not data.population.eq(data.stored_population).all():
        raise ValueError("Invalid or inconsistent population")
    if not np.allclose(data.rate, data.deaths * 100000 / data.population, rtol=1e-9):
        raise ValueError("Mortality rates disagree with observed counts")
    return data.sort_values(DEATHS_KEYS).reset_index(drop=True)


def load_inputs(mongo):
    regions = used_regions(mongo)
    if len(regions) != 73:
        raise ValueError("E6 requires the 73 study regions")
    expected = pd.MultiIndex.from_product([regions, AGE_GROUPS, TEST_YEARS, SUMMER_WEEKS])
    with get_pg_connection() as conn:
        actual = pd.DataFrame(conn.execute(SQL, (TEST_YEARS,)).fetchall(), columns=FIELDS)
    projection = dict.fromkeys(PREDICTIONS, 1)
    projection["_id"] = 0
    docs = mongo["test_predictions"].find({"iso_year": {"$in": TEST_YEARS}}, projection)
    return align(actual, pd.DataFrame(list(docs)), expected)


def improvement(mae, baseline_mae):
    return None if baseline_mae == 0 else 100 * (1 - mae / baseline_mae)


def evaluate_age(rows):
    # Each region contributes one population and one MAE to the correlation.
    errors = (rows.gradient_boosting - rows.rate).abs()
    baseline = (rows.baseline - rows.rate).abs()
    regions = rows.assign(error=errors).groupby("nuts_code").agg(
        population=("population", "mean"), mae=("error", "mean"))
    rho = None
    if regions.population.nunique() > 1 and regions.mae.nunique() > 1:
        rho = float(spearmanr(regions.population, regions.mae).statistic)

    # Keep regions with identical populations together at the cut points.
    lower, upper = regions.population.quantile([1/3, 2/3])
    sizes = pd.Series("medium", index=regions.index)
    sizes[regions.population <= lower] = "small"
    sizes[regions.population > upper] = "large"
    bands = []
    for size in ("small", "medium", "large"):
        populations = regions.loc[sizes == size, "population"]
        if populations.empty:
            raise ValueError("Too few distinct populations for three size groups")
        mask = rows.nuts_code.isin(populations.index)
        mae = float(errors[mask].mean())
        base = float(baseline[mask].mean())
        bands.append(dict(size=size, regions=len(populations), observations=int(mask.sum()),
                          min_population=float(populations.min()), max_population=float(populations.max()),
                          mae=mae, rmse=float(np.sqrt((errors[mask] ** 2).mean())),
                          baseline_mae=base, improvement_pct=improvement(mae, base)))
    return dict(spearman_rho=rho, bands=bands)


def evaluate(data):
    return [dict(age_group=age, **evaluate_age(rows)) for age, rows in data.groupby("age_group")]


def publish(mongo, data):
    # One atomic document per input snapshot. Repeating E6 updates that document.
    digest = sha256(data.to_csv(index=False, lineterminator="\n").encode()).hexdigest()
    results = mongo["population_evaluation"]
    key = {"experiment": "E6", "input_sha256": digest}
    report = dict(**key, years=TEST_YEARS, observations=len(data), ages=evaluate(data))
    results.create_index([("experiment", 1), ("input_sha256", 1)], unique=True)
    results.replace_one(key, report, upsert=True)
    rows = list(results.aggregate([
        {"$match": key},
        {"$unwind": "$ages"},
        {"$unwind": "$ages.bands"},
        {"$replaceRoot": {"newRoot": {"$mergeObjects": [
            "$ages.bands", {"age_group": "$ages.age_group", "spearman_rho": "$ages.spearman_rho"}
        ]}}},
    ]))
    if len(rows) != len(AGE_GROUPS) * 3 or sum(r["observations"] for r in rows) != len(data):
        raise RuntimeError("Incomplete E6 readback")
    return pd.DataFrame(rows)


if __name__ == "__main__":
    db = get_mongo_db()
    try:
        summary = publish(db, load_inputs(db))
        output = Path(__file__).resolve().parents[1] / "results" / "population_evaluation.csv"
        output.parent.mkdir(exist_ok=True)
        summary.to_csv(output, index=False)
        print(summary.round(4).to_string(index=False))
        print("Saved", output)
    finally:
        db.client.close()
