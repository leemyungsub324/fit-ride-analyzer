"""라이딩 전체 요약, 거리별 랩, 정차 구간."""

import math

import numpy as np
import pandas as pd

LONG_STOP = 90  # 초


def summarize(track: pd.DataFrame, device_totals: dict | None = None) -> dict:
    """알 수 없는 값은 None. 단위: m, 초, m/s, W, bpm, rpm, kcal.

    평균은 이동 시간 기준이다. 파워는 페달을 멈춘 0W를 포함하고, 케이던스는 뺀다.
    """
    device_totals = device_totals or {}
    summary = segment(track, 0, len(track) - 1)
    if device_totals.get("total_ascent") is not None:
        summary["ascent"] = device_totals["total_ascent"]
    if device_totals.get("total_descent") is not None:
        summary["descent"] = device_totals["total_descent"]
    summary["calories"] = device_totals.get("total_calories")
    return summary


def value_range(track: pd.DataFrame, column: str, skip_zero: bool = False) -> dict:
    """한 열의 min, avg, max. 평균은 이동 시간 기준. 기록이 없으면 모두 None."""
    values = track[column]
    if skip_zero:
        values = values.where(values > 0)
    return {
        "min": _known(values.min()),
        "avg": _mean(values, track["weight"]),
        "max": _known(values.max()),
    }


def laps(track: pd.DataFrame, length: float = 5000) -> list[dict]:
    """length(m)마다 나눈 구간. 거리를 모르면 빈 목록."""
    if track["distance"].isna().all() or track["distance"].iloc[-1] <= 0:
        return []
    total = track["distance"].iloc[-1]
    count = math.ceil(total / length)
    number = np.minimum(track["distance"] // length, count - 1).astype(int)
    result = []
    for n in range(count):
        rows = np.flatnonzero(number == n)
        if not len(rows):
            continue  # 기록이 끊긴 사이에 통째로 지나간 구간
        lap = segment(track, rows[0], rows[-1])
        lap["start"], lap["end"] = n * length, min((n + 1) * length, total)
        result.append(lap)
    return result


def stops(track: pd.DataFrame, minimum: float = LONG_STOP) -> pd.DataFrame:
    """minimum초 이상 멈춘 곳. 열: elapsed_s, duration, distance, latitude, longitude."""
    # 마지막 줄은 다음 기록이 없으니 뺀다
    still = track.iloc[:-1]
    still = still[~still["moving"]]
    group = (still.index.to_series().diff() != 1).cumsum()
    result = still.groupby(group).agg(
        elapsed_s=("elapsed_s", "first"),
        duration=("dt", "sum"),
        distance=("distance", "first"),
        latitude=("latitude", "first"),
        longitude=("longitude", "first"),
    )
    return result[result["duration"] >= minimum].reset_index(drop=True)


def segment(track: pd.DataFrame, first: int, last: int) -> dict:
    """first번째부터 last번째 기록까지의 요약. 알 수 없는 값은 None."""
    # 다음 구간의 첫 기록까지 포함해야 거리와 고도 차이가 빠지지 않는다
    part = track.iloc[first : last + 2].copy()
    if last + 1 < len(track):
        part.iloc[-1, part.columns.get_indexer(["dt", "weight"])] = 0
    moving_time = part["dt"].where(part["moving"], 0).sum()
    distance = part["distance"].iloc[-1] - part["distance"].iloc[0]
    pedaling = part["cadence"].where(part["cadence"] > 0)
    return {
        "distance": _known(distance),
        "moving_time": float(moving_time),
        "elapsed_time": float(part["dt"].sum()),
        "ascent": _known(part["ascent"].iloc[-1] - part["ascent"].iloc[0]),
        "descent": _known(part["descent"].iloc[-1] - part["descent"].iloc[0]),
        "avg_speed": _known(distance / moving_time) if moving_time > 0 else None,
        "max_speed": _known(part["speed"].max()),
        "avg_power": _mean(part["power"], part["weight"]),
        "avg_heart_rate": _mean(part["heart_rate"], part["weight"]),
        "avg_cadence": _mean(pedaling, part["weight"]),
    }


def _mean(values: pd.Series, weight: pd.Series) -> float | None:
    weight = weight.where(values.notna(), 0)
    total = weight.sum()
    return float((values.fillna(0) * weight).sum() / total) if total > 0 else None


def _known(value) -> float | None:
    return None if value is None or pd.isna(value) else float(value)
