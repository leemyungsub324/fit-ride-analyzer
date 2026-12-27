import numpy as np
import pandas as pd
import pytest

from ride.parser import parse_fit
from ride.summary import laps, stops, summarize, value_range
from ride.track import build_track
from tests.fit_builder import build_fit, ride_rows

COLUMNS = [
    "power", "heart_rate", "cadence", "speed", "altitude", "distance", "latitude", "longitude",
    "grade", "temperature", "left_smoothness", "right_smoothness", "right_balance",
    "stance_time", "vertical_oscillation", "step_length",
]


def track(seconds, **columns):
    """주지 않은 열은 NaN인 표로 build_track을 부른다."""
    data = {"elapsed_s": np.asarray(seconds, dtype=float)}
    for name in COLUMNS:
        data[name] = np.broadcast_to(np.asarray(columns.get(name, np.nan), dtype=float), len(seconds))
    return build_track(pd.DataFrame(data))


def test_steady_ride():
    t = np.arange(1001)
    summary = summarize(track(t, speed=10, distance=t * 10, power=200, heart_rate=150, cadence=90))
    assert summary["distance"] == 10000
    assert summary["moving_time"] == summary["elapsed_time"] == 1000
    assert summary["avg_speed"] == pytest.approx(10)
    assert summary["avg_power"] == pytest.approx(200)
    assert summary["avg_heart_rate"] == pytest.approx(150)


def test_autopause_gap_is_elapsed_but_not_moving():
    t = np.r_[0:101, 400:501]
    distance = np.r_[0:101, 100:201] * 10
    summary = summarize(track(t, speed=10, distance=distance))
    assert summary["elapsed_time"] == 500
    assert summary["moving_time"] == 200


def test_standing_still_without_autopause_is_not_moving_and_not_averaged():
    t = np.arange(301)
    riding = t < 100
    result = summarize(
        track(
            t,
            speed=np.where(riding, 10, 0),
            distance=np.minimum(t, 100) * 10,
            power=np.where(riding, 200, 0),
            heart_rate=np.where(riding, 150, 90),
        )
    )
    assert result["moving_time"] == 100
    assert result["avg_power"] == pytest.approx(200)
    assert result["avg_heart_rate"] == pytest.approx(150)


def test_recording_gap_while_riding_counts_as_moving():
    summary = summarize(track([0, 1, 61, 62], speed=10, distance=[0, 10, 610, 620]))
    assert summary["moving_time"] == 62
    assert summary["avg_speed"] == pytest.approx(10)


def test_average_is_weighted_by_time_between_records():
    summary = summarize(track([0, 1, 10], speed=10, distance=[0, 10, 100], power=[100, 200, 0]))
    assert summary["avg_power"] == pytest.approx((100 * 1 + 200 * 9) / 10)


def test_coasting_counts_for_power_but_not_cadence():
    t = np.arange(101)
    pedaling = t < 50
    summary = summarize(
        track(t, speed=10, distance=t * 10, power=np.where(pedaling, 200, 0),
              cadence=np.where(pedaling, 80, 0))
    )
    assert summary["avg_power"] == pytest.approx(100)
    assert summary["avg_cadence"] == pytest.approx(80)


def test_indoor_ride_without_speed_uses_pedaling():
    summary = summarize(track(np.arange(101), power=200, cadence=90))
    assert summary["moving_time"] == 100
    assert summary["distance"] is None
    assert summary["avg_speed"] is None


def test_distance_is_estimated_from_speed_when_missing():
    assert summarize(track(np.arange(101), speed=10))["distance"] == pytest.approx(1000)


def test_everything_missing_is_none():
    summary = summarize(track([0, 1, 2]))
    unknown = [k for k, v in summary.items() if v is None]
    assert set(summary) - set(unknown) == {"moving_time", "elapsed_time"}


def test_zero_only_power_is_treated_as_missing():
    assert summarize(track([0, 1, 2], speed=10, power=0))["avg_power"] is None


def test_ascent_ignores_noise_and_counts_real_climbs():
    t = np.arange(400)
    noise = np.where(t % 2, 0.5, -0.5)
    flat = track(t, altitude=100 + noise)
    assert flat["ascent"].iloc[-1] < 2

    hill = np.interp(t, [0, 100, 200, 300, 399], [100, 150, 120, 180, 100]) + noise
    summary = summarize(track(t, altitude=hill))
    assert summary["ascent"] == pytest.approx(110, abs=4)
    assert summary["descent"] == pytest.approx(110, abs=4)


def test_device_totals_win_over_calculated_ascent():
    data = track([0, 100], altitude=[0, 50])
    assert summarize(data)["ascent"] == 50
    assert summarize(data, {"total_ascent": 61, "total_calories": 900})["ascent"] == 61
    assert summarize(data, {"total_ascent": 61, "total_calories": 900})["calories"] == 900


def test_value_range():
    ride = track([0, 1, 2, 3], speed=10, cadence=[0, 60, 90, 90])
    assert value_range(ride, "cadence", skip_zero=True) == {"min": 60, "avg": 75, "max": 90}
    assert value_range(ride, "cadence")["min"] == 0
    assert value_range(ride, "power") == {"min": None, "avg": None, "max": None}


def test_grade_is_calculated_only_when_the_device_has_none():
    t = np.arange(201)
    climb = dict(speed=10, distance=t * 10, altitude=100 + t * 0.5)
    assert track(t, **climb)["grade"].to_numpy() == pytest.approx(5)
    assert track(t, grade=3, **climb)["grade"].eq(3).all()
    assert track(t, speed=10, distance=t * 10)["grade"].isna().all()


def test_grade_survives_standing_still():
    grade = track(np.arange(300), distance=np.minimum(np.arange(300), 200) * 5.0, altitude=50)["grade"]
    assert grade.eq(0).all()


def test_laps_add_up_to_the_whole_ride():
    ride = track(
        np.arange(1201), speed=10, distance=np.arange(1201) * 10,
        altitude=np.interp(np.arange(1201), [0, 600, 1200], [0, 100, 0]), power=150,
    )
    result = laps(ride)
    whole = summarize(ride)
    assert [(lap["start"], lap["end"]) for lap in result] == [(0, 5000), (5000, 10000), (10000, 12000)]
    for key in ("distance", "moving_time", "elapsed_time", "ascent", "descent"):
        assert sum(lap[key] for lap in result) == pytest.approx(whole[key])


def test_ride_of_exact_lap_length_has_no_empty_lap():
    t = np.arange(1001)
    assert len(laps(track(t, speed=10, distance=t * 10))) == 2


def test_laps_without_distance_is_empty():
    assert laps(track([0, 1], power=100)) == []


def test_long_stops_are_found():
    t = np.r_[0:101, 400:501]
    distance = np.r_[0:101, 100:201] * 10
    result = stops(track(t, speed=10, distance=distance))
    assert result[["elapsed_s", "duration", "distance"]].values.tolist() == [[100, 300, 1000]]


def test_no_stops():
    assert stops(track(np.arange(100), speed=10)).empty


def test_works_on_parsed_file():
    ride = parse_fit(build_fit(ride_rows(1200, pause=(600, 300)), ascent=77))
    summary = summarize(build_track(ride.records), ride.device_totals)
    assert summary["elapsed_time"] == 1199
    assert summary["moving_time"] == 1199 - 301
    assert summary["ascent"] == 77


def test_single_record_file():
    ride = track([0], speed=5, power=100, altitude=10)
    assert summarize(ride)["moving_time"] == 0
    assert stops(ride).empty
    assert laps(ride) == []
