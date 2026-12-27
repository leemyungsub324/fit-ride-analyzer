"""전반과 후반 비교, 파워-심박 디커플링."""

import numpy as np
import pandas as pd

from ride.intensity import best_averages, normalized_power, per_second
from ride.summary import segment

MINIMUM = 1200  # 초. 이보다 짧게 움직였으면 전후반을 나눠도 의미가 없다.


def halves(track: pd.DataFrame) -> list[dict] | None:
    """이동 시간을 반으로 나눈 두 구간. 이동 시간이 20분보다 짧으면 None.

    segment()의 값에 start, end (m), np, power_per_beat (W/bpm)를 더한다.
    """
    moving = track["dt"].where(track["moving"], 0).cumsum().to_numpy()
    if moving[-1] < MINIMUM:
        return None
    middle = int(np.searchsorted(moving, moving[-1] / 2))
    result = []
    for first, last in ((0, middle), (middle + 1, len(track) - 1)):
        half = segment(track, first, last)
        rows = track.iloc[first : last + 1]
        half["start"], half["end"] = rows["distance"].iloc[0], rows["distance"].iloc[-1]
        half["np"] = normalized_power(per_second(rows, "power"))
        half["power_per_beat"] = _power_per_beat(rows)
        result.append(half)
    return result


def decoupling(parts: list[dict]) -> float | None:
    """전반보다 후반에 심박 1회당 파워가 줄어든 비율 (%). 늘었으면 음수."""
    before, after = (part["power_per_beat"] for part in parts)
    return (1 - after / before) * 100 if before and after else None


def ftp_too_low(track: pd.DataFrame, ftp: float) -> bool:
    """1시간 넘게 FTP보다 높은 NP로 탔거나 20분 최대 파워의 95%가 FTP보다 높으면 True."""
    power = per_second(track, "power")
    np_ = normalized_power(power)
    if np_ is None:
        return False
    long_ride = len(power) >= 3600 and np_ > ftp
    return bool(long_ride or best_averages(power, [1200]).get(1200, 0) * 0.95 > ftp)


def limit(seconds: float) -> float:
    """긴 라이딩의 초반 오르막에서 무리하지 않는 강도 (FTP 대비). 오래 오를수록 낮다."""
    return 1.10 if seconds < 300 else 1.0 if seconds < 1200 else 0.95


def climb_pacing(track: pd.DataFrame, climbs: list[dict], ftp: float | None) -> dict | None:
    """오르막마다의 강도와, 초반 오르막에 비해 뒤쪽 오르막의 파워가 얼마나 줄었는지.

    파워가 기록된 오르막이 없으면 None.
    - climbs: number, late(이동 시간의 후반에 시작), power, intensity(FTP 대비),
      over(limit보다 셌는지), fade(그 오르막 안에서 후반 파워 변화 %)
    - drop: 전반 오르막보다 후반 오르막의 평균 파워가 줄어든 비율 (%). 한쪽이 없으면 None
    """
    moving = track["weight"].cumsum()
    rows = []
    for number, climb in enumerate(climbs, 1):
        power = per_second(track.iloc[climb["first"] : climb["last"] + 1], "power")
        if len(power) < 60:
            continue
        average = float(power.mean())
        half = len(power) // 2
        before, after = power[:half].mean(), power[half:].mean()
        ratio = average / ftp if ftp else None
        rows.append(
            {
                "number": number,
                "late": bool(moving.iloc[climb["first"]] > moving.iloc[-1] / 2),
                "seconds": len(power),
                "power": average,
                "intensity": ratio,
                "limit": limit(len(power)),
                "over": ratio is not None and ratio > limit(len(power)),
                "fade": float((after / before - 1) * 100) if before else None,
            }
        )
    if not rows:
        return None
    means = []
    for late in (False, True):
        part = [row for row in rows if row["late"] == late]
        time = sum(row["seconds"] for row in part)
        means.append(sum(row["power"] * row["seconds"] for row in part) / time if part else None)
    early, late = means
    return {
        "climbs": rows,
        "early": early,
        "late": late,
        "drop": (1 - late / early) * 100 if early and late is not None else None,
    }


def _power_per_beat(rows: pd.DataFrame) -> float | None:
    # 심박계가 늦게 잡힌 라이딩에서 어긋나지 않게 둘 다 기록된 시간만 쓴다
    both = rows[rows["power"].notna() & rows["heart_rate"].notna() & (rows["weight"] > 0)]
    if both.empty:
        return None
    beats = (both["heart_rate"] * both["weight"]).sum()
    return float((both["power"] * both["weight"]).sum() / beats)
