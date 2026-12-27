"""기록 한 줄마다 거리, 이동 여부, 누적 상승을 붙인다. 요약과 랩 계산이 함께 쓴다."""

import numpy as np
import pandas as pd

from ride.series import GAP_SECONDS

MOVING_SPEED = 0.5  # m/s. 이보다 느리고 페달도 멈췄으면 정차로 본다.
CLIMB_NOISE = 3.0  # m. 이보다 작은 고도 변화는 센서 잡음으로 본다.


def build_track(records: pd.DataFrame) -> pd.DataFrame:
    """records에 아래 열을 더한 표.

    - distance: 빈 값을 채우고 줄어들지 않게 고친 누적 거리 (m). 알 수 없으면 NaN
    - dt: 다음 기록까지의 시간 (초). 마지막 줄은 0
    - moving: 다음 기록까지 이동 중이었는지
    - weight: 평균을 낼 때의 비중 (초). 정차 중이거나 기록이 끊긴 구간은 0
    - grade: 기기 기록이 없으면 고도와 거리로 계산한 경사도 (%)
    - 파워, 케이던스, 페달 부드러움, 러닝 주법: 0만 들어 있으면 센서가 없는 것으로 보고 NaN으로 바꾼다
    - ascent, descent: 누적 상승, 하강 (m). 고도가 없으면 NaN
    """
    track = records.copy()
    for sensor in ("power", "cadence", "left_smoothness", "right_smoothness", "stance_time",
                   "vertical_oscillation", "step_length"):
        if not (track[sensor] > 0).any():
            track[sensor] = float("nan")  # 센서 없이 0만 저장한 파일
    track["dt"] = -track["elapsed_s"].diff(-1).fillna(0)
    track["distance"] = _clean_distance(track)

    step_speed = -track["distance"].diff(-1) / track["dt"].where(track["dt"] > 0)
    speed = track["speed"].fillna(step_speed)
    pedaling = (track["power"] > 0) | (track["cadence"] > 0)
    gap = track["dt"] > GAP_SECONDS
    if speed.isna().all() and not pedaling.any():
        moving = ~gap  # 움직임을 알 수 있는 값이 없으면 기록 중인 시간을 이동으로 본다
    else:
        # 기록이 끊긴 동안은 그 직전 속도가 아니라 실제로 늘어난 거리로 판단한다
        moving = ((speed > MOVING_SPEED) | pedaling).where(~gap, step_speed > MOVING_SPEED)
    track["moving"] = moving & (track["dt"] > 0)
    track["weight"] = track["dt"].where(track["moving"] & ~gap, 0.0)
    track["ascent"], track["descent"] = _cumulative_climb(track["altitude"])
    if track["grade"].isna().all():
        track["grade"] = _grade(track)
    return track


def _grade(track: pd.DataFrame) -> pd.Series:
    """앞뒤 50m, 모두 100m 구간의 평균 경사도."""
    known = track[["distance", "altitude"]].dropna().groupby("distance")["altitude"].mean()
    if len(known) < 2 or known.index[-1] < 100:
        return track["grade"]
    distance = track["distance"].to_numpy()
    ahead = np.minimum(distance + 50, known.index[-1])
    behind = np.maximum(distance - 50, known.index[0])
    rise = np.interp(ahead, known.index, known) - np.interp(behind, known.index, known)
    return pd.Series(rise / (ahead - behind) * 100, index=track.index)


def _clean_distance(track: pd.DataFrame) -> pd.Series:
    if track["distance"].notna().any():
        return track["distance"].ffill().fillna(0).cummax()
    if track["speed"].notna().any():
        step = track["speed"].fillna(0) * track["dt"].where(track["dt"] <= GAP_SECONDS, 0)
        return step.cumsum().shift(fill_value=0.0)
    return track["distance"]


def _cumulative_climb(altitude: pd.Series) -> tuple[pd.Series, pd.Series]:
    """CLIMB_NOISE보다 크게 방향이 바뀔 때만 오르막과 내리막을 나눠 더한다."""
    if altitude.isna().all():
        return altitude.copy(), altitude.copy()
    alt = altitude.ffill().bfill().to_numpy()

    # 꺾이는 지점(골짜기와 봉우리)을 찾는다
    pivots = [0]
    low = high = 0
    direction = 0
    for i, value in enumerate(alt):
        if value < alt[low]:
            low = i
        if value > alt[high]:
            high = i
        if direction >= 0 and alt[high] - value >= CLIMB_NOISE:
            pivots.append(high)
            direction, low = -1, i
        elif direction <= 0 and value - alt[low] >= CLIMB_NOISE:
            pivots.append(low)
            direction, high = 1, i
    if direction:
        pivots.append(high if direction > 0 else low)

    up = np.zeros(len(alt))
    down = np.zeros(len(alt))
    for start, end in zip(pivots, pivots[1:]):
        leg = alt[start : end + 1]
        if len(leg) < 2:
            continue
        if leg[-1] > leg[0]:
            up[start + 1 : end + 1] = np.diff(np.maximum.accumulate(leg))
        else:
            down[start + 1 : end + 1] = -np.diff(np.minimum.accumulate(leg))
    index = altitude.index
    return pd.Series(up.cumsum(), index=index), pd.Series(down.cumsum(), index=index)
