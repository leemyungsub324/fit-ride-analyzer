"""NP, IF, TSS, 최대 평균값, 존처럼 강도를 나타내는 값."""

import numpy as np
import pandas as pd

BEST_DURATIONS = [5, 10, 20, 30, 60, 120, 300, 600, 1200, 2400, 3600, 5400, 7200, 10800, 14400]

# (이름, 아래 경계 %). 경계값 자체는 아래 존에 들어간다. 예: 역치는 FTP의 90% 초과 105% 이하
POWER_ZONES = [
    ("회복", 0), ("지구력", 55), ("템포", 75), ("역치", 90),
    ("VO₂ 맥스", 105), ("무산소", 120), ("신경근", 150),
]
HEART_RATE_ZONES = [
    ("휴식", 0), ("가벼운 운동", 50), ("지방 연소", 60), ("유산소", 70), ("역치", 80), ("최대", 90),
]


def per_second(track: pd.DataFrame, column: str) -> np.ndarray:
    """이동 중인 시간만 이어 붙인 1초 간격 값. 정차한 시간은 빠진다."""
    known = track[(track["weight"] > 0) & track[column].notna()]
    return np.repeat(known[column].to_numpy(), known["weight"].round().astype(int))


def normalized_power(power: np.ndarray) -> float | None:
    """30초 이동 평균을 네제곱해 평균 낸 값의 네제곱근. 30초보다 짧으면 None."""
    if len(power) < 30:
        return None
    return float(np.mean(_rolling_mean(power, 30) ** 4) ** 0.25)


def intensity(track: pd.DataFrame, ftp: float | None, weight: float | None) -> dict:
    """알 수 없는 값은 None. ftp가 없으면 IF와 TSS, weight가 없으면 W/kg이 None이다."""
    power = per_second(track, "power")
    heart_rate = per_second(track, "heart_rate")
    average = float(power.mean()) if len(power) else None
    np_ = normalized_power(power)
    factor = np_ / ftp if np_ and ftp else None
    return {
        "np": np_,
        "if": factor,
        "tss": len(power) / 3600 * factor**2 * 100 if factor else None,
        "vi": np_ / average if np_ and average else None,
        "ef": np_ / float(heart_rate.mean()) if np_ and len(heart_rate) else None,
        "work": float(power.sum()) / 1000 if len(power) else None,
        "avg_wkg": average / weight if average and weight else None,
    }


def best_averages(values: np.ndarray, durations: list[int] = BEST_DURATIONS) -> dict[int, float]:
    """지속 시간(초)마다 가장 높은 평균. 라이딩보다 긴 시간은 뺀다."""
    return {d: float(_rolling_mean(values, d).max()) for d in durations if d <= len(values)}


def zones(values: np.ndarray, reference: int, table: list[tuple[str, int]]) -> list[dict]:
    """reference(FTP나 최대 심박)의 %로 나눈 존마다 머문 시간. 높은 존부터."""
    # 존마다 가장 작은 정수값. 예: FTP 130의 55%는 71.5라서 지구력은 72W부터
    starts = [percent * reference // 100 + 1 if percent else 0 for _, percent in table]
    counts = np.histogram(values, bins=[*starts, np.inf])[0]
    result = []
    for i, (name, _) in enumerate(table):
        last = i == len(table) - 1
        result.append(
            {
                "name": name,
                "range": f"{starts[i]} 이상" if last else f"{starts[i]}–{starts[i + 1] - 1}",
                "seconds": int(counts[i]),
                "share": counts[i] / len(values) if len(values) else 0.0,
            }
        )
    return result[::-1]


def _rolling_mean(values: np.ndarray, window: int) -> np.ndarray:
    total = np.cumsum(np.r_[0.0, values])
    return (total[window:] - total[:-window]) / window
