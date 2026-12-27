import pandas as pd
import pytest

from ride.series import chart_series


def records(times, values):
    return pd.DataFrame({"elapsed_s": [float(t) for t in times], "distance": 0.0, "power": values})


def test_short_ride_is_unchanged():
    result = chart_series(records(range(5), [1.0, 2, 3, 4, 5]), "power")
    assert result["value"].tolist() == [1, 2, 3, 4, 5]


def test_long_ride_is_averaged_down():
    result = chart_series(records(range(6000), [100.0, 200.0] * 3000), "power", max_points=1000)
    assert len(result) <= 1001
    assert result["value"].mean() == pytest.approx(150, abs=1)


def test_line_breaks_at_a_pause():
    result = chart_series(records([0, 1, 2, 60, 61], [1.0, 2, 3, 4, 5]), "power")
    assert result.loc[result["value"].isna(), "elapsed_s"].tolist() == [2.5]
    assert result["elapsed_s"].is_monotonic_increasing


def test_single_record():
    assert len(chart_series(records([0], [1.0]), "power")) == 1
