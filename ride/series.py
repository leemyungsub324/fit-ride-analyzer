"""그래프에 그릴 시계열을 만든다."""

import math

import pandas as pd

# 기록 간격이 이보다 길면 정차나 일시정지로 보고 선을 끊는다.
GAP_SECONDS = 10


def chart_series(track: pd.DataFrame, column: str, max_points: int = 1500) -> pd.DataFrame:
    """긴 기록을 구간 평균으로 줄이고, 기록이 끊긴 곳에는 빈 값을 넣는다.

    결과 열은 elapsed_s, distance, value. 계산용이 아니라 화면 표시용이다.
    """
    data = track[["elapsed_s", "distance", column]].rename(columns={column: "value"})
    data["segment"] = (data["elapsed_s"].diff() > GAP_SECONDS).cumsum()

    width = max(1, math.ceil(data["elapsed_s"].iloc[-1] / max_points))
    data["bin"] = data["elapsed_s"] // width
    binned = data.groupby(["segment", "bin"], as_index=False).agg(
        elapsed_s=("elapsed_s", "first"), distance=("distance", "first"), value=("value", "mean")
    )
    binned = binned[["elapsed_s", "distance", "value"]]

    breaks = data.groupby("segment")[["elapsed_s", "distance"]].last().iloc[:-1]
    if breaks.empty:
        return binned
    breaks = breaks.assign(elapsed_s=breaks["elapsed_s"] + 0.5, value=float("nan"))
    return (
        pd.concat([binned, breaks])
        .sort_values("elapsed_s")
        .reset_index(drop=True)
    )


def route_points(track: pd.DataFrame, max_points: int = 1500) -> pd.DataFrame:
    """지도와 고도 프로필에 그릴 점. 위치는 구간의 첫 값, 나머지는 구간 평균이다."""
    width = max(1, math.ceil(track["elapsed_s"].iloc[-1] / max_points))
    return (
        track.groupby(track["elapsed_s"] // width)
        .agg(
            elapsed_s=("elapsed_s", "first"),
            distance=("distance", "first"),
            latitude=("latitude", "first"),
            longitude=("longitude", "first"),
            speed=("speed", "mean"),
            power=("power", "mean"),
            heart_rate=("heart_rate", "mean"),
            altitude=("altitude", "mean"),
        )
        .reset_index(drop=True)
    )
