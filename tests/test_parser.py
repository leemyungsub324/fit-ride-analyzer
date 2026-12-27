import pytest

from ride.parser import FitFileError, parse_fit
from tests.fit_builder import START, build_fit, ride_rows

COLUMNS = [
    "timestamp", "elapsed_s", "power", "heart_rate", "cadence", "speed", "altitude", "distance",
    "latitude", "longitude", "grade", "temperature", "left_smoothness", "right_smoothness",
    "stance_time", "vertical_oscillation", "step_length", "right_balance",
]


def test_reads_all_sensor_values():
    row = {
        "timestamp": START, "power": 210, "heart_rate": 151, "cadence": 88,
        "speed": 8.5, "altitude": 123.4, "distance": 1234.56,
        "latitude": 0.0123, "longitude": -0.0456, "grade": -5.25, "temperature": -3,
        "left_smoothness": 27.5, "right_smoothness": 28, "right_balance": 51,
    }
    ride = parse_fit(build_fit([row]))
    record = ride.records.iloc[0]
    assert list(ride.records.columns) == COLUMNS
    assert record["timestamp"].isoformat() == "2024-11-08T11:33:20+00:00"
    for name in ("power", "heart_rate", "cadence", "speed", "altitude", "distance",
                 "grade", "temperature", "left_smoothness", "right_smoothness", "right_balance"):
        assert record[name] == pytest.approx(row[name])
    assert record["latitude"] == pytest.approx(0.0123, abs=1e-6)
    assert record["longitude"] == pytest.approx(-0.0456, abs=1e-6)
    assert not ride.truncated


def test_reads_device_totals_only_when_present():
    rows = ride_rows(5)
    assert parse_fit(build_fit(rows)).device_totals == {}
    assert parse_fit(build_fit(rows, ascent=611)).device_totals == {"total_ascent": 611}


@pytest.mark.parametrize(
    "sensors", [("heart_rate", "cadence"), ("power", "cadence"), ("power", "heart_rate"), ()]
)
def test_missing_sensors_become_empty_columns(sensors):
    ride = parse_fit(build_fit(ride_rows(60, sensors=sensors)))
    assert list(ride.records.columns) == COLUMNS
    for name in ("power", "heart_rate", "cadence"):
        assert ride.records[name].notna().any() == (name in sensors)


def test_invalid_values_become_empty():
    rows = [{"timestamp": START, "power": None, "heart_rate": None, "right_balance": None}]
    record = parse_fit(build_fit(rows)).records.iloc[0]
    assert record[["power", "heart_rate", "right_balance"]].isna().all()


def test_reads_rider_settings_saved_on_the_device():
    rows = ride_rows(5)
    assert parse_fit(build_fit(rows)).settings == {}
    assert parse_fit(build_fit(rows, ftp=130, weight=67.5)).settings == {"ftp": 130, "weight": 67.5}
    assert parse_fit(build_fit(rows, ftp=0)).settings == {}


def test_zero_is_kept_for_power_and_cadence_but_not_heart_rate():
    rows = [
        {"timestamp": START, "power": 200, "cadence": 90, "heart_rate": 140},
        {"timestamp": START + 1, "power": 0, "cadence": 0, "heart_rate": 0},
    ]
    second = parse_fit(build_fit(rows)).records.iloc[1]
    assert second["power"] == 0
    assert second["cadence"] == 0
    assert second["heart_rate"] != second["heart_rate"]


def test_pause_is_preserved_in_elapsed_time():
    records = parse_fit(build_fit(ride_rows(100, pause=(40, 30)))).records
    assert len(records) == 70
    assert records["elapsed_s"].iloc[-1] == 99
    assert records["elapsed_s"].diff().max() == 31


def test_duplicate_and_unordered_timestamps_are_cleaned():
    rows = [{"timestamp": START + t, "power": p} for t, p in [(1, 10), (0, 20), (1, 30)]]
    records = parse_fit(build_fit(rows)).records
    assert records["elapsed_s"].tolist() == [0, 1]
    assert records["power"].tolist() == [20, 30]


def test_truncated_file_keeps_the_readable_part():
    data = build_fit(ride_rows(100))
    ride = parse_fit(data[: len(data) // 2])
    assert ride.truncated
    assert 0 < len(ride.records) < 100


@pytest.mark.parametrize("data", [b"", b"not a fit file", b"\x00" * 200])
def test_non_fit_data_raises_a_readable_error(data):
    with pytest.raises(FitFileError):
        parse_fit(data)


def test_fit_without_records_raises_a_readable_error():
    with pytest.raises(FitFileError, match="라이딩 기록이 없습니다"):
        parse_fit(build_fit([]))
