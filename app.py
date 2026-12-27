import pandas as pd
import streamlit as st

import charts
from ride.intensity import (
    HEART_RATE_ZONES,
    POWER_ZONES,
    best_averages,
    intensity,
    per_second,
    zones,
)
from ride.parser import FitFileError, Ride, parse_fit
from ride.summary import laps, stops, summarize, value_range
from ride.track import build_track


@st.cache_data(max_entries=1, show_spinner="파일을 읽는 중입니다…")
def load_ride(data: bytes) -> tuple[Ride, pd.DataFrame]:
    ride = parse_fit(data)
    return ride, build_track(ride.records)


def text(value: float | None, unit: str = "", digits: int = 0, scale: float = 1) -> str:
    return "–" if value is None else f"{value * scale:,.{digits}f}{unit}"


def has(track: pd.DataFrame, column: str) -> bool:
    return bool(track[column].notna().any())


def ask_rider(ride: Ride, track: pd.DataFrame) -> tuple[int | None, float | None, int | None]:
    """FTP, 체중, 최대 심박. 기기에 저장된 값이 있으면 미리 채운다."""
    saved = ride.settings
    highest = value_range(track, "heart_rate")["max"]
    max_hr = saved.get("max_heart_rate") or highest
    ftp_box, weight_box, hr_box = st.columns(3)
    ftp = ftp_box.number_input(
        "FTP (W)", min_value=1, step=5, value=int(saved["ftp"]) if "ftp" in saved else None,
        placeholder="입력해 주세요",
    )
    weight = weight_box.number_input(
        "체중 (kg)", min_value=1.0, step=0.5, format="%.1f",
        value=float(saved["weight"]) if "weight" in saved else None, placeholder="입력해 주세요",
    )
    max_heart_rate = hr_box.number_input(
        "최대 심박 (bpm)", min_value=1, step=1, value=int(max_hr) if max_hr else None,
        placeholder="입력해 주세요",
    )
    notes = []
    if "ftp" in saved:
        notes.append("FTP는 기기에 저장된 값으로 채웠습니다. 실제와 다르면 바꿔주세요.")
    if max_hr and "max_heart_rate" not in saved:
        notes.append("최대 심박은 이 라이딩의 최고값으로 채웠습니다.")
    if notes:
        st.caption(" ".join(notes))
    return ftp, weight, max_heart_rate


def show_tiles(summary: dict, power: dict) -> None:
    tiles = [
        ("거리 (km)", text(summary["distance"], "", 2, 0.001)),
        ("이동 시간", charts.clock(summary["moving_time"])),
        ("총 시간", charts.clock(summary["elapsed_time"])),
        ("평균 속도 (km/h)", text(summary["avg_speed"], "", 1, 3.6)),
        ("획득고도 (m)", text(summary["ascent"])),
        ("열량 (kcal)", text(summary["calories"])),
        ("평균 파워 (W)", text(summary["avg_power"])),
        ("NP (W)", text(power["np"])),
        ("평균 W/kg", text(power["avg_wkg"], "", 2)),
        ("IF", text(power["if"], "", 2)),
        ("TSS", text(power["tss"])),
        ("변동성 지수 (VI)", text(power["vi"], "", 2)),
        ("평균 심박 (bpm)", text(summary["avg_heart_rate"])),
        ("효율성 계수 (EF)", text(power["ef"], "", 2)),
        ("일 (kJ)", text(power["work"])),
    ]
    with st.container(horizontal=True, gap="small"):
        for label, value in tiles:
            st.metric(label, value, border=True, width=155)


def show_ranges(track: pd.DataFrame) -> None:
    rows = []
    for name, column, digits, scale, skip_zero in (
        ("속도 (km/h)", "speed", 1, 3.6, False),
        ("심박 (bpm)", "heart_rate", 0, 1, False),
        ("파워 (W)", "power", 0, 1, False),
        ("케이던스 (rpm)", "cadence", 0, 1, True),
    ):
        found = value_range(track, column, skip_zero)
        rows.append(
            {
                "": name,
                "최소": text(found["min"], "", digits, scale),
                "평균": text(found["avg"], "", digits, scale),
                "최대": text(found["max"], "", digits, scale),
            }
        )
    st.subheader("분석")
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("평균은 정차를 뺀 이동 시간 기준입니다. 케이던스는 페달을 돌린 시간만 계산합니다.")


def show_best_power(track: pd.DataFrame, weight: float | None) -> None:
    best = best_averages(per_second(track, "power"), [5, 60, 300, 1200])
    if not best:
        return
    st.subheader("최대 평균 파워")
    rows = [
        {
            "시간": charts.duration(seconds),
            "파워 (W)": text(watts),
            "W/kg": text(watts / weight if weight else None, "", 2),
        }
        for seconds, watts in best.items()
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def show_route(track: pd.DataFrame, long_stops: pd.DataFrame) -> None:
    st.subheader("경로")
    data = charts.route_data(track)
    located = data.dropna(subset=["latitude", "longitude"])
    metrics = [n for n, (c, _) in charts.ROUTE_METRICS.items() if located[c].notna().any()]
    if len(located[["latitude", "longitude"]].drop_duplicates()) < 2 or not metrics:
        st.info("이 파일에는 GPS 기록이 없어 경로를 그릴 수 없습니다.")
        return
    metric = st.radio("경로 색상", metrics, horizontal=True)
    theme = "light" if st.context.theme.type == "light" else "dark"
    st.altair_chart(charts.route_map(data, long_stops, metric, theme), width="stretch")
    if not long_stops.empty:
        st.caption("빨간 원은 1분 30초 이상 멈춘 곳입니다.")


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


def show_graphs(track: pd.DataFrame, summary: dict, long_stops: pd.DataFrame) -> None:
    by_distance = False
    if summary["distance"]:
        by_distance = st.radio("가로축", ["거리", "시간"], horizontal=True) == "거리"

    def section(name: str, columns: list[str], note: str, chart) -> None:
        st.subheader(name)
        if any(has(track, column) for column in columns):
            st.caption(note)
            st.altair_chart(chart(), width="stretch")
        else:
            st.info(f"이 파일에는 {name} 기록이 없습니다.")

    def metric(name, column, unit, color, *, show, scale=1.0, zero=True, digits=0, skip_zero=False,
               extra="", marks=None):
        found = value_range(track, column, skip_zero)
        labels = {"min": "최소", "avg": "평균", "max": "최대"}
        note = " · ".join(f"{labels[k]} {text(found[k], '', digits, scale)}" for k in show) + extra
        average = found["avg"] * scale if "avg" in show and found["avg"] is not None else None
        section(name, [column], note, lambda: charts.metric_chart(
            track, column, name, unit, color, by_distance, scale, zero, average, digits, marks
        ))

    metric("속도", "speed", "km/h", charts.GREEN, show=("avg", "max"), scale=3.6, digits=1)
    metric("심박", "heart_rate", "bpm", charts.RED, show=("avg", "max"), zero=False)
    metric("파워", "power", "W", charts.ORANGE, show=("avg", "max"))

    pedaling = track.assign(right_balance=track["right_balance"].where(track["power"] > 0))
    right = value_range(pedaling, "right_balance")["avg"]
    left = None if right is None else 100 - right
    section(
        "좌우 균형", ["right_balance"], f"왼쪽 {text(left, '%')} · 오른쪽 {text(right, '%')}",
        lambda: charts.balance_chart(track, by_distance),
    )
    smooth = [
        text(value_range(track, column, skip_zero=True)["avg"], "%", 1)
        for column in ("left_smoothness", "right_smoothness")
    ]
    section(
        "페달 부드러움", ["left_smoothness", "right_smoothness"],
        f"왼쪽 {smooth[0]} · 오른쪽 {smooth[1]}",
        lambda: charts.smoothness_chart(track, by_distance),
    )

    metric("케이던스", "cadence", "rpm", "#d9508a", show=("avg", "max"), skip_zero=True)
    metric(
        "고도", "altitude", "m", charts.BLUE, show=("min", "max"), zero=False, marks=long_stops,
        extra=f" · 상승 {text(summary['ascent'])} · 하강 {text(summary['descent'])}"
        + ("" if long_stops.empty else " · 빨간 점선은 1분 30초 이상 정차"),
    )
    metric("경사도", "grade", "%", charts.BLUE, show=("min", "max"), digits=1)
    metric("온도", "temperature", "°C", charts.ORANGE, show=("min", "avg", "max"), zero=False)


def show_zones(track: pd.DataFrame, ftp: int | None, max_heart_rate: int | None) -> None:
    for name, column, reference, needed, table, unit, color in (
        ("심박", "heart_rate", max_heart_rate, "최대 심박", HEART_RATE_ZONES, "bpm", charts.RED),
        ("파워", "power", ftp, "FTP", POWER_ZONES, "W", charts.ORANGE),
    ):
        st.subheader(f"{name} 존 ({unit})")
        values = per_second(track, column)
        if not len(values):
            st.info(f"이 파일에는 {name} 기록이 없습니다.")
            continue
        if reference:
            st.altair_chart(charts.zone_chart(zones(values, reference, table), color), width="stretch")
        else:
            st.info(f"위에 {needed}을(를) 입력하면 존을 계산합니다.")
        best = best_averages(values)
        if len(best) > 1:
            st.subheader(f"최대 평균 {name} ({unit})")
            st.altair_chart(
                charts.best_curve(best, unit, color, zero=column == "power"), width="stretch"
            )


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

ftp, weight, max_heart_rate = ask_rider(ride, track)
summary = summarize(track, ride.device_totals)
long_stops = stops(track)

summary_tab, graph_tab, zone_tab = st.tabs(["요약", "그래프", "존"])
with summary_tab:
    show_tiles(summary, intensity(track, ftp, weight))
    show_route(track, long_stops)
    show_ranges(track)
    show_laps(track)
    show_best_power(track, weight)
with graph_tab:
    show_graphs(track, summary, long_stops)
with zone_tab:
    show_zones(track, ftp, max_heart_rate)
