"""인스타 스토리 이미지에 넣을 경로와 수치 (next/calc/share.js)."""

import json
import math
import subprocess
from pathlib import Path

from tests.test_js_parity import NODE

MODULE = (Path(__file__).parents[1] / "next/calc/share.js").as_uri()


def run_js(expression: str):
    code = f"import * as share from {json.dumps(MODULE)}; console.log(JSON.stringify({expression}));"
    done = subprocess.run([NODE, "--input-type=module", "-"], input=code, capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def track(places: list[tuple[float, float]]) -> str:
    """동쪽, 북쪽으로 몇 m인지 적은 곳을 1초마다 지나는 기록."""
    n = len(places)
    columns = {
        "elapsed_s": list(range(n)), "distance": [0] * n,
        "latitude": [north / 111195 for _, north in places], "longitude": [east / 111195 for east, _ in places],
        **{name: [0] * n for name in ("speed", "power", "heart_rate", "altitude")},
    }
    return json.dumps(columns)


def lines(places, hide=True):
    found = run_js(f"share.routeLines({track(places)}, {json.dumps(hide)})")
    return [[(p["longitude"] * 111195, p["latitude"] * 111195) for p in line] for line in found]


def test_everything_near_the_start_and_end_is_hidden():
    # 집에서 나가 돌아오는 길에 집 앞을 한 번 더 지난다. 도착은 2km 떨어진 곳
    out = [(0, y) for y in range(0, 3000, 20)]
    back = [(100, y) for y in range(3000, -3000, -20)]
    end = [(x, -3000) for x in range(100, 2000, 20)]
    shown = lines(out + back + end)
    assert len(shown) == 2
    for point in sum(shown, []):
        assert math.dist(point, (0, 0)) >= 499
        assert math.dist(point, (1980, -3000)) >= 499


def test_whole_route_is_kept_only_when_asked():
    places = [(x, 0) for x in range(0, 3000, 20)]
    assert len(lines(places, hide=False)[0]) == 150
    assert len(sum(lines(places), [])) < 110


def test_short_or_missing_routes_leave_nothing_to_draw():
    assert lines([(x, 0) for x in range(0, 400, 20)]) == []
    assert run_js("share.routeLines({elapsed_s: [0, 1], distance: [0, 1], latitude: [NaN, NaN], longitude: [NaN, NaN],"
                  "speed: [1, 1], power: [1, 1], heart_rate: [1, 1], altitude: [1, 1]}, true)") == []


def test_route_fits_the_box_with_north_up():
    found = run_js(
        f"share.fitLines(share.routeLines({track([(0, 0), (1000, 0), (1000, 500)])}, false), {{x: 10, y: 20, width: 200, height: 300}})"
    )[0]
    (x0, y0), (x1, _), (_, y2) = found
    assert math.isclose(x0, 10, abs_tol=0.1) and math.isclose(x1, 210, abs_tol=0.1)
    assert math.isclose(y0 - y2, 100, abs_tol=0.1)


def test_unknown_figures_are_left_out():
    summary = {"moving_time": 3600, "ascent": 120, "avg_speed": 5, "avg_heart_rate": None, "avg_power": None,
               "avg_cadence": None, "calories": None}
    assert run_js(f"share.figures({json.dumps(summary)}, false)") == [
        ["이동 시간", "1:00:00", ""], ["획득고도", "120", "m"], ["평균 속도", "18.0", "km/h"],
    ]
    assert run_js(f"share.figures({json.dumps(summary)}, true)")[1] == ["평균 페이스", "3:20", "/km"]
