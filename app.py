import pandas as pd
import streamlit as st

import charts
from ride.parser import FitFileError, Ride, parse_fit
from ride.summary import laps, stops, summarize
from ride.track import build_track

SENSORS = [
    # 열, 이름, 단위, 색
    ("power", "파워", "W", "#257de0"),
    ("heart_rate", "심박", "bpm", "#f47230"),
    ("cadence", "케이던스", "rpm", "#00a888"),
]


@st.cache_data(max_entries=1, show_spinner="파일을 읽는 중입니다…")
def load_ride(data: bytes) -> tuple[Ride, pd.DataFrame]:
    ride = parse_fit(data)
    return ride, build_track(ride.records)


def text(value: float | None, unit: str = "", digits: int = 0, scale: float = 1) -> str:
    return "–" if value is None else f"{value * scale:,.{digits}f}{unit}"


def show_summary(summary: dict) -> None:
    tiles = [
        ("거리", text(summary["distance"], " km", 2, 0.001), None),
        (
            "이동 시간",
            charts.clock(summary["moving_time"]),
            f"경과 {charts.clock(summary['elapsed_time'])}",
        ),
        ("획득고도", text(summary["ascent"], " m"), None),
        (
            "평균 속도",
            text(summary["avg_speed"], " km/h", 1, 3.6),
            f"최고 {text(summary['max_speed'], '', 1, 3.6)}",
        ),
        ("평균 파워", text(summary["avg_power"], " W"), f"최대 {text(summary['max_power'])}"),
        (
            "평균 심박",
            text(summary["avg_heart_rate"], " bpm"),
            f"최대 {text(summary['max_heart_rate'])}",
        ),
        ("평균 케이던스", text(summary["avg_cadence"], " rpm"), None),
        ("소모 열량", text(summary["calories"], " kcal"), None),
    ]
    for start in (0, 4):
        for column, (label, value, note) in zip(st.columns(4), tiles[start : start + 4]):
            column.metric(
                label,
                value,
                None if note is None or note.endswith("–") else note,
                delta_color="off",
                delta_arrow="off",
                border=True,
                height="stretch",
            )
    st.caption("평균은 정차를 뺀 이동 시간 기준입니다. 케이던스는 페달을 돌린 시간만 계산합니다.")


def show_route(track: pd.DataFrame, long_stops: pd.DataFrame) -> None:
    data = charts.route_data(track)
    has_map = data[["latitude", "longitude"]].dropna().drop_duplicates().shape[0] > 1
    has_profile = data[["altitude", "km"]].dropna().shape[0] > 1
    st.subheader("경로와 고도")
    if has_map:
        located = data.dropna(subset=["latitude", "longitude"])
        metrics = [n for n, (c, _) in charts.ROUTE_METRICS.items() if located[c].notna().any()]
        if metrics:
            metric = st.radio("경로 색상", metrics, horizontal=True)
            theme = "light" if st.context.theme.type == "light" else "dark"
            st.altair_chart(charts.route_map(data, long_stops, metric, theme), width="stretch")
    else:
        st.info("이 파일에는 GPS 기록이 없어 경로를 그릴 수 없습니다.")
    if has_profile:
        st.altair_chart(charts.elevation_profile(data, long_stops), width="stretch")
    else:
        st.info("이 파일에는 고도 기록이 없습니다.")
    if (has_map or has_profile) and not long_stops.empty:
        st.caption("빨간 표시는 1분 30초 이상 멈춘 곳입니다.")


def show_laps(track: pd.DataFrame) -> None:
    rows = [
        {
            "구간 (km)": f"{lap['start'] / 1000:.0f} – {lap['end'] / 1000:.{0 if lap['end'] % 1000 == 0 else 1}f}",
            "이동": charts.clock(lap["moving_time"]),
            "정차 포함": charts.clock(lap["elapsed_time"]),
            "평균 속도": text(lap["avg_speed"], "", 1, 3.6),
            "최고 속도": text(lap["max_speed"], "", 1, 3.6),
            "파워 (W)": text(lap["avg_power"]),
            "심박": text(lap["avg_heart_rate"]),
            "케이던스": text(lap["avg_cadence"]),
            "상승 / 하강 (m)": f"{text(lap['ascent'])} / {text(lap['descent'])}",
        }
        for lap in laps(track)
    ]
    if rows:
        st.subheader("5km 구간 기록")
        st.caption("속도는 km/h입니다. 상승은 고도 기록으로 계산해 합계가 위의 획득고도와 조금 다를 수 있습니다.")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height="content")


st.set_page_config(page_title="라이딩 분석", page_icon="🚴", layout="wide")
st.title("라이딩 분석")
st.caption("파일은 이 브라우저 안에서만 분석하며, 저장하거나 전송하지 않습니다.")

uploaded = st.file_uploader(".fit 파일을 올려주세요", type="fit")
if uploaded is None:
    st.stop()

try:
    ride, track = load_ride(uploaded.getvalue())
except FitFileError as error:
    st.error(str(error))
    st.stop()

if ride.truncated:
    st.warning("파일 뒷부분이 손상되어 읽을 수 있는 앞부분만 표시합니다.")

show_summary(summarize(track, ride.device_totals))
show_route(track, stops(track))
show_laps(track)

for column, name, unit, color in SENSORS:
    st.subheader(name)
    if ride.has(column):
        st.altair_chart(
            charts.sensor_chart(ride.records, column, name, unit, color), width="stretch"
        )
    else:
        st.info(f"이 파일에는 {name} 기록이 없습니다.")
