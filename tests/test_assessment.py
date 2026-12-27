import pytest

from ride.assessment import (
    FAIR, GOOD, POOR, UNKNOWN, Verdict, assess, assess_endurance, assess_gears, assess_pacing,
    assess_pedaling, highlights,
)


def gear(verdict, share=0.5, **extra):
    total = {
        "verdict": verdict, "low_share": share, "at_lowest_share": 1.0 if verdict == "부족" else 0.1,
        "low_cadence": 52, "advised": (34, 27), "cadence_advised": 70, "cadence_new": 59, "too_light": 0.0,
    }
    return {"climbs": [], "total": total, "lowest": (34, 30), "lowest_used": True, "input_wrong": False, **extra}


def style(heavy=0.0, change=None):
    return {"cadence": 80, "torque": 20, "heavy": heavy, "light": 0.3, "coasting": 0.1, "change": change}


def pacing(drop, intensity=0.9):
    climb = {"number": 1, "late": False, "seconds": 600, "power": 200 * intensity,
             "intensity": intensity, "limit": 1.0, "over": intensity > 1}
    return {"climbs": [climb], "early": 180, "late": 180, "drop": drop}


def halves(seconds=1800, second=100):
    return [{"avg_power": 100, "moving_time": seconds}, {"avg_power": second, "moving_time": seconds}]


def test_gears():
    assert assess_gears(gear("유지", 0.1), 34).level == GOOD
    short = assess_gears(gear("부족"), 34)
    assert short.level == POOR and "34T" in short.advice and "59rpm" in short.advice
    assert "34T" not in assess_gears(gear("부족"), None).advice
    left = assess_gears(gear("남음", 0.3), 34)
    assert left.level == FAIR and "34×27" in left.advice and "실제" not in left.advice
    assert "실제" in assess_gears(gear("남음", lowest_used=False), 34).advice
    assert assess_gears(gear("남음", input_wrong=True), 34).level == UNKNOWN
    assert assess_gears(None, 34).level == UNKNOWN


def test_pedaling():
    even = {"right": 50.5, "first": 50, "second": 51}
    assert assess_pedaling(style(), even).level == GOOD
    assert assess_pedaling(style(0.2), None).level == FAIR
    assert assess_pedaling(style(0.4), None).level == POOR
    slower = {"cadence": -8, "torque": 5, "power": 0}
    assert assess_pedaling(style(change=slower), None).level == FAIR
    assert assess_pedaling(style(), {"right": 46, "first": 48, "second": 44}).level == POOR
    assert assess_pedaling(None, even).level == UNKNOWN


def test_pacing():
    assert assess_pacing(pacing(3), None, False).level == GOOD
    assert assess_pacing(pacing(15), None, False).level == FAIR
    assert assess_pacing(pacing(25), None, False).level == POOR
    hard = assess_pacing(pacing(15, 1.2), None, False)
    assert hard.level == POOR and "200W" in hard.advice
    assert assess_pacing(pacing(3, 1.2), None, False).level == FAIR
    # 오르막을 비교할 수 없으면 전후반 평균으로 본다
    assert assess_pacing(None, halves(second=75), False).level == POOR
    assert assess_pacing(None, None, False).level == UNKNOWN


def test_low_ftp_is_not_used_to_judge_climbs():
    verdict = assess_pacing(pacing(3, 1.2), None, True)
    assert verdict.level == GOOD and "강도는 평가하지 않았습니다" in verdict.reason


@pytest.mark.parametrize("value, level", [(-3, GOOD), (5, GOOD), (7, FAIR), (14, POOR), (None, UNKNOWN)])
def test_endurance(value, level):
    assert assess_endurance(halves(), value).level == level


def test_endurance_needs_an_hour():
    assert assess_endurance(halves(seconds=900), 14).level == UNKNOWN


def test_highlights_do_not_invent_findings():
    good, fixes = highlights(assess(None, None, None, None, None, None, False, None))
    assert good is None and fixes == []
    verdicts = [Verdict("a", FAIR, "", "x"), Verdict("b", POOR, "", "y"), Verdict("c", GOOD, "")]
    good, fixes = highlights(verdicts)
    assert good.area == "c" and [v.area for v in fixes] == ["b", "a"]
