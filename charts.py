"""Altair 그래프. 계산은 ride/에서 끝난 값을 받는다."""

import altair as alt
import pandas as pd

from ride.series import chart_series, route_points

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
}


def clock(seconds: float) -> str:
    total = round(seconds)
    return f"{total // 3600}:{total % 3600 // 60:02d}:{total % 60:02d}"


def sensor_chart(records: pd.DataFrame, column: str, name: str, unit: str, color: str):
    data = chart_series(records, column)
    data["minutes"] = data["elapsed_s"] / 60
    data["clock"] = data["elapsed_s"].map(clock)
    x = alt.X(
        "minutes:Q",
        title="경과 시간 (분)",
        scale=alt.Scale(domain=[0, max(records["elapsed_s"].iloc[-1] / 60, 1)], nice=False),
        axis=alt.Axis(grid=False),
    )
    # 심박은 0부터 그리면 변화가 눌려 보인다.
    y = alt.Y("value:Q", title=unit, scale=alt.Scale(zero=column != "heart_rate"))
    nearest = _nearest("minutes")
    line = alt.Chart(data).mark_line(color=color, strokeWidth=1.5).encode(x=x, y=y)
    hover = (
        alt.Chart(data.dropna(subset="value"))
        .mark_circle(color=color, size=70)
        .encode(
            x=x,
            y=y,
            opacity=alt.condition(nearest, alt.value(1), alt.value(0)),
            tooltip=[
                alt.Tooltip("clock:N", title="경과 시간"),
                alt.Tooltip("value:Q", title=f"{name} ({unit})", format=".0f"),
            ],
        )
        .add_params(nearest)
    )
    return (line + hover).properties(height=220)


def route_data(track: pd.DataFrame) -> pd.DataFrame:
    data = route_points(track)
    data["speed"] *= 3.6
    data["km"] = data["distance"] / 1000
    data["clock"] = data["elapsed_s"].map(clock)
    return data


def route_map(data: pd.DataFrame, stops: pd.DataFrame, metric: str, theme: str):
    """외부 지도 타일 없이 GPS 점만으로 그린 경로."""
    column, unit = ROUTE_METRICS[metric]
    points = data.dropna(subset=["latitude", "longitude"]).copy()
    points["next_latitude"] = points["latitude"].shift(-1)
    points["next_longitude"] = points["longitude"].shift(-1)
    low, high = points[column].quantile([0.02, 0.98])  # 순간적으로 튀는 값에 색이 쏠리지 않게

    segment = {
        "longitude": "longitude:Q",
        "latitude": "latitude:Q",
        "longitude2": "next_longitude:Q",
        "latitude2": "next_latitude:Q",
    }
    lines = alt.Chart(points.iloc[:-1])
    base = lines.mark_rule(color="#8a8a8a", strokeWidth=2, strokeCap="round").encode(**segment)
    colored = (
        lines.transform_filter(alt.datum[column] != None)  # noqa: E711 (Vega 식)
        .mark_rule(strokeWidth=5, strokeCap="round")
        .encode(
            **segment,
            color=alt.Color(
                f"{column}:Q",
                title=f"{metric} ({unit})",
                scale=alt.Scale(domain=[low, high], range=RAMPS[theme], clamp=True),
                legend=alt.Legend(orient="top", gradientLength=200, format=".0f"),
            ),
        )
    )
    nearest = _nearest("km")
    hover = (
        alt.Chart(points)
        .mark_circle(color="#f47230", size=130)
        .encode(
            longitude="longitude:Q",
            latitude="latitude:Q",
            opacity=alt.condition(nearest, alt.value(1), alt.value(0)),
            tooltip=_route_tooltip(points),
        )
        .add_params(nearest)
    )
    return (
        alt.layer(base, colored, _stop_marks(stops, on_map=True), hover)
        .project("mercator")
        .properties(height=460)
    )


def elevation_profile(data: pd.DataFrame, stops: pd.DataFrame):
    points = data.dropna(subset=["altitude", "km"])
    x = alt.X(
        "km:Q",
        title="거리 (km)",
        scale=alt.Scale(domain=[0, max(points["km"].max(), 0.1)], nice=False),
        axis=alt.Axis(grid=False),
    )
    bottom = points["altitude"].min()
    y = alt.Y("altitude:Q", title="고도 (m)", scale=alt.Scale(zero=False, domainMin=bottom))
    area = (
        alt.Chart(points)
        .mark_area(color="#257de0", opacity=0.25, line={"color": "#257de0", "strokeWidth": 1.5})
        .encode(x=x, y=y, y2=alt.datum(bottom))
    )
    nearest = _nearest("km")
    hover = (
        alt.Chart(points)
        .mark_circle(color="#f47230", size=90)
        .encode(
            x=x,
            y=y,
            opacity=alt.condition(nearest, alt.value(1), alt.value(0)),
            tooltip=_route_tooltip(points),
        )
        .add_params(nearest)
    )
    return alt.layer(area, _stop_marks(stops, on_map=False), hover).properties(height=220)


def _stop_marks(stops: pd.DataFrame, on_map: bool):
    data = stops.assign(
        km=stops["distance"] / 1000,
        clock=stops["elapsed_s"].map(clock),
        minutes=stops["duration"] / 60,
    )
    tooltip = [
        alt.Tooltip("minutes:Q", title="정차 (분)", format=".1f"),
        alt.Tooltip("clock:N", title="경과 시간"),
    ]
    if on_map:
        return (
            alt.Chart(data.dropna(subset=["latitude", "longitude"]))
            .mark_point(color="#ec4647", size=130, strokeWidth=2.5, filled=False)
            .encode(longitude="longitude:Q", latitude="latitude:Q", tooltip=tooltip)
        )
    return (
        alt.Chart(data)
        .mark_rule(color="#ec4647", strokeWidth=1.5, strokeDash=[4, 3])
        .encode(x="km:Q", tooltip=tooltip)
    )


def _route_tooltip(points: pd.DataFrame) -> list:
    tooltip = [alt.Tooltip("clock:N", title="경과 시간")]
    if points["km"].notna().any():
        tooltip.append(alt.Tooltip("km:Q", title="거리 (km)", format=".1f"))
    for name, (column, unit) in ROUTE_METRICS.items():
        if points[column].notna().any():
            tooltip.append(alt.Tooltip(f"{column}:Q", title=f"{name} ({unit})", format=".0f"))
    return tooltip


def _nearest(field: str):
    return alt.selection_point(
        on="pointerover", clear="pointerout", nearest=True, fields=[field], empty=False
    )
