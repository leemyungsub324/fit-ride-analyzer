import numpy as np
import pytest

from ride.pacing import climb_pacing, decoupling, ftp_too_low, halves
from tests.test_summary import track

T = np.arange(3601)


def ride(power, heart_rate, **columns):
    return track(T, speed=8, distance=T * 8, power=power, heart_rate=heart_rate, **columns)


def test_even_ride_has_no_decoupling():
    parts = halves(ride(200, 150))
    assert [p["moving_time"] for p in parts] == [pytest.approx(1800, abs=1)] * 2
    assert decoupling(parts) == pytest.approx(0)


def test_fading_power_at_the_same_heart_rate():
    # 참고 리포트의 값: 137W에서 118W, 심박은 162로 같다
    parts = halves(ride(np.where(T <= 1800, 137, 118), 162))
    assert parts[0]["avg_power"] == pytest.approx(137)
    assert parts[1]["avg_power"] == pytest.approx(118, abs=0.1)
    assert decoupling(parts) == pytest.approx(13.9, abs=0.1)


def test_halves_split_moving_time_not_elapsed_time():
    # 900초 달리고 1시간 쉰 뒤 900초를 더 달린다
    t = np.r_[0:901, 4500:5401]
    parts = halves(track(t, speed=8, distance=np.r_[0:901, 900:1801] * 8, power=200))
    assert [p["moving_time"] for p in parts] == [pytest.approx(900, abs=1)] * 2
    assert parts[1]["distance"] == pytest.approx(7200, abs=10)


def test_late_heart_rate_strap_does_not_distort_decoupling():
    # 처음 10분은 심박 없이 300W, 그 뒤로는 계속 200W에 150bpm
    parts = halves(ride(np.where(T < 600, 300, 200), np.where(T < 600, np.nan, 150)))
    assert decoupling(parts) == pytest.approx(0)


def test_missing_sensors_and_short_rides():
    assert decoupling(halves(ride(np.nan, 150))) is None
    assert decoupling(halves(ride(200, np.nan))) is None
    assert halves(track(np.arange(600), speed=8, power=200)) is None


CLIMBS = [{"first": 0, "last": 600}, {"first": 3000, "last": 3600}]


def test_hard_early_climb_and_the_drop_after_it():
    found = climb_pacing(ride(np.where(T <= 1800, 220, 165), 150), CLIMBS, ftp=200)
    early, late = found["climbs"]
    assert (early["over"], late["over"]) == (True, False)
    assert (early["late"], late["late"]) == (False, True)
    assert early["intensity"] == pytest.approx(1.1)
    assert found["drop"] == pytest.approx(25)


def test_short_climbs_may_be_harder():
    power = ride(210, 150)
    assert not climb_pacing(power, [{"first": 0, "last": 240}], ftp=200)["climbs"][0]["over"]
    assert climb_pacing(power, [{"first": 0, "last": 600}], ftp=200)["climbs"][0]["over"]


def test_climb_pacing_without_ftp_or_power():
    found = climb_pacing(ride(200, 150), CLIMBS, ftp=None)
    assert found["climbs"][0]["intensity"] is None and not found["climbs"][0]["over"]
    assert found["drop"] == pytest.approx(0)
    assert climb_pacing(ride(200, 150), CLIMBS[:1], ftp=200)["drop"] is None
    assert climb_pacing(ride(np.nan, 150), CLIMBS, ftp=200) is None
    assert climb_pacing(ride(200, 150), [], ftp=200) is None


def test_ftp_that_the_ride_itself_disproves():
    assert ftp_too_low(ride(152, 150), 130)
    assert not ftp_too_low(ride(152, 150), 170)
    assert not ftp_too_low(ride(np.nan, 150), 130)
    # 짧게 세게 탄 것만으로는 FTP가 낮다고 보지 않는다
    short = np.arange(900)
    assert not ftp_too_low(track(short, speed=8, power=250), 200)
