import numpy as np
import pytest

from ride.intensity import (
    HEART_RATE_ZONES, POWER_ZONES, best_averages, intensity, normalized_power, per_second, zones,
)
from tests.test_summary import track


def test_steady_hour_at_ftp_is_100_tss():
    result = intensity(track(np.arange(3601), speed=8, power=200, heart_rate=160), ftp=200, weight=80)
    assert result["np"] == pytest.approx(200)
    assert result["if"] == pytest.approx(1)
    assert result["tss"] == pytest.approx(100)
    assert result["vi"] == pytest.approx(1)
    assert result["ef"] == pytest.approx(1.25)
    assert result["work"] == pytest.approx(720)
    assert result["avg_wkg"] == pytest.approx(2.5)


def test_normalized_power_of_alternating_blocks():
    # 100W와 300W를 10분씩. 경계의 30초를 빼면 네제곱 평균과 같다.
    power = np.r_[np.full(600, 100.0), np.full(600, 300.0)]
    expected = ((100**4 + 300**4) / 2) ** 0.25
    assert normalized_power(power) == pytest.approx(expected, rel=0.01)
    assert normalized_power(power) > power.mean()


def test_values_that_need_missing_inputs_are_none():
    steady = track(np.arange(100), speed=8, power=200)
    result = intensity(steady, ftp=None, weight=None)
    assert [k for k, v in result.items() if v is None] == ["if", "tss", "ef", "avg_wkg"]
    assert set(intensity(track(np.arange(100), speed=8), 200, 70).values()) == {None}


def test_ride_shorter_than_30_seconds_has_no_np():
    assert intensity(track(np.arange(10), speed=8, power=200), 200, 70)["np"] is None


def test_per_second_skips_stops_and_fills_slow_recording():
    t = [0, 1, 5, 6, 300, 301]
    distance = [0, 10, 50, 60, 60, 70]
    values = per_second(track(t, speed=10, distance=distance, power=[1, 2, 3, 4, 5, 6]), "power")
    assert values.tolist() == [1, 2, 2, 2, 2, 3, 5]


def test_best_averages():
    values = np.r_[np.full(100, 100.0), np.full(5, 500.0), np.full(100, 100.0)]
    best = best_averages(values, [5, 10, 600])
    assert best == {5: pytest.approx(500), 10: pytest.approx(300)}


def test_zone_ranges_match_the_device_app():
    # GEOID 앱이 FTP 130, 최대 심박 198로 보여준 구간
    power = [z["range"] for z in zones(np.array([100.0]), 130, POWER_ZONES)]
    assert power == ["196 이상", "157–195", "137–156", "118–136", "98–117", "72–97", "0–71"]
    heart_rate = [z["range"] for z in zones(np.array([100.0]), 198, HEART_RATE_ZONES)]
    assert heart_rate == ["179 이상", "159–178", "139–158", "119–138", "100–118", "0–99"]


def test_zone_time_adds_up_and_boundary_belongs_to_the_lower_zone():
    result = zones(np.array([99.0, 100, 119, 120, 200, 250]), 200, HEART_RATE_ZONES)
    seconds = {z["name"]: z["seconds"] for z in result}
    assert seconds == {"최대": 2, "역치": 0, "유산소": 0, "지방 연소": 0, "가벼운 운동": 2, "휴식": 2}
    assert sum(z["share"] for z in result) == pytest.approx(1)
