"""속도와 케이던스로 어떤 기어를 썼는지 추정한다."""

import math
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
TIRE_WIDTHS = (23, 25, 28, 30, 32, 35, 38, 40, 45)  # mm, 700c
TOLERANCE = 0.04  # 기어비가 이보다 크게 어긋나면 변속 중이거나 헛도는 순간으로 보고 뺀다


def parse_teeth(text: str) -> list[int]:
    """'50-34'나 '11, 12, 13'처럼 적은 톱니 수. 잘못 적었으면 빈 목록."""
    teeth = [int(number) for number in re.findall(r"\d+", text)]
    return sorted(set(teeth)) if teeth and all(9 <= t <= 70 for t in teeth) else []


def wheel_circumference(text: str) -> float | None:
    """'700×30c'처럼 적은 타이어나 '2143'처럼 mm로 적은 둘레를 m로. 알 수 없으면 None.

    타이어는 림 지름 622mm에 타이어 폭을 두 번 더해 계산한다. 실제 둘레는 공기압과 체중에 따라 1% 정도 다르다.
    """
    text = text.strip()
    tire = re.fullmatch(r"700\s*[xX×*]\s*(\d{2})\s*[cC]?", text)
    if tire:
        return (622 + 2 * int(tire[1])) * math.pi / 1000
    length = re.fullmatch(r"(\d{4})\s*(mm)?", text)
    return int(length[1]) / 1000 if length and 1000 <= int(length[1]) <= 3000 else None


def assign_gears(
    track: pd.DataFrame, rings: list[int], cogs: list[int], circumference: float
) -> pd.Series:
    """기록마다 추정한 기어 (체인링, 스프라켓). 페달을 돌리지 않았거나 맞는 기어가 없으면 None.

    circumference는 바퀴 둘레 (m).
    """
    # 기어비가 같은 조합은 앞에 적은 것(큰 체인링)으로 센다
    gears = [(ring, cog) for ring in sorted(rings, reverse=True) for cog in sorted(cogs)]
    ratios = np.array([ring / cog for ring, cog in gears])

    turning = _turning(track)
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


def _turning(track: pd.DataFrame) -> pd.Series:
    """기어비를 믿을 수 있을 만큼 페달을 돌린 기록."""
    turning = (track["cadence"] >= 30) & (track["speed"] >= 1.2) & (track["weight"] > 0)
    return turning & (track["power"] >= 30) if track["power"].notna().any() else turning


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


LOW_CADENCE = 60  # rpm. 오르막에서 이보다 느리면 무겁게 밟는 것으로 본다.
TARGET_CADENCE = 75  # rpm. 추천 기어를 고를 때 목표로 하는 오르막 케이던스
LOW_SHARE = 0.2  # 그런 시간이 이 비율보다 적으면 케이던스를 유지한 것으로 본다


def diagnose(
    track: pd.DataFrame, climbs: list[dict], rings: list[int], cogs: list[int],
    circumference: float, new_cog: int | None = None,
) -> dict | None:
    """오르막에서 케이던스가 낮았던 이유가 기어 부족인지 가려낸다. 볼 기록이 없으면 None.

    - climbs: 오르막마다 _climb_gears()의 값. 페달을 돌린 기록이 없으면 None
    - total: 오르막 전체를 합친 값
    - lowest: 가장 가벼운 기어 (체인링, 스프라켓)
    - lowest_used: 그 기어를 쓴 적이 있는지. 없으면 실제로 달려 있는지 확신할 수 없다
    - input_wrong: 입력한 기어로는 나올 수 없는 가벼운 기어비가 많은지
    """
    turning = _turning(track)
    ratio = track["speed"] / (track["cadence"].where(turning) / 60) / circumference
    lowest = (min(rings), max(cogs))

    def look(rows: pd.Index) -> dict | None:
        rows = rows[turning.loc[rows]]
        return _climb_gears(track.loc[rows], ratio.loc[rows], lowest, cogs, new_cog) if len(rows) else None

    parts = [track.index[c["first"] : c["last"] + 1] for c in climbs]
    uphill = pd.Index([row for part in parts for row in part])
    total = look(uphill) if len(uphill) else None
    if total is None:
        return None
    in_lowest = (ratio / (lowest[0] / lowest[1]) - 1).abs() < TOLERANCE
    return {
        "climbs": [look(part) for part in parts],
        "total": total,
        "lowest": lowest,
        "lowest_used": float(track.loc[in_lowest, "weight"].sum()) >= 30,
        "input_wrong": total["too_light"] > 0.1,
    }


def _climb_gears(
    rows: pd.DataFrame, ratio: pd.Series, lowest: tuple, cogs: list[int], new_cog: int | None
) -> dict:
    """verdict는 유지(케이던스가 충분), 부족(가장 가벼운 기어로도 느림), 남음(더 가벼운 기어가 있었음).

    advised는 케이던스가 낮았던 시간에 같은 속도로 75rpm에 가장 가까워지는 기어(작은 체인링 기준),
    cadence_advised와 cadence_new는 그 기어나 new_cog를 썼을 때의 케이던스다.
    이미 그보다 가벼운 기어였다면 그대로 둔다.
    """
    weight, cadence = rows["weight"], rows["cadence"]
    easiest = lowest[0] / lowest[1]
    low = cadence < LOW_CADENCE
    low_seconds = weight[low].sum()
    share = float(low_seconds / weight.sum())
    at_lowest = low & (ratio <= easiest * (1 + TOLERANCE))
    at_lowest_share = float(weight[at_lowest].sum() / low_seconds) if low_seconds else 0.0
    if share < LOW_SHARE:
        verdict = "유지"
    else:
        verdict = "부족" if at_lowest_share >= 0.5 else "남음"

    def shifted(target: float) -> float | None:
        if not low_seconds:
            return None
        new = cadence[low] * (ratio[low] / target).clip(lower=1)
        return float((new * weight[low]).sum() / low_seconds)

    options = {cog: shifted(lowest[0] / cog) for cog in cogs}
    best = min(reversed(cogs), key=lambda cog: abs(options[cog] - TARGET_CADENCE)) if low_seconds else None
    return {
        "verdict": verdict,
        "low_share": share,
        "at_lowest_share": at_lowest_share,
        "low_cadence": shifted(np.inf),
        "advised": (lowest[0], best) if best else None,
        "cadence_advised": options.get(best),
        "cadence_new": shifted(lowest[0] / new_cog) if new_cog else None,
        "too_light": float(weight[ratio < easiest * (1 - TOLERANCE)].sum() / weight.sum()),
    }
