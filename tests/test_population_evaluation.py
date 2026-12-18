from pathlib import Path

import pandas as pd
import pytest
from scipy.stats import spearmanr
from sklearn.metrics import mean_absolute_error, root_mean_squared_error

import population_evaluation as e6


@pytest.fixture
def sample():
    # Saved E6 input, 80+, six regions, 2023 weeks 28 and 29.
    return pd.read_csv(Path(__file__).with_name("e6_sample.csv"))


def join(sample, predictions):
    keys = pd.MultiIndex.from_frame(sample[e6.DEATHS_KEYS])
    return e6.align(sample[e6.FIELDS], predictions[e6.PREDICTIONS], keys)


def test_match_by_key_not_position(sample):
    result = join(sample, sample.iloc[::-1])
    pd.testing.assert_frame_equal(result, sample.sort_values(e6.DEATHS_KEYS).reset_index(drop=True))


def test_unmatched_week(sample):
    with pytest.raises(ValueError, match="missing or unexpected"):
        join(sample, sample.iloc[1:])


def test_duplicate_prediction(sample):
    with pytest.raises(ValueError, match="Duplicate"):
        join(sample, pd.concat([sample, sample.iloc[:1]]))


def test_population_mismatch(sample):
    invalid = sample.copy()
    invalid.loc[0, "population"] = sample.loc[2, "population"]
    with pytest.raises(ValueError, match="population"):
        join(invalid, sample)


def test_band_metrics(sample):
    report = e6.evaluate_age(sample)
    assert [b["regions"] for b in report["bands"]] == [2, 2, 2]
    small = sample.nsmallest(4, "population")
    band = report["bands"][0]
    mae = mean_absolute_error(small.rate, small.gradient_boosting)
    assert band["mae"] == pytest.approx(mae)
    assert band["rmse"] == pytest.approx(root_mean_squared_error(small.rate, small.gradient_boosting))
    assert band["improvement_pct"] == pytest.approx(100 * (1 - mae / mean_absolute_error(small.rate, small.baseline)))


def test_one_observation_per_region_for_correlation(sample):
    errors = abs(sample.rate - sample.gradient_boosting).groupby(sample.nuts_code).mean()
    populations = sample.groupby("nuts_code").population.first()
    assert e6.evaluate_age(sample)["spearman_rho"] == pytest.approx(spearmanr(populations, errors).statistic)


def test_zero_baseline_has_no_percentage():
    assert e6.improvement(1, 0) is None
