"""속도와 케이던스로 어떤 기어를 썼는지 추정한다."""

import re

import numpy as np
import pandas as pd

# 시마노 로드 카세트. 여기에 없는 것은 사용자가 톱니 수를 직접 적는다.
CASSETTES = {
    "11-30 (11단)": [11, 12, 13, 14, 15, 17, 19, 21, 24, 27, 30],
    "11-34 (11단)": [11, 13, 15, 17, 19, 21, 23, 25, 27, 30, 34],
    "11-30 (12단)": [11, 12, 13, 14, 15, 16, 17, 19, 21, 24, 27, 30],
    "11-34 (12단)": [11, 12, 13, 14, 15, 17, 19, 21, 24, 27, 30, 34],
}
TOLERANCE = 0.04  # 기어비가 이보다 크게 어긋나면 변속 중이거나 헛도는 순간으로 보고 뺀다


def parse_teeth(text: str) -> list[int]:
    """'50-34'나 '11, 12, 13'처럼 적은 톱니 수. 잘못 적었으면 빈 목록."""
    teeth = [int(number) for number in re.findall(r"\d+", text)]
    return sorted(set(teeth)) if teeth and all(9 <= t <= 70 for t in teeth) else []


def assign_gears(
    track: pd.DataFrame, rings: list[int], cogs: list[int], circumference: float
) -> pd.Series:
    """기록마다 추정한 기어 (체인링, 스프라켓). 페달을 돌리지 않았거나 맞는 기어가 없으면 None.

    circumference는 바퀴 둘레 (m).
    """
    # 기어비가 같은 조합은 앞에 적은 것(큰 체인링)으로 센다
    gears = [(ring, cog) for ring in sorted(rings, reverse=True) for cog in sorted(cogs)]
    ratios = np.array([ring / cog for ring, cog in gears])

    turning = (track["cadence"] >= 30) & (track["speed"] >= 1.2) & (track["weight"] > 0)
    if track["power"].notna().any():
        turning &= track["power"] >= 30
    used = track[turning]
    result = pd.Series([None] * len(track), index=track.index, dtype=object)
    if used.empty:
        return result
    ratio = (used["speed"] / (used["cadence"] / 60) / circumference).to_numpy()
    nearest = np.abs(ratio[:, None] - ratios).argmin(axis=1)
    close = np.abs(ratios[nearest] - ratio) / ratio < TOLERANCE
    for row, gear, ok in zip(used.index, nearest, close):
        if ok:
            result.at[row] = gears[gear]
    return result


def gear_usage(track: pd.DataFrame, gears: pd.Series) -> list[dict]:
    """기어마다 쓴 시간. 가벼운 기어부터. 열은 gear, ratio, seconds, share."""
    known = gears.notna()
    seconds = track.loc[known, "weight"].groupby(gears[known]).sum()
    total = seconds.sum()
    if total <= 0:
        return []
    rows = [
        {"gear": gear, "ratio": gear[0] / gear[1], "seconds": float(s), "share": float(s / total)}
        for gear, s in seconds.items()
    ]
    return sorted(rows, key=lambda row: row["ratio"])
