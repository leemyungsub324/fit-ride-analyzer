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
    assert len(app.get("vega_lite_chart")) == 3 - len(missing)


def test_broken_file_shows_an_error():
    assert len(run_with(b"not a fit file").error) == 1
