import numpy as np
import pytest

from ride.climbs import course, find_climbs
from ride.summary import stops
from tests.test_summary import track


def ride(km, height, noise=0.0, speed=5.0, **columns):
    """km 지점마다 height를 지나는 코스를 일정한 속도로 달린다."""
    t = np.arange(int(km[-1] * 1000 / speed) + 1)
    altitude = np.interp(t * speed / 1000, km, height)
    altitude += noise * np.where(t % 2, 1, -1)
    return track(t, speed=speed, distance=t * speed, altitude=altitude, **columns)


def test_finds_one_climb_with_its_numbers():
    climb, = find_climbs(ride([0, 2, 4, 6], [50, 50, 150, 150], power=200, cadence=70))
    assert climb["start"] == pytest.approx(2000, abs=150)
    assert climb["end"] == pytest.approx(4000, abs=150)
    assert climb["height"] == pytest.approx(100, abs=3)
    assert climb["grade"] == pytest.approx(5, abs=0.4)
    assert climb["max_grade"] == pytest.approx(5, abs=0.1)
    assert climb["avg_power"] == pytest.approx(200)
    assert climb["avg_cadence"] == pytest.approx(70)
    assert climb["vam"] == pytest.approx(900, abs=60)  # 5m/s로 5%


def test_noise_and_small_bumps_are_not_climbs():
    assert find_climbs(ride([0, 10], [50, 50], noise=1.5)) == []
    assert find_climbs(ride([0, 1, 1.4, 1.8, 3], [50, 50, 66, 50, 50])) == []
    assert find_climbs(ride([0, 10], [50, 150])) == []  # 1% 경사


def test_short_dip_does_not_split_a_climb():
    assert len(find_climbs(ride([0, 1, 2, 2.15, 3.15, 4], [0, 0, 60, 56, 116, 116]))) == 1


def test_big_descent_splits_climbs():
    assert len(find_climbs(ride([0, 1, 2, 3, 4, 5], [0, 0, 60, 0, 60, 60]))) == 2


def test_stop_at_the_top_is_not_part_of_the_climb():
    t = np.arange(1601)
    moving = np.minimum(t, 400) + np.maximum(t - 1000, 0)  # 2km에서 10분 정차
    distance = moving * 5.0
    ride_ = track(t, speed=np.where((t >= 400) & (t < 1000), 0, 5), distance=distance,
                  altitude=np.interp(distance, [0, 2000, 5000], [0, 100, 100]))
    climb, = find_climbs(ride_)
    assert climb["elapsed_time"] < 600


def test_course_lists_everything_in_order():
    ride_ = ride([0, 3, 5, 7, 10], [50, 50, 150, 50, 50])
    parts = course(ride_, find_climbs(ride_), stops(ride_))
    assert [p["kind"] for p in parts] == ["평지", "오르막", "내리막", "평지"]
    for before, after in zip(parts, parts[1:]):
        assert before["end"] <= after["start"]
    assert parts[2]["height"] == pytest.approx(-100, abs=5)
    assert parts[2]["vam"] is None


def test_without_altitude_or_distance():
    t = np.arange(1000)
    for data in (track(t, speed=5, distance=t * 5), track(t, altitude=t * 0.5, power=100),
                 track([0], altitude=5, distance=0)):
        assert find_climbs(data) == []
        assert course(data, [], stops(data)) == []
