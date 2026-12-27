import numpy as np
import pytest

from ride.gears import (
    CASSETTES, assign_gears, diagnose, gear_usage, parse_teeth, wheel_circumference,
)
from tests.test_summary import track

RINGS, COGS, WHEEL = [50, 34], CASSETTES["11-30 (11단)"], 2.105


def speed_in(ring, cog, cadence):
    return ring / cog * cadence / 60 * WHEEL


@pytest.mark.parametrize("gear, cadence", [((34, 30), 60), ((34, 21), 80), ((50, 11), 95), ((50, 17), 90)])
def test_recovers_the_gear(gear, cadence):
    ride = track(np.arange(10), speed=speed_in(*gear, cadence), cadence=cadence, power=200)
    usage = gear_usage(ride, assign_gears(ride, RINGS, COGS, WHEEL))
    assert [row["gear"] for row in usage] == [gear]
    assert usage[0]["share"] == 1
    assert usage[0]["seconds"] == 9


def test_time_share_between_two_gears():
    cadence = 80
    t = np.arange(101)
    speed = np.where(t < 25, speed_in(34, 30, cadence), speed_in(34, 24, cadence))
    ride = track(t, speed=speed, cadence=cadence)
    usage = gear_usage(ride, assign_gears(ride, RINGS, COGS, WHEEL))
    assert [(row["gear"], row["share"]) for row in usage] == [((34, 30), 0.25), ((34, 24), 0.75)]


def test_coasting_and_impossible_ratios_are_ignored():
    coasting = track(np.arange(10), speed=10, cadence=0, power=0)
    soft = track(np.arange(10), speed=10, cadence=90, power=5)
    too_easy = track(np.arange(10), speed=1.3, cadence=100, power=100)
    for ride in (coasting, soft, too_easy):
        assert gear_usage(ride, assign_gears(ride, RINGS, COGS, WHEEL)) == []


def test_parse_teeth():
    assert parse_teeth("50-34") == [34, 50]
    assert parse_teeth("11, 12 13/14") == [11, 12, 13, 14]
    assert parse_teeth("") == parse_teeth("abc") == parse_teeth("5-200") == []


def test_cassettes_match_their_names():
    for name, cogs in CASSETTES.items():
        assert name.startswith(f"{cogs[0]}-{cogs[-1]} ({len(cogs)}단")
        assert cogs == sorted(set(cogs))


def climb_in(gear, cadence, seconds=600, new_cog=34):
    ride = track(np.arange(seconds + 1), speed=speed_in(*gear, cadence), cadence=cadence, power=200)
    return diagnose(ride, [{"first": 0, "last": seconds}], RINGS, COGS, WHEEL, new_cog)


def test_slow_cadence_in_the_lightest_gear_means_not_enough_gears():
    found = climb_in((34, 30), 51)
    assert found["total"]["verdict"] == found["climbs"][0]["verdict"] == "부족"
    assert found["total"]["at_lowest_share"] == 1
    assert found["total"]["advised"] == (34, 30)
    assert found["total"]["cadence_new"] == pytest.approx(51 * 34 / 30)
    assert found["lowest_used"] and not found["input_wrong"]


def test_slow_cadence_in_a_heavier_gear_means_gears_were_left():
    found = climb_in((34, 21), 54)
    assert found["total"]["verdict"] == "남음"
    # 가장 가벼운 30T(77rpm)가 27T(69rpm)보다 75rpm에 가깝다
    assert found["total"]["advised"] == (34, 30)
    assert found["total"]["cadence_advised"] == pytest.approx(54 * 30 / 21)
    # 34×15로 밟았다면 가장 가벼운 기어까지 갈 필요는 없다
    assert climb_in((34, 15), 54)["total"]["advised"] == (34, 21)
    assert not found["lowest_used"]


def test_good_cadence_is_not_a_gear_problem():
    total = climb_in((34, 24), 80)["total"]
    assert total["verdict"] == "유지"
    assert total["low_cadence"] is None and total["cadence_new"] is None


def test_impossible_ratio_means_wrong_input():
    assert climb_in((34, 36), 55)["input_wrong"]


def test_new_cassette_is_optional():
    assert climb_in((34, 30), 51, new_cog=None)["total"]["cadence_new"] is None


def test_no_diagnosis_without_climbs_or_cadence():
    ride = track(np.arange(100), speed=5, power=200)
    assert diagnose(ride, [{"first": 0, "last": 99}], RINGS, COGS, WHEEL) is None
    assert diagnose(ride, [], RINGS, COGS, WHEEL) is None


def test_stopping_and_coasting_do_not_count_as_slow_cadence():
    t = np.arange(600)
    ride = track(t, speed=speed_in(34, 24, 80), cadence=np.where(t < 300, 80, 0), power=np.where(t < 300, 200, 0))
    assert diagnose(ride, [{"first": 0, "last": 599}], RINGS, COGS, WHEEL)["total"]["low_share"] == 0


@pytest.mark.parametrize("text, meters", [
    ("700×30c", 2.143), ("700x30", 2.143), (" 700 X 25C ", 2.111), ("2143", 2.143), ("2105 mm", 2.105),
    ("", None), ("30", None), ("9999", None), ("26x2.0", None),
])
def test_wheel_circumference(text, meters):
    assert wheel_circumference(text) == (None if meters is None else pytest.approx(meters, abs=0.001))
