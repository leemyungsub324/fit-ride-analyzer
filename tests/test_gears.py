import numpy as np
import pytest

from ride.gears import CASSETTES, assign_gears, gear_usage, parse_teeth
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
