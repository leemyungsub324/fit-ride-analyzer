"""러닝 계산: 페이스, 경사 환산 페이스, 강도, 주법."""

import re

import numpy as np
import pandas as pd

from ride.assessment import FAIR, GOOD, POOR, UNKNOWN, Verdict
from ride.intensity import per_second
from ride.summary import laps

# 역치 페이스 속도의 %로 나눈 존. (이름, 아래 경계)
PACE_ZONES = [("회복", 0), ("지구력", 78), ("템포", 88), ("역치", 94), ("인터벌", 101)]
RUNNING_CADENCE = 140  # spm. 이보다 느리면 걷는 것으로 보고 주법 계산에서 뺀다
GRADE_BANDS = [-30, -3, -1, 1, 3, 30]  # %
MIN_SECONDS = 60  # 경사대마다 전반과 후반에 이만큼은 있어야 비교한다
FORM = ("cadence", "step_length", "stance_time", "vertical_oscillation", "speed")


def running_track(track: pd.DataFrame) -> pd.DataFrame:
    """케이던스를 1분당 걸음 수로 바꾸고 step_length (m), flat_speed (m/s)를 채운다.

    flat_speed는 경사를 감안해 평지에서 같은 힘으로 달렸을 때의 속도다. 고도가 없으면 원래 속도다.
    """
    run = track.copy()
    # FIT은 한 발 기준으로 저장한다. 120을 넘으면 이미 두 발 기준으로 저장한 기기로 본다
    typical = run["cadence"].where(run["cadence"] > 0).median()
    if typical <= 120:
        run["cadence"] *= 2
    if run["speed"].isna().all():
        run["speed"] = (-run["distance"].diff(-1) / run["dt"].where(run["dt"] > 0)).rolling(
            5, center=True, min_periods=1
        ).mean()
    measured = run["step_length"].where(run["step_length"] > 0)
    run["step_length"] = measured.fillna(run["speed"] / (run["cadence"].where(run["cadence"] > 0) / 60))
    run["flat_speed"] = run["speed"] * effort(run["grade"].fillna(0))
    return run


def effort(grade):
    """평지에 비해 같은 속도로 달릴 때 드는 에너지의 배수 (Minetti 외, 2002). grade는 %."""
    i = np.clip(grade, -30, 30) / 100
    return (155.4 * i**5 - 30.4 * i**4 - 43.3 * i**3 + 46.3 * i**2 + 19.5 * i + 3.6) / 3.6


def parse_pace(text: str) -> float | None:
    """'5:30'(1km에 5분 30초)을 m/s로. 2:00에서 15:00 사이가 아니면 None."""
    found = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", text)
    if not found or int(found[2]) >= 60:
        return None
    seconds = int(found[1]) * 60 + int(found[2])
    return 1000 / seconds if 120 <= seconds <= 900 else None


def pace(speed: float | None) -> str:
    """m/s를 '5:30'으로. 1시간에 1km도 못 가는 속도는 '–'."""
    if speed is None or pd.isna(speed) or speed < 0.3:
        return "–"
    seconds = round(1000 / speed)
    return f"{seconds // 60}:{seconds % 60:02d}"


def average(rows: pd.DataFrame, column: str) -> float | None:
    """이동 시간으로 가중한 평균."""
    weight = rows["weight"].where(rows[column].notna(), 0)
    return float((rows[column].fillna(0) * weight).sum() / weight.sum()) if weight.sum() else None


def run_intensity(run: pd.DataFrame, threshold: float | None) -> dict:
    """threshold는 역치 페이스의 속도 (m/s). 없으면 if와 tss가 None.

    ngs는 경사 환산 속도를 30초 평균해 네제곱 평균 낸 값이다. 파워의 NP와 같은 방식이다.
    """
    speed = per_second(run, "flat_speed")
    ngs = None
    if len(speed) >= 30:
        smooth = np.convolve(speed, np.ones(30) / 30, "valid")
        ngs = float(np.mean(smooth**4) ** 0.25)
    factor = ngs / threshold if ngs and threshold else None
    return {"ngs": ngs, "if": factor, "tss": len(speed) / 3600 * factor**2 * 100 if factor else None}


def threshold_too_slow(run: pd.DataFrame, threshold: float) -> bool:
    """입력한 역치 페이스보다 빠르게 1시간 넘게 달렸으면 True."""
    ngs = run_intensity(run, None)["ngs"]
    return bool(ngs and run["weight"].sum() >= 3600 and ngs > threshold)


def pace_zones(run: pd.DataFrame, threshold: float) -> list[dict]:
    """경사 환산 페이스로 나눈 존마다 머문 시간. 빠른 존부터."""
    # GPS 속도는 1초마다 흔들려 그대로 나누면 양 끝 존이 부풀려진다
    speed = pd.Series(per_second(run, "flat_speed")).rolling(15, center=True, min_periods=1).mean()
    starts = [percent / 100 * threshold for _, percent in PACE_ZONES]
    counts = np.histogram(speed, bins=[*starts, np.inf])[0]
    result = []
    for i, (name, _) in enumerate(PACE_ZONES):
        slow, fast = starts[i], starts[i + 1] if i + 1 < len(starts) else None
        label = f"{pace(slow)}보다 빠름" if fast is None else f"{pace(fast)}보다 느림" if not i else f"{pace(slow)}–{pace(fast)}"
        result.append(
            {"name": name, "range": label, "seconds": int(counts[i]),
             "share": counts[i] / len(speed) if len(speed) else 0.0}
        )
    return result[::-1]


def best_efforts(run: pd.DataFrame, lengths=(400, 1000, 5000, 10000, 21097.5, 42195)) -> dict[float, float]:
    """거리(m)마다 가장 빨랐던 시간 (초). 멈춘 시간도 들어간다."""
    known = run.dropna(subset="distance")
    if known.empty:
        return {}
    first = known.drop_duplicates("distance")  # 그 거리에 처음 닿은 때
    leave = known.drop_duplicates("distance", keep="last")  # 그 거리를 떠난 때
    result = {}
    for length in lengths:
        starts = leave[leave["distance"] + length <= first["distance"].iloc[-1]]
        if starts.empty:
            continue
        arrive = np.interp(starts["distance"] + length, first["distance"], first["elapsed_s"])
        result[length] = float((arrive - starts["elapsed_s"]).min())
    return result


def run_halves(run: pd.DataFrame) -> list[pd.DataFrame] | None:
    """이동 시간을 반으로 나눈 두 표. 이동 시간이 20분보다 짧으면 None."""
    moving = run["weight"].cumsum()
    if moving.iloc[-1] < 1200:
        return None
    late = moving > moving.iloc[-1] / 2
    return [run[~late], run[late]]


def run_decoupling(parts: list[pd.DataFrame] | None) -> float | None:
    """심박 1회당 경사 환산 속도가 후반에 줄어든 비율 (%)."""
    if not parts:
        return None
    ratios = []
    for part in parts:
        both = part[part["heart_rate"].notna() & part["flat_speed"].notna()]
        speed, beats = average(both, "flat_speed"), average(both, "heart_rate")
        if not speed or not beats:
            return None
        ratios.append(speed / beats)
    return (1 - ratios[1] / ratios[0]) * 100


def running_form(run: pd.DataFrame) -> dict | None:
    """달린 시간(걷기 제외)의 평균 주법. 케이던스가 없거나 10분보다 짧으면 None.

    - cadence (spm), step_length (m), stance_time (ms), vertical_oscillation (cm): 기록이 없으면 None
    - vertical_ratio: 상하 진폭 ÷ 보폭 (%)
    - walking: 이동 시간 중 걸은 비율
    - change: 비슷한 경사끼리 비교한 후반의 변화 (%). 겹치는 시간이 5분보다 짧으면 None
    """
    rows = run[(run["cadence"] >= RUNNING_CADENCE) & (run["speed"] >= 1.5) & (run["weight"] > 0)]
    if rows["weight"].sum() < 600:
        return None
    rows = rows.assign(vertical_ratio=rows["vertical_oscillation"] / rows["step_length"])
    result = {name: average(rows, name) for name in (*FORM, "vertical_ratio")}
    paced = run[run["cadence"].notna()]["weight"].sum()
    result["walking"] = float(1 - rows["weight"].sum() / paced)
    result["change"] = _form_change(rows, run)
    return result


def _form_change(rows: pd.DataFrame, run: pd.DataFrame) -> dict | None:
    moving = run["weight"].cumsum()
    late = (moving > moving.iloc[-1] / 2).loc[rows.index]
    band = pd.cut(rows["grade"].fillna(0).clip(-29.9, 30), GRADE_BANDS)
    changes, shared = [], []
    for grade in band.cat.categories:
        before, after = rows[(band == grade) & ~late], rows[(band == grade) & late]
        common = min(before["weight"].sum(), after["weight"].sum())
        if common < MIN_SECONDS:
            continue
        pairs = [(average(before, name), average(after, name)) for name in (*FORM, "vertical_ratio")]
        changes.append([(b / a - 1) * 100 if a and b else np.nan for a, b in pairs])
        shared.append(common)
    if sum(shared) < 300:
        return None
    values = np.average(changes, axis=0, weights=shared)
    return {
        name: None if np.isnan(value) else float(value)
        for name, value in zip((*FORM, "vertical_ratio"), values)
    }


def run_laps(run: pd.DataFrame, length: float = 1000) -> list[dict]:
    """length(m)마다 나눈 구간. laps()의 값에 flat_speed (경사 환산 속도)를 더한다."""
    result = []
    for lap in laps(run, length):
        rows = run[(run["distance"] >= lap["start"]) & (run["distance"] < lap["end"])]
        result.append({**lap, "flat_speed": average(rows, "flat_speed")})
    return result


def climb_effort(run: pd.DataFrame, climbs: list[dict]) -> dict | None:
    """오르막의 경사 환산 속도를 나머지 구간과 비교한 비율: ratio, climbs(오르막마다의 비율)."""
    uphill = pd.Series(False, index=run.index)
    speeds = []
    for climb in climbs:
        part = slice(climb["first"], climb["last"] + 1)
        uphill.iloc[part] = True
        speeds.append(average(run.iloc[part], "flat_speed"))
    base = average(run[~uphill], "flat_speed")
    total = average(run[uphill], "flat_speed")
    if not base or not total or run.loc[~uphill, "weight"].sum() < 600:
        return None
    return {"ratio": total / base, "climbs": [s / base if s else None for s in speeds]}


def assess_run(
    parts: list[pd.DataFrame] | None, drift: float | None, form: dict | None, hills: dict | None
) -> list[Verdict]:
    return [_pacing(parts), _form(form), _hills(hills), _endurance(parts, drift)]


def _pacing(parts: list[pd.DataFrame] | None) -> Verdict:
    area = "페이싱"
    if parts is None:
        return Verdict(area, UNKNOWN, "이동 시간이 20분보다 짧습니다.")
    before, after = (average(part, "flat_speed") for part in parts)
    if not before or not after:
        return Verdict(area, UNKNOWN, "속도 기록이 없습니다.")
    slower = (1 - after / before) * 100
    reason = f"경사 환산 페이스가 전반 {pace(before)}, 후반 {pace(after)}입니다."
    if slower <= 3:
        return Verdict(area, GOOD, reason)
    return Verdict(
        area, POOR if slower > 8 else FAIR, reason,
        f"전반을 평지 기준 {pace((before + after) / 2)} 정도로 시작해 후반까지 같은 페이스를 지켜보세요.",
    )


def _form(form: dict | None) -> Verdict:
    area = "주법"
    if form is None:
        return Verdict(area, UNKNOWN, "10분 이상 달린 케이던스 기록이 있어야 합니다.")
    reason = f"평균 {form['cadence']:.0f}spm, 보폭 {form['step_length']:.2f}m입니다."
    change = form["change"]
    if change is None:
        return Verdict(area, UNKNOWN, reason + " 전반과 후반에 비슷한 경사가 부족해 변화는 비교하지 않았습니다.")
    signs = []
    if change["cadence"] <= -3:
        signs.append(f"케이던스가 {-change['cadence']:.0f}% 낮아졌고")
    if (change["stance_time"] or 0) >= 4:
        signs.append(f"지면 접촉 시간이 {change['stance_time']:.0f}% 길어졌고")
    if (change["vertical_ratio"] or 0) >= 5:
        signs.append(f"보폭 대비 상하 움직임이 {change['vertical_ratio']:.0f}% 커졌고")
    if not signs:
        return Verdict(area, GOOD, reason + " 비슷한 경사에서 후반에도 자세가 유지됐습니다.")
    reason += " 비슷한 경사에서 후반에 " + ", ".join(signs)[:-1] + "습니다."
    slower = change["speed"] is not None and change["speed"] <= -5
    if slower:  # 느려지면 케이던스와 접촉 시간도 저절로 바뀌므로 자세 탓으로 단정하지 않는다
        reason += " 페이스도 함께 느려져, 자세만의 변화로 보기는 어렵습니다."
    return Verdict(
        area, POOR if len(signs) > 1 and not slower else FAIR, reason,
        "후반에는 보폭을 늘리기보다 짧고 빠른 걸음으로 케이던스를 지켜보세요.",
    )


def _hills(hills: dict | None) -> Verdict:
    area = "오르막"
    if hills is None:
        return Verdict(area, UNKNOWN, "비교할 오르막이 없거나 평지와 내리막 기록이 부족합니다.")
    change = (hills["ratio"] - 1) * 100
    if abs(change) <= 10:
        return Verdict(area, GOOD, f"오르막의 힘 배분이 나머지 구간과 {abs(change):.0f}% 차이로 고릅니다.")
    if change > 0:
        return Verdict(
            area, POOR if change > 20 else FAIR,
            f"오르막에서 나머지 구간보다 {change:.0f}% 더 힘을 썼습니다.",
            "오르막에서는 페이스를 늦춰 숨이 평지와 비슷하게 유지되도록 달려보세요.",
        )
    return Verdict(area, FAIR, f"오르막에서 나머지 구간보다 {-change:.0f}% 힘을 덜 썼습니다. 걸었거나 아껴 달린 구간입니다.")


def _endurance(parts: list[pd.DataFrame] | None, drift: float | None) -> Verdict:
    area = "지구력"
    if drift is None:
        return Verdict(area, UNKNOWN, "20분 이상 이동한 속도와 심박 기록이 모두 있어야 합니다.")
    if sum(part["weight"].sum() for part in parts) < 2400:
        return Verdict(area, UNKNOWN, "이동 시간이 40분보다 짧아 지구력을 평가하지 않습니다.")
    if drift <= 5:
        change = f"{drift:.0f}%만 느려졌습니다" if drift >= 0.5 else "느려지지 않았습니다"
        return Verdict(area, GOOD, f"같은 심박으로 달리는 속도가 후반에 {change}.")
    return Verdict(
        area, POOR if drift > 10 else FAIR,
        f"같은 심박으로 달리는 속도가 후반에 {drift:.0f}% 느려졌습니다. 5% 이하가 기준입니다.",
        "편하게 대화할 수 있는 강도로 오래 달리는 날을 늘려보세요.",
    )
