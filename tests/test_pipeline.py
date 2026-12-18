import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
import clean
import clean_weather
import db
import evaluate
import ingest
import model

EUROSTAT_TEXT = (
    "freq,age,sex,unit,geo\\TIME_PERIOD\t2023-W28 \t2023-W29 \n"
    "W,Y_GE80,T,NR,ES30\t500 \t533 \n"
    "W,Y_GE80,M,NR,ES30\t200 \t250 \n"
    "W,Y_GE80,T,NR,DE30\t400 \t410 \n"
)

class TemperatureModel:
    def predict(self, rows):
        return rows["temp_max"].to_numpy()

def test_split_value():
    assert ingest.split_value("412 p") == (412, "p")
    assert ingest.split_value("412 ") == (412, None)

def test_missing_value_is_not_zero():
    assert ingest.split_value(": ") == (None, None)

def test_text_instead_of_number():
    with pytest.raises(ValueError):
        ingest.split_value("abc")

@pytest.mark.parametrize("value", ["  ", "abc", "-1"])
def test_invalid_population_stops_before_save(monkeypatch, value):
    table = pd.DataFrame({
        "geo": ["ES30", "ES30"], "age": ["Y80-84", "Y85-89"],
        "period": ["2023", "2023"], "value": ["412 p", value],
    })
    monkeypatch.setattr(ingest, "read_eurostat", lambda path, years: table)
    monkeypatch.setattr(ingest, "save_rows", lambda sql, rows: pytest.fail("Unexpected write"))
    with pytest.raises(ValueError, match="Invalid population.*ES30.*Y85-89.*2023"):
        ingest.load_population(None)


def test_read_eurostat(tmp_path):
    path = tmp_path / "small.tsv"
    path.write_text(EUROSTAT_TEXT)
    table = ingest.read_eurostat(path, ["2023-W28", "2023-W29"])
    assert list(table["geo"]) == ["ES30", "ES30"]
    assert list(table["value"]) == ["500 ", "533 "]

def test_missing_week(tmp_path):
    path = tmp_path / "small.tsv"
    path.write_text(EUROSTAT_TEXT)
    with pytest.raises(ValueError, match="2023-W30"):
        ingest.read_eurostat(path, ["2023-W29", "2023-W30"])

def test_web_page_instead_of_data_file():
    with pytest.raises(ValueError, match="did not send a data file"):
        ingest.check_download("deaths.tsv.gz", b"<html>Error</html>")

@pytest.mark.parametrize("bands, error", [
    (["Y80-84", "Y_GE90"], "Missing age band"),
    (["Y80-84", "Y85-89", "Y85-89", "Y_GE90"], "Duplicate age band"),
])
def test_invalid_population_bands(bands, error):
    table = pd.DataFrame({
        "nuts_code": "ES30", "year": 2023, "age_code": bands, "population": 100,
    })
    with pytest.raises(ValueError, match=error):
        clean.group_ages(table)


def test_group_ages():
    table = pd.DataFrame({
        "nuts_code": "ES30",
        "year": 2023,
        "age_code": ["Y80-84", "Y85-89", "Y_GE90", "Y_GE85", "TOTAL"],
        "population": [100, 60, 40, 100, 900],
    })
    groups = clean.group_ages(table)
    assert list(groups["age_group"]) == ["Y_GE80"]
    assert list(groups["population"]) == [200]

def test_longest_hot_run():
    assert clean_weather.longest_hot_run([False] * 7) == 0
    assert clean_weather.longest_hot_run([True] * 7) == 7
    assert clean_weather.longest_hot_run([True, True, False, True, True, True, False]) == 3

def test_region_without_population():
    keys = {"nuts_code": ["ES30"], "iso_year": [2023]}
    deaths = pd.DataFrame({**keys, "age_group": "Y_GE80", "iso_week": 29, "deaths": 533})
    weather = pd.DataFrame({**keys, "iso_week": 29, "temp_max": 37.4})
    population = pd.DataFrame({
        "nuts_code": ["EL54"], "age_group": "Y_GE80", "iso_year": 2023, "population": 1000,
    })
    with pytest.raises(ValueError, match="no deaths, population or weather"):
        clean.join_tables(deaths, population, weather)

def test_quality_row():
    table = pd.DataFrame({"region": ["ES30", "ES30"], "population": [100, None]})
    row = clean.quality_row("test", table, ["region"], 3)
    assert row["expected_rows"] == 3
    assert row["saved_rows"] == 2
    assert row["duplicate_rows"] == 1
    assert row["empty_values"] == 1
    with pytest.raises(ValueError, match="test: expected 3 rows, saved 2, duplicate rows: 1, empty values: 1"):
        clean.validate_quality(row)


def test_empty_population_with_correct_row_count():
    table = pd.DataFrame({"region": ["ES30"], "population": [None]})
    row = clean.quality_row("population_clean", table, ["region"], 1)
    with pytest.raises(ValueError, match="^population_clean: empty values: 1$"):
        clean.validate_quality(row)


def test_complete_population_passes_quality_check():
    table = pd.DataFrame({"region": ["ES30"], "population": [375748]})
    clean.validate_quality(clean.quality_row("population_clean", table, ["region"], 1))


def test_missing_setting(monkeypatch):
    monkeypatch.delenv("PGHOST", raising=False)
    with pytest.raises(RuntimeError, match="Missing setting PGHOST"):
        db.get_setting("PGHOST")

def test_baseline(data):
    train = model.training_rows(data)
    test = data[data["iso_year"] == 2023]
    assert list(model.baseline_predict(train, test)) == [17]

def test_test_year_in_training_rows(data):
    with pytest.raises(ValueError, match="2023"):
        model.check_training_years(data)

def test_heat_score(data):
    score = model.heat_scores(TemperatureModel(), data).iloc[0]
    assert score["hot_weeks"] == 1
    assert score["pct_effect"] == pytest.approx(33.33, abs=0.01)
    assert score["extra_deaths_per_hot_week"] == pytest.approx(10)
    assert score["rank"] == 1

def test_errors_for_three_models():
    rows = pd.DataFrame({"rate_per_100k": [10, 20], "baseline": [14, 24], "no_weather": [12, 22],
                         "gradient_boosting": [10, 21]})
    evaluate.metrics.clear()
    evaluate.add_errors("E1", "all weeks", rows)
    mae = [metric[4] for metric in evaluate.metrics if metric[2] == "MAE"]
    assert mae == [4, 2, 0.5]

def test_portal_without_databases(monkeypatch):
    monkeypatch.setenv("MONGO_PORT", "1")
    page = AppTest.from_file("../src/app.py", default_timeout=60).run()
    assert not page.exception
    assert "Check Docker" in page.error[0].value