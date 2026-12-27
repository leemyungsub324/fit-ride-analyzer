import numpy as np
import pytest

from ride.assessment import FAIR, GOOD, POOR, UNKNOWN
from ride.parser import parse_fit
from ride.running import (
    assess_run, best_efforts, climb_effort, effort, pace, pace_zones, parse_pace, run_decoupling,
    run_halves, run_intensity, run_laps, running_form, running_track, threshold_too_slow,
)
from ride.track import build_track
from tests.fit_builder import build_fit, ride_rows, run_rows
from tests.test_summary import track

T = np.arange(3601)
LATE = T > 1800


def run(speed=3.0, t=T, **columns):
    speed = np.broadcast_to(speed, len(t)).astype(float)
    distance = np.r_[0, np.cumsum(speed[:-1] * np.diff(t))]
    return running_track(track(t, speed=speed, distance=distance, **{"cadence": 87, "grade": 0, **columns}))


def test_sport_and_running_fields_are_read():
    ride = parse_fit(build_fit(run_rows(5), sport=1))
    first = ride.records.iloc[0]
    assert ride.sport == "running"
    assert first["cadence"] == 88
    assert first["stance_time"] == pytest.approx(240)
    assert first["vertical_oscillation"] == pytest.approx(8.5)
    assert first["step_length"] == pytest.approx(3.1 / 176 * 60, abs=0.001)
    assert parse_fit(build_fit(ride_rows(5), sport=2)).sport == "cycling"
    assert parse_fit(build_fit(ride_rows(5), sport=None)).sport is None


def test_odd_steps_come_from_the_fraction():
    rows = [{**row, "cadence": 87, "fractional_cadence": 0.5} for row in run_rows(5)]
    records = parse_fit(build_fit(rows)).records
    assert running_track(build_track(records))["cadence"].iloc[0] == 175


def test_cadence_is_doubled_only_when_stored_per_leg():
    assert run(cadence=87)["cadence"].iloc[0] == 174
    assert run(cadence=174)["cadence"].iloc[0] == 174


def test_step_length_is_computed_when_missing():
    assert run(3.0, cadence=90)["step_length"].iloc[0] == pytest.approx(1.0)


def test_effort_of_slopes():
    assert effort(0) == 1
    assert effort(10) > 1.5
    assert effort(-10) < 0.7
    assert effort(80) == effort(30)  # 잘못된 경사 기록에 끌려가지 않는다


def test_uphill_is_converted_to_a_faster_flat_pace():
    assert run(grade=5)["flat_speed"].iloc[0] > 3.0
    assert run(grade=np.nan)["flat_speed"].iloc[0] == 3.0


def test_pace_text():
    assert pace(1000 / 330) == "5:30"
    assert parse_pace("5:30") == pytest.approx(1000 / 330)
    assert pace(None) == pace(0) == "–"
    for wrong in ("", "abc", "5", "5:75", "0:30", "50:00"):
        assert parse_pace(wrong) is None


def test_an_hour_at_threshold_is_100_tss():
    found = run_intensity(run(3.5), 3.5)
    assert found["if"] == pytest.approx(1)
    assert found["tss"] == pytest.approx(100, abs=0.1)
    assert run_intensity(run(3.5), None)["tss"] is None


def test_threshold_that_the_run_itself_disproves():
    assert threshold_too_slow(run(3.5), 3.2)
    assert not threshold_too_slow(run(3.5), 3.6)
    assert not threshold_too_slow(run(3.5, t=np.arange(1200)), 3.2)


def test_pace_zones():
    found = {z["name"]: z["share"] for z in pace_zones(run(3.0), 3.5)}  # 86%
    assert found["지구력"] == 1 and sum(found.values()) == 1


def test_best_efforts():
    speed = np.where((T >= 1000) & (T < 1250), 4.0, 3.0)
    best = best_efforts(run(speed))
    assert best[1000] == pytest.approx(250, abs=1)
    assert best[400] == pytest.approx(100, abs=1)
    assert 42195 not in best


def test_best_effort_does_not_skip_a_stop():
    t = np.arange(701)
    moving = (t < 200) | (t >= 300)
    best = best_efforts(run(np.where(moving, 3.0, 0.0), t=t), lengths=(1500,))
    assert best[1500] == pytest.approx(600, abs=1)


def test_decoupling():
    assert run_decoupling(run_halves(run(heart_rate=150))) == pytest.approx(0, abs=0.01)
    assert run_decoupling(run_halves(run(np.where(LATE, 2.7, 3.0), heart_rate=150))) == pytest.approx(10, abs=0.1)
    assert run_decoupling(run_halves(run())) is None
    assert run_halves(run(t=np.arange(600))) is None


def test_form_breaking_down():
    form = running_form(run(cadence=np.where(LATE, 82, 87), stance_time=np.where(LATE, 260, 240),
                            vertical_oscillation=8.0))
    assert form["change"]["cadence"] == pytest.approx(-5.7, abs=0.1)
    assert form["change"]["stance_time"] == pytest.approx(8.3, abs=0.1)
    assert form["change"]["speed"] == pytest.approx(0)
    assert assess_run(None, None, form, None)[1].level == POOR


def test_slowing_down_is_not_blamed_on_form_alone():
    form = running_form(run(np.where(LATE, 2.7, 3.0), cadence=np.where(LATE, 82, 87),
                            stance_time=np.where(LATE, 260, 240)))
    assert assess_run(None, None, form, None)[1].level == FAIR


def test_steady_form_and_missing_dynamics():
    form = running_form(run())
    assert form["stance_time"] is None and form["change"]["stance_time"] is None
    assert assess_run(None, None, form, None)[1].level == GOOD
    assert running_form(run(cadence=np.nan)) is None


def test_walking_is_left_out_of_form():
    form = running_form(run(np.where(LATE, 1.4, 3.0), cadence=np.where(LATE, 55, 87)))
    assert form["cadence"] == pytest.approx(174)
    assert form["walking"] == pytest.approx(0.5, abs=0.01)
    assert form["change"] is None


def test_hard_climbs():
    uphill = (T >= 600) & (T < 1200)
    climbs = [{"first": 600, "last": 1199}]
    even = climb_effort(run(np.where(uphill, 3.0 / effort(5), 3.0), grade=np.where(uphill, 5, 0)), climbs)
    assert even["ratio"] == pytest.approx(1, abs=0.01)
    hard = climb_effort(run(3.0, grade=np.where(uphill, 5, 0)), climbs)
    assert assess_run(None, None, None, hard)[2].level == POOR
    assert assess_run(None, None, None, even)[2].level == GOOD
    assert climb_effort(run(), []) is None


def test_verdicts():
    def levels(ride):
        parts = run_halves(ride)
        return [v.level for v in assess_run(parts, run_decoupling(parts), running_form(ride), None)]

    assert levels(run(heart_rate=150)) == [GOOD, GOOD, UNKNOWN, GOOD]
    assert levels(run(np.where(LATE, 2.8, 3.0), heart_rate=150))[0] == FAIR
    assert levels(run(np.where(LATE, 2.6, 3.0), heart_rate=150))[3] == POOR
    assert levels(run(t=np.arange(300))) == [UNKNOWN] * 4


def test_laps_have_flat_pace():
    found = run_laps(run(3.0, grade=5))
    assert [lap["end"] for lap in found[:2]] == [1000, 2000]
    assert found[0]["flat_speed"] == pytest.approx(3.0 * effort(5))
