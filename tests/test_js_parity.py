"""자바스크립트 계산(next/calc)이 같은 파일에서 파이썬과 같은 값을 내는지 비교한다."""

import dataclasses
import json
import math
import struct
import subprocess
from pathlib import Path

import nodejs_wheel
import numpy as np
import pandas as pd
import pytest

from ride import running
from ride.assessment import assess, highlights
from ride.climbs import course, find_climbs
from ride.gears import assign_gears, diagnose, gear_usage, wheel_circumference
from ride.intensity import (
    HEART_RATE_ZONES, POWER_ZONES, best_averages, intensity, per_second, zones,
)
from ride.pacing import climb_pacing, decoupling, ftp_too_low, halves
from ride.parser import FitFileError, parse_fit
from ride.pedaling import balance, style
from ride.series import chart_series, route_points
from ride.summary import laps, stops, summarize, value_range
from ride.track import build_track
from tests.fit_builder import START, _crc, _definition, add_hills, build_fit, ride_rows, run_rows

NODE = Path(nodejs_wheel.__file__).parent / "node.exe"
if not NODE.exists():
    NODE = Path(nodejs_wheel.__file__).parent / "bin" / "node"
FTP, WEIGHT, MAX_HR, THRESHOLD = 210, 67, 190, 1000 / 330
BIKE = {
    "rings": [34, 50], "cogs": [11, 12, 13, 14, 15, 17, 19, 21, 24, 27, 30],
    "circumference": wheel_circumference("700×30c"), "new_cog": 34,
}
EVERYTHING = (
    "power", "heart_rate", "cadence", "temperature", "right_balance", "left_smoothness", "right_smoothness",
)


def python_report(data: bytes) -> dict:
    try:
        ride = parse_fit(data)
    except FitFileError as error:
        return {"error": str(error)}
    track = build_track(ride.records)
    climbs, long_stops, parts = find_climbs(track), stops(track), halves(track)
    drift = decoupling(parts) if parts else None
    gear = diagnose(track, climbs, **BIKE)
    ftp_low = ftp_too_low(track, FTP)
    pedaling, sides, pacing = style(track, FTP), balance(track), climb_pacing(track, climbs, FTP)
    verdicts = assess(gear, pedaling, sides, pacing, parts, drift, ftp_low, BIKE["new_cog"])
    good, fixes = highlights(verdicts)
    run = running.running_track(track)
    run_parts = running.run_halves(run)
    run_drift = running.run_decoupling(run_parts)
    form = running.running_form(run)
    hills = running.climb_effort(run, climbs) if climbs else None
    gears = assign_gears(track, BIKE["rings"], BIKE["cogs"], BIKE["circumference"])
    return {
        "ride": {
            "truncated": ride.truncated, "totals": ride.device_totals, "settings": ride.settings, "sport": ride.sport,
        },
        "track": track.drop(columns="timestamp").to_dict("list"),
        "summary": summarize(track, ride.device_totals),
        "ranges": [
            value_range(track, name, name == "cadence")
            for name in ("speed", "power", "heart_rate", "cadence", "grade", "temperature")
        ],
        "laps": laps(track),
        "stops": long_stops,
        "climbs": climbs,
        "course": course(track, climbs, long_stops),
        "intensity": intensity(track, FTP, WEIGHT),
        "best_power": list(best_averages(per_second(track, "power")).items()),
        "power_zones": zones(per_second(track, "power"), FTP, POWER_ZONES),
        "heart_zones": zones(per_second(track, "heart_rate"), MAX_HR, HEART_RATE_ZONES),
        "halves": parts, "drift": drift, "ftpLow": ftp_low, "gear": gear, "pedaling": pedaling,
        "sides": sides, "pacing": pacing, "verdicts": verdicts,
        "highlights": {"good": good, "fixes": fixes},
        "usage": gear_usage(track, gears),
        "series": [chart_series(track, name) for name in ("power", "speed")],
        "route": route_points(track).dropna(subset=["latitude", "longitude"]),
        "run": {
            "track": {name: run[name] for name in ("cadence", "step_length", "flat_speed")},
            "intensity": running.run_intensity(run, THRESHOLD),
            "slow": running.threshold_too_slow(run, THRESHOLD),
            "zones": running.pace_zones(run, THRESHOLD),
            "best": list(running.best_efforts(run).items()),
            "drift": run_drift, "form": form, "hills": hills, "laps": running.run_laps(run),
            "verdicts": running.assess_run(run_parts, run_drift, form, hills),
        },
    }


def js_report(data: bytes, folder: Path) -> dict:
    path = folder / "sample.fit"
    path.write_bytes(data)
    options = {
        "ftp": FTP, "weight": WEIGHT, "maxHr": MAX_HR, "threshold": THRESHOLD,
        "bike": {**{k: v for k, v in BIKE.items() if k != "new_cog"}, "newCog": BIKE["new_cog"]},
    }
    script = Path(__file__).with_name("report.mjs")
    done = subprocess.run([NODE, script, path, json.dumps(options)], capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def plain(value):
    """JSON과 비교할 수 있는 값으로 바꾼다. NaN과 무한대는 None이 된다."""
    if dataclasses.is_dataclass(value):
        value = dataclasses.asdict(value)
    if isinstance(value, pd.DataFrame):
        value = value.to_dict("records")
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, pd.Series, np.ndarray)):
        return [plain(v) for v in value]
    if isinstance(value, np.generic):
        value = value.item()
    if value is pd.NaT or value is pd.NA or (isinstance(value, float) and not math.isfinite(value)):
        return None
    return value


def differences(expected, actual, where="") -> list[str]:
    """파이썬에만 있는 항목도, 값이 다른 항목도 모두 적는다. 자바스크립트에만 있는 항목도 다른 것으로 본다."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        return [
            line for key in expected.keys() | actual.keys()
            for line in (
                differences(expected[key], actual[key], f"{where}.{key}")
                if key in expected and key in actual
                else [f"{where}.{key}: {'JS' if key in expected else '파이썬'}에 없음"]
            )
        ]
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return [f"{where}: 개수 {len(expected)} != {len(actual)}"]
        return [
            line for i, pair in enumerate(zip(expected, actual)) for line in differences(*pair, f"{where}[{i}]")
        ]
    numbers = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (expected, actual))
    if numbers and math.isclose(expected, actual, rel_tol=1e-7, abs_tol=1e-7):
        return []
    if not numbers and type(expected) is type(actual) and expected == actual:
        return []
    return [f"{where}: {expected!r} != {actual!r}"]


def hilly(**kwargs) -> bytes:
    return build_fit(add_hills(ride_rows(3 * 3600, EVERYTHING, pause=(3600, 900))), **kwargs)


def noisy() -> bytes:
    """값이 군데군데 빠지고 고도가 흔들리는 파일."""
    rng = np.random.default_rng(3)
    rows = add_hills(ride_rows(5000, EVERYTHING))
    for row in rows:
        row["altitude"] += rng.normal(0, 1)
        for name in (*EVERYTHING, "speed", "altitude", "distance", "latitude"):
            if rng.random() < 0.03:
                row[name] = None
    return build_fit(rows)


def steep_run() -> list[dict]:
    """오르막에서 힘을 더 쓰고 중간에 걷는 러닝."""
    rows = run_rows(4000)
    for i, row in enumerate(rows):
        row["altitude"] = 200 - 60 * math.cos(row["distance"] / 500)
        if i % 900 < 100:
            row["cadence"] = 50
    return rows


def grinding() -> list[dict]:
    """가장 가벼운 기어로도 느리게 밟고, 후반에 한쪽 발로 쏠리는 라이딩."""
    rows = add_hills(ride_rows(6000, EVERYTHING))
    for i, row in enumerate(rows):
        if math.sin(row["distance"] / 1000) > 0.3:
            row["speed"], row["power"] = 2.143 * 34 / 30 * 50 / 60, 320 if i < 3000 else 240
            row["cadence"] = 50
        row["right_balance"] = 52 + 5 * i / 6000
    return rows


def odd_format() -> bytes:
    """다른 기기가 쓰는 형식: 빅 엔디언, 압축 시각, 개발자 필드, 배열 필드, 정의 바꾸기, enhanced 필드."""
    body = struct.pack(">BBBHB", 0x40, 0, 1, 20, 5)  # 빅 엔디언
    body += bytes([253, 4, 0x86, 73, 4, 0x86, 78, 4, 0x86, 5, 4, 0x86, 7, 2, 0x84])
    for t in range(1500):
        body += struct.pack(">BIIIIH", 0, START + t, 7000 + t, 3000 + t, t * 750, 150 + t % 40)
    # 개발자 필드(2바이트)와 배열 필드(3바이트)를 건너뛰고, 시각은 헤더의 5비트로 읽는다
    body += struct.pack("<BBBHB", 0x60, 0, 0, 20, 4) + bytes([5, 4, 0x86, 7, 2, 0x84, 200, 3, 0x02, 3, 1, 0x02])
    body += bytes([1, 0, 2, 0])
    for t in range(1500, 3000):
        stamp = (START + t) & 0x1F
        body += struct.pack("<BIH3sB2s", 0x80 | stamp, t * 750, 180 + t % 30, b"\1\2\3", 140, b"\7\7")
    body += _definition(5, 18, [(5, 1, 0x00)]) + bytes([5, 21])
    return wrap(body)


def wrap(body: bytes) -> bytes:
    header = struct.pack("<BBHI4s", 14, 0x20, 2195, len(body), b".FIT")
    header += struct.pack("<H", _crc(header))
    return header + body + struct.pack("<H", _crc(header + body))


SAMPLES = {
    "hilly": lambda: hilly(ascent=310, calories=1200, ftp=210, weight=67.5),
    "truncated": lambda: (data := hilly())[: len(data) // 2],
    "noisy": noisy,
    "no_power": lambda: build_fit(ride_rows(3600, sensors=("heart_rate", "cadence"))),
    "no_sensors": lambda: build_fit(ride_rows(3600, sensors=())),
    "power_only": lambda: build_fit([{"timestamp": START + t, "power": 100 + t % 90} for t in range(2000)]),
    "time_only": lambda: build_fit([{"timestamp": START + t} for t in range(100)]),
    "one_record": lambda: build_fit(ride_rows(1)),
    "short": lambda: build_fit(ride_rows(25)),
    "unordered": lambda: build_fit([{"timestamp": START + t, "power": p} for t, p in [(1, 10), (0, 20), (1, 30)]]),
    "run": lambda: build_fit(run_rows(4200), ascent=390, calories=850, weight=62, sport=1),
    "run_basic": lambda: build_fit(run_rows(1800, sensors=()), sport=1),
    "tired_run": lambda: build_fit(run_rows(5000, tired=0.35), sport=1),
    "steep_run": lambda: build_fit(steep_run(), sport=1),
    "easy_ride": lambda: build_fit([
        {**row, "cadence": 92, "power": 150, "right_balance": 50 + i % 2}
        for i, row in enumerate(ride_rows(5000, EVERYTHING))
    ]),
    "grinding": lambda: build_fit(grinding()),
    "odd_format": odd_format,
    "flipped_byte": lambda: (data := bytearray(build_fit(ride_rows(500)))).__setitem__(5000, data[5000] ^ 0x55) or bytes(data),
    "two_files": lambda: build_fit(ride_rows(700)) + build_fit(run_rows(5), sport=1),
    "no_records": lambda: build_fit([]),
    "empty": lambda: b"",
    "not_fit": lambda: b"not a fit file",
    "zeros": lambda: b"\x00" * 200,
}


@pytest.mark.parametrize("name", SAMPLES)
def test_javascript_matches_python(name, tmp_path):
    data = SAMPLES[name]()
    expected, actual = plain(python_report(data)), js_report(data, tmp_path)
    if "error" in expected:  # 안내 문구는 새 버전에서 고쳤으므로 오류로 처리하는지만 본다
        assert "error" in actual
        return
    found = differences(expected, actual)
    assert not found, f"{len(found)}곳이 다름\n" + "\n".join(found[:25])


def test_every_ride_verdict_matches(tmp_path):
    """평가 문장과 기준을 무작위 수치로 비교한다. 합성 파일만으로는 나오지 않는 갈래가 많다."""
    rng = np.random.default_rng(1)
    maybe = lambda value, chance=0.8: value if rng.random() < chance else None  # noqa: E731
    cases = []
    for _ in range(1500):
        total = {
            "verdict": str(rng.choice(["유지", "부족", "남음"])), "low_share": rng.random(),
            "at_lowest_share": rng.random(), "low_cadence": rng.uniform(40, 60), "advised": [34, 27],
            "cadence_advised": rng.uniform(60, 80), "cadence_new": maybe(rng.uniform(50, 70)),
            "too_light": rng.random(),
        }
        climbs = [
            {
                "number": i + 1, "late": bool(rng.random() < 0.5), "power": rng.uniform(100, 300),
                "intensity": rng.uniform(0.6, 1.5), "limit": 1.0, "over": bool(rng.random() < 0.3),
            }
            for i in range(3)
        ]
        cases.append({
            "gear": maybe({
                "total": total, "lowest": [34, 30], "lowest_used": bool(rng.random() < 0.5),
                "input_wrong": bool(rng.random() < 0.2),
            }),
            "newCog": maybe(34),
            "pedaling": maybe({
                "cadence": rng.uniform(50, 100), "torque": rng.uniform(10, 50), "heavy": rng.uniform(0, 0.5),
                "change": maybe({"cadence": rng.uniform(-12, 5), "torque": rng.uniform(-5, 5)}),
            }),
            "sides": maybe({
                "right": rng.uniform(45, 55), "first": rng.uniform(48, 52), "second": rng.uniform(48, 52),
            }),
            "pacing": maybe({"climbs": climbs, "drop": maybe(rng.uniform(-10, 30))}, 0.6),
            "parts": maybe([
                {"avg_power": maybe(rng.uniform(150, 250)), "moving_time": float(rng.uniform(1200, 4000))}
                for _ in range(2)
            ]),
            "drift": maybe(rng.uniform(-5, 15)),
            "ftpLow": bool(rng.random() < 0.3),
        })
        if cases[-1]["parts"] is None:
            cases[-1]["drift"] = None
    expected = []
    for case in cases:
        verdicts = assess(
            case["gear"], case["pedaling"], case["sides"], case["pacing"], case["parts"], case["drift"],
            case["ftpLow"], case["newCog"],
        )
        good, fixes = highlights(verdicts)
        expected.append(plain({"verdicts": verdicts, "good": good, "fixes": fixes}))
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases), encoding="utf-8")
    module = (Path(__file__).parents[1] / "next/calc/assessment.js").as_uri()
    code = (
        f"import {{ assess, highlights }} from {json.dumps(module)}; import {{ readFileSync }} from 'node:fs';"
        "const cases = JSON.parse(readFileSync(process.argv[1]));"
        "console.log(JSON.stringify(cases.map((c) => { const v = assess(c); return { verdicts: v, ...highlights(v) }; })));"
    )
    done = subprocess.run(
        [NODE, "--input-type=module", "-e", code, path], capture_output=True, encoding="utf-8",
    )
    assert done.returncode == 0, done.stderr
    found = differences(expected, json.loads(done.stdout))
    assert not found, "\n".join(found[:10])
