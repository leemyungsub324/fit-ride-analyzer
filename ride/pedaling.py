"""토크와 케이던스로 페달링 스타일을 본다."""

import numpy as np
import pandas as pd

HEAVY_CADENCE = 70  # rpm. 이보다 느리면서 힘을 많이 쓰면 무겁게 밟는 것으로 본다
LIGHT_CADENCE = 85  # rpm. 이 이상이면 가볍게 돌리는 것으로 본다
CADENCE_BANDS = [30, 60, 70, 80, 90, 100]
GRADE_BANDS = [-1, 1, 3, 6, 25]  # %. 내리막은 전반과 후반을 비교할 때 쓰지 않는다
MIN_SECONDS = 120  # 비교하려면 경사대마다 전반과 후반에 이만큼은 있어야 한다


def torque(track: pd.DataFrame) -> pd.Series:
    """페달을 돌리는 동안의 평균 토크 (Nm). 파워나 케이던스가 없으면 NaN."""
    turning = (track["power"] > 0) & (track["cadence"] >= 30) & (track["weight"] > 0)
    return (track["power"] / (track["cadence"] * 2 * np.pi / 60)).where(turning)


def style(track: pd.DataFrame, ftp: float | None) -> dict | None:
    """파워와 케이던스가 모두 있어야 한다. 페달을 돌린 시간이 10분보다 짧으면 None.

    - torque, cadence: 페달을 돌린 시간의 평균
    - heavy: 70rpm 미만이고 FTP 75%(모르면 평균 파워)를 70rpm으로 낼 때보다 토크가 큰 비율
    - light: 85rpm 이상인 비율
    - coasting: 이동 중 페달을 멈춘 비율
    - bands: 케이던스대마다 쓴 시간과 평균 토크
    - change: 후반의 변화. _change() 참고
    """
    force = torque(track)
    rows = track[force.notna()].assign(torque=force)
    seconds = rows["weight"].sum()
    if seconds < 600:
        return None
    reference = 0.75 * ftp if ftp else _mean(rows, "power")
    heavy_torque = reference / (HEAVY_CADENCE * 2 * np.pi / 60)
    heavy = (rows["cadence"] < HEAVY_CADENCE) & (rows["torque"] >= heavy_torque)
    moving = track["weight"].sum()
    stopped = track.loc[(track["cadence"] == 0) & ~(track["power"] > 0), "weight"].sum()

    bands = []
    for low, high in zip(CADENCE_BANDS, [*CADENCE_BANDS[1:], np.inf]):
        band = rows[(rows["cadence"] >= low) & (rows["cadence"] < high)]
        time = float(band["weight"].sum())
        bands.append(
            {"low": low, "high": high, "seconds": time, "share": time / seconds,
             "torque": _mean(band, "torque")}
        )
    return {
        "torque": _mean(rows, "torque"),
        "cadence": _mean(rows, "cadence"),
        "heavy": float(rows.loc[heavy, "weight"].sum() / seconds),
        "light": float(rows.loc[rows["cadence"] >= LIGHT_CADENCE, "weight"].sum() / seconds),
        "coasting": float(stopped / moving),
        "bands": bands,
        "change": _change(rows, track),
    }


def _change(rows: pd.DataFrame, track: pd.DataFrame) -> dict | None:
    """같은 경사대끼리 비교한 후반 - 전반의 케이던스(rpm), 토크(Nm), 파워(W).

    코스가 달라서 생긴 차이를 줄이려고 경사대마다 비교한 뒤, 겹치는 시간으로 평균 낸다.
    겹치는 시간이 10분보다 짧으면 None.
    """
    late = _second_half(track).loc[rows.index]
    grade = pd.cut(rows["grade"], GRADE_BANDS)
    differences, shared = [], []
    for band in grade.cat.categories:
        before, after = rows[(grade == band) & ~late], rows[(grade == band) & late]
        common = min(before["weight"].sum(), after["weight"].sum())
        if common < MIN_SECONDS:
            continue
        shared.append(common)
        differences.append(
            [_mean(after, name) - _mean(before, name) for name in ("cadence", "torque", "power")]
        )
    if sum(shared) < 600:
        return None
    cadence, force, power = np.average(differences, axis=0, weights=shared)
    return {"cadence": float(cadence), "torque": float(force), "power": float(power)}


def balance(track: pd.DataFrame) -> dict | None:
    """페달을 밟는 동안의 오른발 비율 (%): right, first, second.

    기록이 10분보다 짧거나 값이 늘 같으면(한쪽만 재는 파워미터) None.
    """
    rows = track[track["right_balance"].between(1, 99) & (track["power"] > 0) & (track["weight"] > 0)]
    if rows["weight"].sum() < 600 or rows["right_balance"].nunique() < 2:
        return None
    late = _second_half(track).loc[rows.index]
    return {
        "right": _mean(rows, "right_balance"),
        "first": _mean(rows[~late], "right_balance"),
        "second": _mean(rows[late], "right_balance"),
    }


def _second_half(track: pd.DataFrame) -> pd.Series:
    moving = track["weight"].cumsum()
    return moving > moving.iloc[-1] / 2


def _mean(rows: pd.DataFrame, name: str) -> float | None:
    total = rows["weight"].sum()
    return float((rows[name] * rows["weight"]).sum() / total) if total else None
