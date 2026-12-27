"""전반과 후반 비교, 파워-심박 디커플링."""

import numpy as np
import pandas as pd

from ride.intensity import normalized_power, per_second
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


def _power_per_beat(rows: pd.DataFrame) -> float | None:
    # 심박계가 늦게 잡힌 라이딩에서 어긋나지 않게 둘 다 기록된 시간만 쓴다
    both = rows[rows["power"].notna() & rows["heart_rate"].notna() & (rows["weight"] > 0)]
    if both.empty:
        return None
    beats = (both["heart_rate"] * both["weight"]).sum()
    return float((both["power"] * both["weight"]).sum() / beats)
