import pytest

from tests.fit_builder import build_fit, ride_rows, run_rows
from tests.test_app import run_with, tiles

RUN = build_fit(run_rows(2400), ascent=200, sport=1)


def test_run_file_opens_the_run_screens():
    app = run_with(RUN)
    shown = tiles(app)
    assert "평균 페이스 (분/km)" in shown and "NP (W)" not in shown
    assert 160 < int(shown["케이던스 (spm)"]) < 180
    assert shown["IF"] == "–"
    laps = app.tabs[0].dataframe[0].value
    assert laps["구간 (km)"].tolist()[:3] == ["1", "2", "3"]
    assert [m.value.split("**")[1] for m in app.tabs[3].markdown[:4]] == ["페이싱", "주법", "오르막", "지구력"]
    assert len(app.tabs[1].get("vega_lite_chart")) == 8

    app.text_input[0].set_value("5:00").run()
    assert not app.exception
    assert float(tiles(app)["IF"]) > 0.8
    assert len(app.tabs[2].get("vega_lite_chart")) == 2


def test_wrong_threshold_pace_is_explained():
    app = run_with(RUN)
    app.text_input[0].set_value("빠르게").run()
    assert not app.exception
    assert "5:00처럼" in app.warning[0].value


@pytest.mark.parametrize("sensors", [(), ("heart_rate",), ("cadence",)])
def test_runs_without_sensors(sensors):
    app = run_with(build_fit(run_rows(1500, sensors), sport=1))
    assert not app.exception
    assert len(app.tabs[3].markdown) >= 4


def test_treadmill_run_with_only_heart_rate():
    rows = [{"timestamp": 1_100_000_000 + t, "heart_rate": 140} for t in range(1500)]
    app = run_with(build_fit(rows, sport=1))
    assert tiles(app)["평균 페이스 (분/km)"] == "–"


def test_file_with_only_timestamps_as_a_run():
    run_with(build_fit([{"timestamp": 1_100_000_000 + t} for t in range(5)], sport=1))


def test_unknown_sport_asks():
    app = run_with(build_fit(ride_rows(120), sport=None))
    assert "NP (W)" in tiles(app)
    app.radio[0].set_value("러닝").run()
    assert not app.exception
    assert "평균 페이스 (분/km)" in tiles(app)
