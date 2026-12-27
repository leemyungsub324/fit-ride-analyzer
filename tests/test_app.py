from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tests.fit_builder import build_fit, ride_rows

APP = str(Path(__file__).parent.parent / "app.py")


def run_with(data: bytes) -> AppTest:
    app = AppTest.from_file(APP, default_timeout=30).run()
    app.file_uploader[0].upload("ride.fit", data).run()
    assert not app.exception
    return app


def test_starts_without_a_file():
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    assert not app.error


@pytest.mark.parametrize(
    "sensors, missing",
    [
        (("power", "heart_rate", "cadence"), []),
        (("heart_rate", "cadence"), ["파워"]),
        (("power", "cadence"), ["심박"]),
        ((), ["파워", "심박", "케이던스"]),
    ],
)
def test_shows_charts_or_a_notice(sensors, missing):
    app = run_with(build_fit(ride_rows(120, sensors=sensors)))
    assert [m.value for m in app.info] == [f"이 파일에는 {name} 기록이 없습니다." for name in missing]
    # 지도와 고도 프로필 2개는 센서와 상관없이 나온다
    assert len(app.get("vega_lite_chart")) == 2 + 3 - len(missing)


def test_summary_tiles_and_laps():
    app = run_with(build_fit(ride_rows(1200), ascent=88, calories=300))
    tiles = {m.label: m.value for m in app.metric}
    assert tiles["거리"] == "9.59 km"
    assert tiles["이동 시간"] == "0:19:59"
    assert tiles["획득고도"] == "88 m"
    assert tiles["평균 속도"] == "28.8 km/h"
    assert tiles["소모 열량"] == "300 kcal"
    assert app.dataframe[0].value["구간 (km)"].tolist() == ["0 – 5", "5 – 9.6"]


@pytest.mark.parametrize("metric", ["속도", "파워", "심박", "고도"])
def test_route_color_can_be_switched(metric):
    app = run_with(build_fit(ride_rows(300, pause=(100, 120))))
    app.radio[0].set_value(metric).run()
    assert not app.exception


def test_file_with_only_timestamps():
    app = run_with(build_fit([{"timestamp": 1_100_000_000 + t} for t in range(5)]))
    assert {m.label: m.value for m in app.metric}["거리"] == "–"
    assert len(app.get("vega_lite_chart")) == 0


def test_single_record_file():
    run_with(build_fit(ride_rows(1)))


def test_broken_file_shows_an_error():
    assert len(run_with(b"not a fit file").error) == 1
