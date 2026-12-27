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


def tiles(app: AppTest) -> dict:
    return {m.label: m.value for m in app.metric}


@pytest.mark.parametrize(
    "sensors, missing",
    [
        (("power", "heart_rate", "cadence"), []),
        (("heart_rate", "cadence"), ["파워"]),
        (("power", "cadence"), ["심박"]),
        ((), ["파워", "심박", "케이던스"]),
    ],
)
def test_missing_sensors_show_a_notice(sensors, missing):
    app = run_with(build_fit(ride_rows(120, sensors=sensors), ftp=170))
    notices = [m.value for m in app.tabs[1].info]
    for name in ("파워", "심박", "케이던스"):
        assert (f"이 파일에는 {name} 기록이 없습니다." in notices) == (name in missing)
    # 속도, 고도, 경사도는 센서와 상관없이 나온다
    assert len(app.tabs[1].get("vega_lite_chart")) == 3 + 3 - len(missing)


def test_all_graphs_with_full_sensors():
    sensors = ("power", "heart_rate", "cadence", "temperature",
               "right_balance", "left_smoothness", "right_smoothness")
    app = run_with(build_fit(ride_rows(300, sensors)))
    assert not app.tabs[1].info
    assert len(app.tabs[1].get("vega_lite_chart")) == 9
    app.radio[1].set_value("시간").run()
    assert not app.exception


def test_summary_tiles_and_laps():
    app = run_with(build_fit(ride_rows(1200), ascent=88, calories=300))
    shown = tiles(app)
    assert shown["거리 (km)"] == "9.59"
    assert shown["이동 시간"] == "0:19:59"
    assert shown["획득고도 (m)"] == "88"
    assert shown["평균 속도 (km/h)"] == "28.8"
    assert shown["열량 (kcal)"] == "300"
    assert app.dataframe[1].value["구간 (km)"].tolist() == ["0 – 5", "5 – 9.6"]


def test_ftp_and_weight_can_be_typed_in():
    app = run_with(build_fit(ride_rows(1200)))
    assert tiles(app)["IF"] == tiles(app)["평균 W/kg"] == "–"
    assert "FTP" in app.tabs[2].info[0].value
    app.number_input[0].set_value(200).run()
    app.number_input[1].set_value(70.0).run()
    assert not app.exception
    assert not app.tabs[2].info
    # NP는 정수로 표시되므로 반올림 차이를 허용한다
    assert float(tiles(app)["IF"]) == pytest.approx(int(tiles(app)["NP (W)"]) / 200, abs=0.01)
    assert tiles(app)["평균 W/kg"] != "–"


def hilly(sensors=("power", "heart_rate", "cadence")):
    """2km마다 60m를 오르내린다."""
    rows = ride_rows(3000, sensors)
    for row in rows:
        position = row["distance"] % 4000
        row["altitude"] = 50 + min(position, 4000 - position) * 0.03
    return rows


def test_analysis_tab():
    app = run_with(build_fit(hilly(), weight=70))
    tab = app.tabs[3]
    pacing, climbs, gears, course = (table.value for table in tab.dataframe)
    assert pacing[""].tolist()[0] == "평균 파워 (W)"
    assert len(climbs) == 6 and (climbs["W/kg"] != "–").all()
    assert len(gears) == 6
    assert course["구간"].tolist()[:2] == ["오르막 1", "내리막"]
    assert not tab.info

    # 직접 적은 톱니 수는 AppTest가 지원하지 않아 브라우저에서 확인한다
    tab.selectbox[0].set_value("11-34 (11단)").run()
    assert not app.exception
    assert "최저단 34×34 비율" in app.tabs[3].dataframe[2].value.columns
    app.tabs[3].text_input[0].set_value("?").run()
    assert not app.exception
    assert len(app.tabs[3].warning) == 1


@pytest.mark.parametrize(
    "sensors", [("heart_rate", "cadence"), ("power", "cadence"), ("power", "heart_rate"), ()]
)
def test_analysis_tab_with_missing_sensors(sensors):
    app = run_with(build_fit(hilly(sensors)))
    notices = [m.value for m in app.tabs[3].info]
    assert any("디커플링" in n for n in notices) == ({"power", "heart_rate"} - set(sensors) != set())
    assert any("기어" in n for n in notices) == ("cadence" not in sensors)


def test_device_settings_fill_the_inputs():
    app = run_with(build_fit(ride_rows(60), ftp=130, weight=67))
    assert [box.value for box in app.number_input] == [130, 67.0, 145]


@pytest.mark.parametrize("metric", ["속도", "파워", "심박", "고도"])
def test_route_color_can_be_switched(metric):
    app = run_with(build_fit(ride_rows(300, pause=(100, 120))))
    app.radio[0].set_value(metric).run()
    assert not app.exception


def test_file_with_only_timestamps():
    app = run_with(build_fit([{"timestamp": 1_100_000_000 + t} for t in range(5)]))
    assert tiles(app)["거리 (km)"] == "–"
    assert len(app.get("vega_lite_chart")) == 0


def test_single_record_file():
    run_with(build_fit(ride_rows(1)))


def test_broken_file_shows_an_error():
    assert len(run_with(b"not a fit file").error) == 1


@pytest.mark.parametrize("data", [None, b"not a fit file", build_fit(ride_rows(60))])
def test_credit_is_always_at_the_bottom(data):
    app = run_with(data) if data else AppTest.from_file(APP).run()
    assert not app.exception
    assert app.caption[-1].value.startswith("© 2026 이명섭")
