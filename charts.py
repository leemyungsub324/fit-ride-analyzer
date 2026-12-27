"""Altair 그래프. 계산은 ride/에서 끝난 값을 받는다."""

import altair as alt
import pandas as pd

from ride.running import pace
from ride.series import chart_series, route_points

GRAY = "#8a8a8a"  # 밝은 화면과 어두운 화면에서 모두 읽히는 보조 색
BLUE, ORANGE, GREEN, RED = "#257de0", "#f47230", "#00a888", "#ec4647"

# 지도 색: 배경과 가장 비슷한 쪽이 낮은 값
RAMPS = {
    "light": ["#b5d5fb", "#257de0", "#0a2f66"],
    "dark": ["#1d4a80", "#338ced", "#d6e9ff"],
}
# 이름: (열, 단위)
ROUTE_METRICS = {
    "속도": ("speed", "km/h"),
    "파워": ("power", "W"),
    "심박": ("heart_rate", "bpm"),
    "고도": ("altitude", "m"),
    "페이스": ("pace", "분/km"),
}
SLOWEST_PACE = 15  # 분/km. 이보다 느리면 멈췄거나 걷는 것으로 보고 페이스 그래프에서 뺀다
# Vega 식: 5.5를 '5:30'으로
PACE_LABEL = "floor(round(datum.value * 60) / 60) + ':' + format(round(datum.value * 60) % 60, '02d')"


def clock(seconds: float) -> str:
    total = round(seconds)
    return f"{total // 3600}:{total % 3600 // 60:02d}:{total % 60:02d}"


def metric_chart(
    track: pd.DataFrame,
    column: str,
    name: str,
    unit: str,
    color: str,
    by_distance: bool,
    scale: float = 1,
    zero: bool = True,
    average: float | None = None,
    digits: int = 0,
    stops: pd.DataFrame | None = None,
    climbs: list[dict] | None = None,
):
    """값 하나를 면으로 그린 그래프. average는 이미 scale을 곱한 값이다.

    climbs를 주면 그 구간을 칠하고 번호를 붙인다 (by_distance일 때만).
    """
    data = _axis(chart_series(track, column), by_distance)
    data["value"] *= scale
    x = _x(track, by_distance)
    if zero:
        floor, y_scale = 0, alt.Scale(zero=True)
    else:
        # 0부터 칠하면 변화가 눌리므로 값의 범위에 맞춘 바닥에서부터 칠한다
        low, high = data["value"].min(), data["value"].max()
        margin = max((high - low) * 0.1, 1)
        floor, y_scale = low - margin, alt.Scale(domain=[low - margin, high + margin], nice=False)
    y = alt.Y("value:Q", title=unit, scale=y_scale)
    area = (
        alt.Chart(data)
        .mark_area(color=color, opacity=0.3, line={"color": color, "strokeWidth": 1.2})
        .encode(x=x, y=y, y2=alt.datum(floor))
    )
    layers = [area]
    if climbs and by_distance:
        bands = pd.DataFrame(
            {"x": c["start"] / 1000, "end": c["end"] / 1000, "number": str(i)}
            for i, c in enumerate(climbs, 1)
        )
        bands["middle"] = (bands["x"] + bands["end"]) / 2
        base = alt.Chart(bands)
        layers.insert(0, base.mark_rect(color=ORANGE, opacity=0.25).encode(x=x, x2="end:Q"))
        layers.append(
            base.mark_text(color=ORANGE, fontSize=14, fontWeight="bold", baseline="top")
            .encode(x="middle:Q", y=alt.value(2), text="number:N")
        )
    if average is not None:
        rule = alt.Chart(pd.DataFrame({"value": [average]}))
        layers.append(rule.mark_rule(color=GRAY, strokeDash=[5, 4]).encode(y="value:Q"))
    if stops is not None and not stops.empty:
        layers.append(_stop_rules(stops, by_distance))
    layers.append(_hover(data, x, y, color, [(f"{name} ({unit})", "value", digits)]))
    return alt.layer(*layers).properties(height=200)


def pace_chart(track: pd.DataFrame, by_distance: bool, average: float | None):
    """페이스 그래프. 빠를수록 위로 간다. average는 m/s."""
    data = _axis(chart_series(track, "speed"), by_distance)
    # GPS 속도의 흔들림을 줄인다. 기록이 끊긴 곳은 이어 붙이지 않는다
    data["value"] = data["value"].rolling(5, center=True, min_periods=1).mean().where(data["value"].notna())
    data["label"] = data["value"].map(pace)
    data["value"] = _minutes(data["value"])
    fast, slow = data["value"].min(), data["value"].quantile(0.98)
    margin = max((slow - fast) * 0.1, 0.1)
    domain = [slow + margin, max(fast - margin, 0)]
    x = _x(track, by_distance)
    y = alt.Y(
        "value:Q", title="분/km", scale=alt.Scale(domain=domain, nice=False, clamp=True),
        axis=alt.Axis(labelExpr=PACE_LABEL),
    )
    area = (
        alt.Chart(data)
        .mark_area(color=GREEN, opacity=0.3, line={"color": GREEN, "strokeWidth": 1.2})
        .encode(x=x, y=y, y2=alt.datum(domain[0]))
    )
    layers = [area]
    if average:
        rule = alt.Chart(pd.DataFrame({"value": [1000 / average / 60]}))
        layers.append(rule.mark_rule(color=GRAY, strokeDash=[5, 4]).encode(y="value:Q"))
    nearest = _nearest("x")
    layers.append(
        alt.Chart(data.dropna(subset="value"))
        .mark_circle(color=GREEN, size=70)
        .encode(
            x=x, y=y, opacity=alt.condition(nearest, alt.value(1), alt.value(0)),
            tooltip=[alt.Tooltip("clock:N", title="경과 시간"), alt.Tooltip("label:N", title="페이스 (분/km)")],
        )
        .add_params(nearest)
    )
    return alt.layer(*layers).properties(height=200)


def _minutes(speed: pd.Series) -> pd.Series:
    """m/s를 분/km로. SLOWEST_PACE보다 느리면 NaN."""
    return (1000 / 60 / speed.where(speed > 0)).where(lambda minutes: minutes <= SLOWEST_PACE)


def smoothness_chart(track: pd.DataFrame, by_distance: bool):
    sides = {"왼쪽": "left_smoothness", "오른쪽": "right_smoothness"}
    data = pd.concat(
        [_axis(chart_series(track, column), by_distance).assign(side=side)
         for side, column in sides.items() if track[column].notna().any()]
    )
    return (
        alt.Chart(data)
        .mark_line(strokeWidth=1.2, opacity=0.8)
        .encode(
            x=_x(track, by_distance),
            y=alt.Y("value:Q", title="%"),
            color=alt.Color(
                "side:N",
                title=None,
                scale=alt.Scale(domain=list(sides), range=[BLUE, ORANGE]),
                legend=alt.Legend(orient="top"),
            ),
            tooltip=["side:N", alt.Tooltip("value:Q", title="%", format=".0f")],
        )
        .properties(height=240)
    )


def balance_chart(track: pd.DataFrame, by_distance: bool):
    pedaling = track.assign(right_balance=track["right_balance"].where(track["power"] > 0))
    data = _axis(chart_series(pedaling, "right_balance"), by_distance).dropna(subset="value")
    data["left"] = 100 - data["value"]
    y = alt.Y("value:Q", title="오른쪽 %", scale=alt.Scale(domain=[0, 100]))
    middle = alt.Chart(pd.DataFrame({"value": [50]})).mark_rule(color=GRAY, strokeDash=[5, 4])
    points = (
        alt.Chart(data)
        .mark_circle(color="#6a4ce2", size=14, opacity=0.6)
        .encode(
            x=_x(track, by_distance),
            y=y,
            tooltip=[
                alt.Tooltip("clock:N", title="경과 시간"),
                alt.Tooltip("left:Q", title="왼쪽 (%)", format=".0f"),
                alt.Tooltip("value:Q", title="오른쪽 (%)", format=".0f"),
            ],
        )
    )
    return (middle.encode(y="value:Q") + points).properties(height=200)


def zone_chart(zones: list[dict], color: str):
    data = pd.DataFrame(zones)
    data["label"] = data["name"] + "  " + data["range"]
    data["text"] = data["seconds"].map(clock) + "  ·  " + data["share"].map("{:.1%}".format)
    y = alt.Y("label:N", title=None, sort=None, axis=alt.Axis(labelLimit=260, ticks=False))
    # 가장 긴 막대 옆에도 글자가 들어가도록 여백을 둔다
    x = alt.X("share:Q", axis=None, scale=alt.Scale(domain=[0, max(data["share"].max(), 0.01) * 1.35]))
    base = alt.Chart(data).encode(x=x, y=y)
    bars = base.mark_bar(color=color, cornerRadiusEnd=4, height=16)
    text = base.mark_text(align="left", dx=8, color=GRAY, fontSize=13).encode(text="text:N")
    return (bars + text).properties(height=38 * len(data))


def best_curve(best: dict[int, float], unit: str, color: str, zero: bool):
    data = pd.DataFrame({"seconds": list(best), "value": list(best.values())})
    data["label"] = data["seconds"].map(duration)
    names = " : ".join(f"datum.value == {s} ? '{duration(s)}'" for s in best) + " : ''"
    x = alt.X(
        "seconds:Q",
        title="지속 시간",
        scale=alt.Scale(type="log", nice=False),
        axis=alt.Axis(values=list(best), labelExpr=names, grid=False, labelOverlap=True),
    )
    return (
        alt.Chart(data)
        .mark_line(color=color, strokeWidth=2, point=alt.OverlayMarkDef(color=color, size=60))
        .encode(
            x=x,
            y=alt.Y("value:Q", title=unit, scale=alt.Scale(zero=zero)),
            tooltip=[
                alt.Tooltip("label:N", title="지속 시간"),
                alt.Tooltip("value:Q", title=unit, format=".0f"),
            ],
        )
        .properties(height=240)
    )


def duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds}초"
    if seconds < 3600:
        return f"{seconds // 60}분"
    hours = f"{seconds // 3600}시간"
    return hours if seconds % 3600 == 0 else f"{hours} {seconds % 3600 // 60}분"


def _axis(data: pd.DataFrame, by_distance: bool) -> pd.DataFrame:
    data["x"] = data["distance"] / 1000 if by_distance else data["elapsed_s"] / 60
    data["clock"] = data["elapsed_s"].map(clock)
    return data


def _x(track: pd.DataFrame, by_distance: bool):
    end = track["distance"].iloc[-1] / 1000 if by_distance else track["elapsed_s"].iloc[-1] / 60
    return alt.X(
        "x:Q",
        title="거리 (km)" if by_distance else "경과 시간 (분)",
        scale=alt.Scale(domain=[0, max(end, 0.1)], nice=False),
        axis=alt.Axis(grid=False),
    )


def _hover(data: pd.DataFrame, x, y, color: str, values: list[tuple[str, str, int]]):
    nearest = _nearest("x")
    return (
        alt.Chart(data.dropna(subset="value"))
        .mark_circle(color=color, size=70)
        .encode(
            x=x,
            y=y,
            opacity=alt.condition(nearest, alt.value(1), alt.value(0)),
            tooltip=[
                alt.Tooltip("clock:N", title="경과 시간"),
                *(alt.Tooltip(f"{c}:Q", title=t, format=f".{d}f") for t, c, d in values),
            ],
        )
        .add_params(nearest)
    )


def route_data(track: pd.DataFrame) -> pd.DataFrame:
    data = route_points(track)
    data["pace"], data["pace_label"] = _minutes(data["speed"]), data["speed"].map(pace)
    data["speed"] *= 3.6
    data["km"] = data["distance"] / 1000
    data["clock"] = data["elapsed_s"].map(clock)
    return data


def route_map(data: pd.DataFrame, stops: pd.DataFrame, metric: str, theme: str, names: list[str]):
    """외부 지도 타일 없이 GPS 점만으로 그린 경로."""
    column, unit = ROUTE_METRICS[metric]
    points = data.dropna(subset=["latitude", "longitude"]).copy()
    points["next_latitude"] = points["latitude"].shift(-1)
    points["next_longitude"] = points["longitude"].shift(-1)
    low, high = points[column].quantile([0.02, 0.98])  # 순간적으로 튀는 값에 색이 쏠리지 않게
    legend = {"format": ".0f"}
    if metric == "페이스":
        low, high = high, low  # 빠를수록 진하게
        legend = {"labelExpr": PACE_LABEL}

    segment = {
        "longitude": "longitude:Q",
        "latitude": "latitude:Q",
        "longitude2": "next_longitude:Q",
        "latitude2": "next_latitude:Q",
    }
    lines = alt.Chart(points.iloc[:-1])
    base = lines.mark_rule(color=GRAY, strokeWidth=2, strokeCap="round").encode(**segment)
    colored = (
        lines.transform_filter(alt.datum[column] != None)  # noqa: E711 (Vega 식)
        .mark_rule(strokeWidth=5, strokeCap="round")
        .encode(
            **segment,
            color=alt.Color(
                f"{column}:Q",
                title=f"{metric} ({unit})",
                scale=alt.Scale(domain=[low, high], range=RAMPS[theme], clamp=True),
                legend=alt.Legend(orient="top", gradientLength=200, **legend),
            ),
        )
    )
    nearest = _nearest("km")
    hover = (
        alt.Chart(points)
        .mark_circle(color=ORANGE, size=130)
        .encode(
            longitude="longitude:Q",
            latitude="latitude:Q",
            opacity=alt.condition(nearest, alt.value(1), alt.value(0)),
            tooltip=_route_tooltip(points, names),
        )
        .add_params(nearest)
    )
    return (
        alt.layer(base, colored, _stop_marks(stops), hover)
        .project("mercator")
        .properties(height=460)
    )


def _stop_data(stops: pd.DataFrame) -> pd.DataFrame:
    return stops.assign(clock=stops["elapsed_s"].map(clock), minutes=stops["duration"] / 60)


_STOP_TOOLTIP = [
    alt.Tooltip("minutes:Q", title="정차 (분)", format=".1f"),
    alt.Tooltip("clock:N", title="경과 시간"),
]


def _stop_marks(stops: pd.DataFrame):
    return (
        alt.Chart(_stop_data(stops).dropna(subset=["latitude", "longitude"]))
        .mark_point(color=RED, size=130, strokeWidth=2.5, filled=False)
        .encode(longitude="longitude:Q", latitude="latitude:Q", tooltip=_STOP_TOOLTIP)
    )


def _stop_rules(stops: pd.DataFrame, by_distance: bool):
    return (
        alt.Chart(_axis(_stop_data(stops), by_distance))
        .mark_rule(color=RED, strokeWidth=1.5, strokeDash=[4, 3])
        .encode(x="x:Q", tooltip=_STOP_TOOLTIP)
    )


def _route_tooltip(points: pd.DataFrame, names: list[str]) -> list:
    tooltip = [alt.Tooltip("clock:N", title="경과 시간")]
    if points["km"].notna().any():
        tooltip.append(alt.Tooltip("km:Q", title="거리 (km)", format=".1f"))
    for name in names:
        column, unit = ROUTE_METRICS[name]
        if name == "페이스":
            tooltip.append(alt.Tooltip("pace_label:N", title=f"{name} ({unit})"))
        else:
            tooltip.append(alt.Tooltip(f"{column}:Q", title=f"{name} ({unit})", format=".0f"))
    return tooltip


def _nearest(field: str):
    return alt.selection_point(
        on="pointerover", clear="pointerout", nearest=True, fields=[field], empty=False
    )
