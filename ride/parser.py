"""FIT 파일을 표 하나로 바꾼다. 화면(Streamlit) 코드는 여기에 두지 않는다."""

import io
import warnings
from dataclasses import dataclass, field

import fitdecode
import pandas as pd

# 출력 열 이름 -> FIT record 필드 후보. 앞의 필드가 비어 있으면 다음 필드를 쓴다.
_FIELDS = {
    "power": ("power",),
    "heart_rate": ("heart_rate",),
    "cadence": ("cadence",),
    "speed": ("enhanced_speed", "speed"),
    "altitude": ("enhanced_altitude", "altitude"),
    "distance": ("distance",),
    "latitude": ("position_lat",),
    "longitude": ("position_long",),
    "grade": ("grade",),
    "temperature": ("temperature",),
    "left_smoothness": ("left_pedal_smoothness",),
    "right_smoothness": ("right_pedal_smoothness",),
    "stance_time": ("stance_time",),  # ms
    "vertical_oscillation": ("vertical_oscillation",),  # 파일에는 mm, 표에는 cm
    "step_length": ("step_length",),  # 파일에는 mm, 표에는 m
}
_COLUMNS = [*_FIELDS, "right_balance"]
_SEMICIRCLE = 180 / 2**31  # FIT 좌표 단위를 도(degree)로 바꾸는 값
# 기기가 계산해 session에 저장한 값. 기록만으로는 똑같이 구할 수 없어 있으면 쓴다.
_DEVICE_TOTALS = ("total_ascent", "total_descent", "total_calories")
# 기기에 입력된 라이더 설정. (메시지, 필드) -> 이름. 앞에 있는 것을 먼저 쓴다.
_SETTINGS = {
    ("session", "threshold_power"): "ftp",
    ("zones_target", "functional_threshold_power"): "ftp",
    ("zones_target", "max_heart_rate"): "max_heart_rate",
    ("user_profile", "default_max_heart_rate"): "max_heart_rate",
    ("user_profile", "weight"): "weight",
}


class FitFileError(ValueError):
    """사용자에게 그대로 보여줄 수 있는 파일 오류."""


@dataclass(frozen=True)
class Ride:
    # 열은 항상 timestamp, elapsed_s, _COLUMNS. 기록이 없는 값은 NaN이다.
    records: pd.DataFrame
    # 파일 끝이 잘렸거나 손상되어 앞부분만 읽었으면 True
    truncated: bool = False
    # 기기가 저장한 _DEVICE_TOTALS 값. 없는 항목은 키도 없다.
    device_totals: dict[str, float] = field(default_factory=dict)
    # 기기에 저장된 ftp (W), weight (kg), max_heart_rate (bpm). 없는 항목은 키도 없다.
    settings: dict[str, float] = field(default_factory=dict)
    # FIT 종목 이름 (cycling, running 등). 파일에 없으면 None. 여러 종목이면 첫 종목
    sport: str | None = None


def parse_fit(data: bytes) -> Ride:
    rows = []
    totals = {}
    found = {}
    sport = None
    truncated = False
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with fitdecode.FitReader(
                io.BytesIO(data), check_crc=fitdecode.CrcCheck.READONLY
            ) as reader:
                for frame in reader:
                    if frame.frame_type != fitdecode.FIT_FRAME_DATA:
                        continue
                    if frame.name == "record":
                        rows.append(_read_record(frame))
                        continue
                    if frame.name in ("session", "sport") and sport is None:
                        value = frame.get_value("sport", fallback=None)
                        sport = value if isinstance(value, str) else None
                    if frame.name == "session":
                        for name in _DEVICE_TOTALS:
                            value = frame.get_value(name, fallback=None)
                            if value is not None:
                                totals[name] = totals.get(name, 0) + value
                    for message, name in _SETTINGS:
                        if frame.name == message:
                            value = frame.get_value(name, fallback=None)
                            if value:  # 0은 입력하지 않은 값이다
                                found[message, name] = value
    except Exception as error:  # 손상된 파일에서는 FitError 외의 예외도 나온다
        if not rows:
            raise FitFileError("FIT 파일로 읽을 수 없습니다. 파일이 손상되었거나 다른 형식입니다.") from error
        truncated = True

    records = pd.DataFrame(rows, columns=["timestamp", *_COLUMNS])
    records["timestamp"] = pd.to_datetime(records["timestamp"], utc=True)
    records = records.dropna(subset="timestamp")
    if records.empty:
        raise FitFileError("이 파일에는 라이딩 기록이 없습니다. 코스나 설정 파일이 아닌지 확인해 주세요.")

    for column in _COLUMNS:
        records[column] = pd.to_numeric(records[column], errors="coerce").astype("float64")
    # 심박 0은 측정 실패다. 파워와 케이던스의 0은 페달을 멈춘 실제 값이라 남긴다.
    records["heart_rate"] = records["heart_rate"].where(records["heart_rate"] > 0)

    records[["latitude", "longitude"]] *= _SEMICIRCLE
    records["vertical_oscillation"] /= 10
    records["step_length"] /= 1000

    records = (
        records.sort_values("timestamp", kind="stable")
        .drop_duplicates("timestamp", keep="last")
        .reset_index(drop=True)
    )
    elapsed = (records["timestamp"] - records["timestamp"].iloc[0]).dt.total_seconds()
    records.insert(1, "elapsed_s", elapsed)
    settings = {}
    for source, name in _SETTINGS.items():
        if source in found:
            settings.setdefault(name, found[source])
    return Ride(records, truncated, totals, settings, sport)


def _read_record(frame) -> dict:
    row = {"timestamp": frame.get_value("timestamp", fallback=None)}
    for column, names in _FIELDS.items():
        values = (frame.get_value(name, fallback=None) for name in names)
        row[column] = next((value for value in values if value is not None), None)
    # 러닝 케이던스의 홀수 걸음은 소수 필드에 나뉘어 있다
    fraction = frame.get_value("fractional_cadence", fallback=None)
    if row["cadence"] is not None and fraction:
        row["cadence"] += fraction
    # 맨 위 비트가 1이면 아래 7비트가 오른발 비율(%)이다. 0이면 어느 발인지 알 수 없다.
    balance = frame.get_value("left_right_balance", fallback=None, raw_value=True)
    if isinstance(balance, int) and balance != 0xFF and balance & 0x80:
        row["right_balance"] = balance & 0x7F
    return row
