"""오르막과 내리막을 찾아 코스를 구간으로 나눈다."""

import numpy as np
import pandas as pd

from ride.summary import segment

STEP = 50  # m. 고도를 이 간격으로 다시 뽑아서 본다.
STEEP = 0.02  # 이 경사부터 오르막(내리막)
CLIMB_GAIN = 25  # m. 이보다 낮은 오르막은 뺀다.
DESCENT_DROP = 40  # m
MIN_LENGTH = 300  # m
MIN_FLAT = 1000  # m. 오르막과 내리막 사이가 이보다 짧으면 평지로 따로 적지 않는다.


def find_climbs(track: pd.DataFrame) -> list[dict]:
    """평균 경사 2% 이상이고 25m 이상 오르는 구간.

    segment()의 값에 start, end (m), height (m), grade, max_grade (%), vam (m/h),
    first, last (기록 번호)를 더한다. max_grade는 200m 평균 경사의 최댓값이다.
    """
    return _find(track, 1, CLIMB_GAIN)


def course(track: pd.DataFrame, climbs: list[dict], stops: pd.DataFrame) -> list[dict]:
    """코스를 따라 순서대로 적은 오르막, 내리막, 평지, 정차. kind로 구분한다."""
    if not _has_profile(track):
        return []
    slopes = [{**c, "kind": "오르막"} for c in climbs]
    slopes += [{**d, "kind": "내리막"} for d in _find(track, -1, DESCENT_DROP)]
    slopes.sort(key=lambda part: part["start"])

    result = []
    position = 0.0
    end = track["distance"].iloc[-1]
    for part in [*slopes, None]:
        flat_end = part["start"] if part else end
        if flat_end - position >= MIN_FLAT:
            result.append({**_between(track, position, flat_end), "kind": "평지"})
        if part:
            result.append(part)
            position = max(position, part["end"])
    for stop in stops.to_dict("records"):
        result.append(
            {"kind": "정차", "start": stop["distance"], "end": stop["distance"],
             "elapsed_time": stop["duration"]}
        )
    # 같은 지점이면 정차를 그 지점에서 시작하는 구간보다 먼저 적는다
    return sorted(result, key=lambda part: (part["start"], part["kind"] != "정차"))


def _has_profile(track: pd.DataFrame) -> bool:
    known = track[["distance", "altitude"]].dropna()
    return len(known) > 1 and known["distance"].iloc[-1] - known["distance"].iloc[0] >= MIN_LENGTH


def _find(track: pd.DataFrame, sign: int, minimum: float) -> list[dict]:
    if not _has_profile(track):
        return []
    known = track[["distance", "altitude"]].dropna().groupby("distance")["altitude"].mean()
    grid = np.arange(known.index[0], known.index[-1] + 1, STEP)
    raw = np.interp(grid, known.index, known)
    # 앞뒤 150m 평균으로 고도 잡음을 없앤다. 양 끝은 있는 값만 평균 낸다.
    window = np.ones(7)
    height = np.convolve(raw, window, "same") / np.convolve(np.ones(len(raw)), window, "same")
    # 내리막은 뒤집어서 오르막처럼 찾는다
    height *= sign
    raw *= sign
    last = len(grid) - 1
    before = np.maximum(np.arange(last + 1) - 2, 0)
    after = np.minimum(np.arange(last + 1) + 2, last)
    grade = (height[after] - height[before]) / (grid[after] - grid[before])

    result = []
    for start, end in _join(height, _runs(grade >= STEEP)):
        while start > 0 and grade[start - 1] >= STEEP * 0.75:
            start -= 1
        end = end + int(np.argmax(height[end : end + 4]))
        # 평균을 내면 양 끝이 번지므로, 평균 내지 않은 고도로 바닥과 정상을 다시 잡는다.
        # 1m 안쪽 차이는 같은 높이로 보아 정상의 평지나 거기서 쉰 시간이 섞이지 않게 한다.
        foot = raw[start : start + 6]
        start += int(np.flatnonzero(foot <= foot.min() + 1)[-1])
        from_top = max(end - 5, start)
        top = raw[from_top : end + 1]
        end = from_top + int(np.flatnonzero(top >= top.max() - 1)[0])
        if result and grid[start] < result[-1]["end"]:
            start = int(np.searchsorted(grid, result[-1]["end"]))
        length = grid[end] - grid[start]
        gain = raw[end] - raw[start]
        if length < MIN_LENGTH or gain < minimum or gain / length < STEEP:
            continue
        part = _between(track, grid[start], grid[end])
        part["height"] = float(sign * gain)
        part["grade"] = float(sign * gain / length * 100)
        part["max_grade"] = float(sign * grade[start : end + 1].max() * 100)
        hours = part["moving_time"] / 3600
        part["vam"] = float(gain / hours) if sign > 0 and hours else None
        result.append(part)
    return result


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.r_[0, mask.astype(int), 0]))
    return [(int(a), int(b) - 1) for a, b in zip(edges[::2], edges[1::2])]


def _join(height: np.ndarray, runs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """300m 안에 다시 오르고 그사이 10m 넘게 내려가지 않으면 한 오르막으로 본다."""
    joined: list[tuple[int, int]] = []
    for start, end in runs:
        if joined:
            previous = joined[-1][1]
            dip = height[previous] - height[previous : start + 1].min()
            if start - previous <= 6 and dip < 10:
                joined[-1] = (joined[-1][0], end)
                continue
        joined.append((start, end))
    return joined


def _between(track: pd.DataFrame, start: float, end: float) -> dict:
    distance = track["distance"].to_numpy()
    # 시작점과 끝점에 멈춰 있던 시간은 구간에 넣지 않는다
    first = max(int(np.searchsorted(distance, start, side="right")) - 1, 0)
    last = max(int(np.searchsorted(distance, end, side="left")) - 1, first)
    part = segment(track, first, last)
    part.update(start=float(start), end=float(end), first=first, last=last)
    return part
