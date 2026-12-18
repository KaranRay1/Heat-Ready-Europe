import pandas as pd
import pytest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from db import WEATHER_COLUMNS

@pytest.fixture
def data():
    rows = []
    for year in [2015, 2016, 2017, 2018, 2019, 2023]:
        row = {"nuts_code": "ES30", "age_group": "Y_GE80", "iso_year": year, "iso_week": 29}
        row["population"] = 100000
        row["rate_per_100k"] = year - 2000
        for column in WEATHER_COLUMNS:
            row[column] = 40 if year == 2023 else 30
        rows.append(row)
    return pd.DataFrame(rows)