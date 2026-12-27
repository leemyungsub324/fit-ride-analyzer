import numpy as np
import pytest

from ride.pedaling import balance, style, torque
from tests.test_summary import track

T = np.arange(3601)
LATE = T > 1800


def ride(**columns):
    return track(T, **{"speed": 6, "distance": T * 6, "grade": 5, **columns})


def test_torque():
    # 200W를 60rpm으로 밟으면 200 / (2π) Nm
    assert torque(ride(power=200, cadence=60)).iloc[0] == pytest.approx(200 / (2 * np.pi))
    assert torque(ride(power=0, cadence=60)).isna().all()


def test_heavy_and_light_pedaling():
    assert style(ride(power=200, cadence=55), 200)["heavy"] == 1
    assert style(ride(power=200, cadence=90), 200)["light"] == 1
    # 느려도 힘을 쓰지 않으면 무겁게 밟은 것이 아니다
    assert style(ride(power=80, cadence=55), 200)["heavy"] == 0


def test_bands_and_coasting():
    found = style(ride(power=np.where(T % 4 == 0, 0, 200), cadence=np.where(T % 4 == 0, 0, 75)), 200)
    assert found["coasting"] == pytest.approx(0.25, abs=0.01)
    shares = {band["low"]: band["share"] for band in found["bands"]}
    assert shares[70] == 1 and sum(shares.values()) == pytest.approx(1)


def test_second_half_got_heavier():
    change = style(ride(power=200, cadence=np.where(LATE, 60, 80)), 200)["change"]
    assert change["cadence"] == pytest.approx(-20, abs=0.2)
    assert change["torque"] == pytest.approx(200 / (2 * np.pi) * (1 - 60 / 80), abs=0.2)
    assert change["power"] == pytest.approx(0, abs=0.1)


def test_a_different_course_is_not_a_change_in_style():
    # 전반은 평지, 후반은 오르막이면 비교할 수 없다
    found = style(ride(power=200, cadence=np.where(LATE, 60, 90), grade=np.where(LATE, 5, 0)), 200)
    assert found["change"] is None


def test_balance():
    sides = balance(ride(power=200, cadence=80, right_balance=np.where(LATE, 54, 50)))
    assert sides["first"] == pytest.approx(50)
    assert sides["second"] == pytest.approx(54, abs=0.01)
    assert balance(ride(power=200, right_balance=50)) is None  # 한쪽만 재는 파워미터
    assert balance(ride(power=200)) is None


def test_missing_sensors():
    assert style(ride(power=200), 200) is None
    assert style(ride(cadence=80), 200) is None
    assert style(track(np.arange(60), speed=6, power=200, cadence=80), 200) is None
