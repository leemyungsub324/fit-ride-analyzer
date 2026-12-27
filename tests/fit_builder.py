"""테스트용 합성 FIT 파일을 만든다. 실제 라이딩 파일은 GPS 때문에 쓰지 않는다.

직접 올려볼 샘플이 필요하면: python -m tests.fit_builder <폴더>
"""

import math
import struct
import sys
from pathlib import Path

START = 1_100_000_000  # FIT 시각 (1989-12-31 UTC 기준 초)

# 이름: (필드 번호, FIT 타입, struct 형식, 결측값, 저장값으로 바꾸는 함수)
FIELDS = {
    "timestamp": (253, 0x86, "I", 0xFFFFFFFF, int),
    "power": (7, 0x84, "H", 0xFFFF, int),
    "heart_rate": (3, 0x02, "B", 0xFF, int),
    "cadence": (4, 0x02, "B", 0xFF, int),
    "distance": (5, 0x86, "I", 0xFFFFFFFF, lambda v: round(v * 100)),
    "speed": (6, 0x84, "H", 0xFFFF, lambda v: round(v * 1000)),
    "altitude": (2, 0x84, "H", 0xFFFF, lambda v: round((v + 500) * 5)),
    "latitude": (0, 0x85, "i", 0x7FFFFFFF, lambda v: round(v * 2**31 / 180)),
    "grade": (9, 0x83, "h", 0x7FFF, lambda v: round(v * 100)),
    "temperature": (13, 0x01, "b", 0x7F, int),
    "right_balance": (30, 0x02, "B", 0xFF, lambda v: 0x80 | int(v)),
    "left_smoothness": (45, 0x02, "B", 0xFF, lambda v: round(v * 2)),
    "right_smoothness": (46, 0x02, "B", 0xFF, lambda v: round(v * 2)),
    "stance_time": (41, 0x84, "H", 0xFFFF, lambda v: round(v * 10)),  # ms
    "vertical_oscillation": (39, 0x84, "H", 0xFFFF, lambda v: round(v * 10)),  # mm
    "step_length": (85, 0x84, "H", 0xFFFF, lambda v: round(v * 10)),  # mm
    "fractional_cadence": (53, 0x02, "B", 0xFF, lambda v: round(v * 128)),
    "longitude": (1, 0x85, "i", 0x7FFFFFFF, lambda v: round(v * 2**31 / 180)),
}


def _crc(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc


def _definition(local: int, message: int, fields: list[tuple[int, int, int]]) -> bytes:
    head = struct.pack("<BBBHB", 0x40 | local, 0, 0, message, len(fields))
    return head + b"".join(struct.pack("BBB", *field) for field in fields)


def build_fit(rows: list[dict], ascent=None, calories=None, ftp=None, weight=None, sport=2) -> bytes:
    """rows의 키가 곧 record 필드가 된다. 값이 None이면 결측값으로 저장한다.

    ascent나 calories를 주면 기기가 계산한 값처럼 session에, ftp와 weight는 라이더 설정에 저장한다.
    sport는 FIT 종목 번호다 (1: 러닝, 2: 사이클링). None이면 적지 않는다.
    """
    body = _definition(0, 0, [(0, 1, 0x00)]) + struct.pack("<BB", 0, 4)  # file_id: activity
    if ftp is not None:
        body += _definition(3, 7, [(3, 2, 0x84)]) + struct.pack("<BH", 3, ftp)  # zones_target
    if weight is not None:
        body += _definition(4, 3, [(4, 2, 0x84)]) + struct.pack("<BH", 4, round(weight * 10))
    if rows:
        specs = [FIELDS[name] for name in rows[0]]
        body += _definition(1, 20, [(s[0], struct.calcsize(s[2]), s[1]) for s in specs])
        layout = "<B" + "".join(s[2] for s in specs)
        for row in rows:
            values = [s[3] if v is None else s[4](v) for s, v in zip(specs, row.values())]
            body += struct.pack(layout, 1, *values)
    if ascent is not None or calories is not None:
        totals = [0xFFFF if v is None else v for v in (ascent, calories)]
        body += _definition(2, 18, [(22, 2, 0x84), (11, 2, 0x84)])
        body += struct.pack("<BHH", 2, *totals)
    if sport is not None:
        body += _definition(5, 12, [(0, 1, 0x00)]) + struct.pack("<BB", 5, sport)
    header = struct.pack("<BBHI4s", 14, 0x20, 2195, len(body), b".FIT")
    header += struct.pack("<H", _crc(header))
    return header + body + struct.pack("<H", _crc(header + body))


def ride_rows(
    seconds: int,
    sensors=("power", "heart_rate", "cadence"),
    pause=None,
    speed=lambda t: 8.0,
) -> list[dict]:
    """1초 간격 라이딩. pause=(시작 초, 길이)이면 그동안 멈춰 있고 기록도 하지 않는다."""
    values = {
        "power": lambda t: 0 if t % 120 < 10 else 180 + 60 * math.sin(t / 90),
        "heart_rate": lambda t: 140 + 20 * math.sin(t / 200),
        "cadence": lambda t: 0 if t % 120 < 10 else 85 + 5 * math.sin(t / 30),
        "temperature": lambda t: 14 + t / 1800,
        "right_balance": lambda t: 51 + 4 * math.sin(t / 7),
        "left_smoothness": lambda t: 0 if t % 120 < 10 else 27 + 3 * math.sin(t / 40),
        "right_smoothness": lambda t: 0 if t % 120 < 10 else 28 + 3 * math.cos(t / 40),
    }
    rows = []
    distance = 0.0
    for t in range(seconds):
        if pause and pause[0] <= t < pause[0] + pause[1]:
            continue
        row = {
            "timestamp": START + t,
            "distance": distance,
            "speed": speed(t),
            "altitude": 50 + 30 * math.sin(distance / 4800),
            # 바다 한가운데(적도, 경도 0)를 도는 가짜 경로
            "latitude": 0.05 * math.sin(distance / 13600),
            "longitude": 0.08 * math.cos(distance / 13600),
        }
        row.update({name: values[name](t) for name in sensors})
        rows.append(row)
        distance += speed(t)
    return rows


def add_hills(rows: list[dict]) -> list[dict]:
    """120m를 오르내리는 언덕을 넣고, 경사에 맞춰 속도와 기어를 바꾼다.

    오르막은 가벼운 기어를 두고 무겁게 밟고, 갈수록 느려진다. 총평에 고칠 점이 나오게 하려는 것이다.
    """
    ratios = [ring / cog for ring in (50, 34) for cog in (11, 13, 15, 17, 19, 21, 24, 27, 30)]
    distance = 0.0
    for i, row in enumerate(rows):
        slope = math.sin(distance / 1000)  # 경사는 최대 6%
        tired = i / len(rows)
        speed = 8 - (4 + tired) * slope
        target = 60 - 8 * tired if slope > 0.3 else 82
        row["power"] = round(row["power"] * (1.15 - 0.3 * tired))
        row.update(distance=distance, speed=speed, altitude=110 - 60 * math.cos(distance / 1000))
        if row["cadence"]:
            ratio = min(ratios, key=lambda r: abs(speed / 2.105 / r * 60 - target))
            row["cadence"] = round(speed / 2.105 / ratio * 60)
        distance += speed
    return rows


def run_rows(seconds: int, sensors=("heart_rate", "cadence", "form"), tired=0.1) -> list[dict]:
    """1초 간격 러닝. 후반으로 갈수록 tired 비율만큼 느려지고 자세가 무너진다."""
    rows = []
    distance = 0.0
    for t in range(seconds):
        fade = tired * t / seconds
        speed = (3.1 - 0.5 * math.sin(distance / 300)) * (1 - fade)
        steps = 176 * (1 - fade * 0.7)  # 두 발 기준
        row = {
            "timestamp": START + t, "distance": distance, "speed": speed,
            "altitude": 60 - 15 * math.cos(distance / 300),
            "latitude": 0.02 * math.sin(distance / 3000), "longitude": 0.02 * math.cos(distance / 3000),
        }
        if "heart_rate" in sensors:
            row["heart_rate"] = 145 + 15 * t / seconds
        if "cadence" in sensors:
            row["cadence"], row["fractional_cadence"] = divmod(round(steps) / 2, 1)
        if "form" in sensors:
            row["stance_time"] = 240 * (1 + fade)
            row["vertical_oscillation"] = 85.0
            row["step_length"] = speed / steps * 60 * 1000
        rows.append(row)
        distance += speed
    return rows


def main(folder: str) -> None:
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    everything = (
        "power", "heart_rate", "cadence", "temperature",
        "right_balance", "left_smoothness", "right_smoothness",
    )
    rows = add_hills(ride_rows(3 * 3600, everything, pause=(3600, 900)))
    full = build_fit(rows, ascent=310, calories=1200, ftp=210, weight=67)
    samples = {
        "full.fit": full,
        "run.fit": build_fit(run_rows(4200), ascent=390, calories=850, weight=62, sport=1),
        "run_basic.fit": build_fit(run_rows(1800, sensors=()), sport=1),
        "no_power.fit": build_fit(ride_rows(3600, sensors=("heart_rate", "cadence"))),
        "no_sensors.fit": build_fit(ride_rows(3600, sensors=())),
        "truncated.fit": full[: len(full) // 2],
        "broken.fit": b"not a fit file",
    }
    for name, data in samples.items():
        (out / name).write_bytes(data)


if __name__ == "__main__":
    main(sys.argv[1])
