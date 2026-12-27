import pandas as pd
import streamlit as st

import charts
from ride.climbs import course, find_climbs
from ride.gears import CASSETTES, assign_gears, gear_usage, parse_teeth
from ride.intensity import (
    HEART_RATE_ZONES,
    POWER_ZONES,
    best_averages,
    intensity,
    per_second,
    zones,
)
from ride.pacing import decoupling, halves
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


def show_pacing(track: pd.DataFrame) -> None:
    st.subheader("전반과 후반")
    parts = halves(track)
    if parts is None:
        st.info("이동 시간이 20분보다 짧아 전반과 후반을 비교하지 않습니다.")
        return
    before, after = parts
    rows = []
    for name, key, digits, scale in (
        ("평균 파워 (W)", "avg_power", 0, 1),
        ("NP (W)", "np", 0, 1),
        ("평균 심박 (bpm)", "avg_heart_rate", 0, 1),
        ("파워 ÷ 심박 (W/bpm)", "power_per_beat", 2, 1),
        ("평균 속도 (km/h)", "avg_speed", 1, 3.6),
        ("케이던스 (rpm)", "avg_cadence", 0, 1),
        ("상승 (m)", "ascent", 0, 1),
    ):
        a, b = before[key], after[key]
        rows.append(
            {
                "": name,
                "전반": text(a, "", digits, scale),
                "후반": text(b, "", digits, scale),
                "변화": f"{(b / a - 1) * 100:+.0f}%" if a and b is not None else "–",
            }
        )
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    split = "" if before["distance"] is None else f" 나뉜 지점은 {before['end'] / 1000:.1f}km입니다."
    st.caption(f"정차를 뺀 이동 시간을 반으로 나눴습니다.{split}")

    drift = decoupling(parts)
    if drift is None:
        st.info("파워와 심박 기록이 모두 있어야 디커플링을 계산합니다.")
        return
    st.metric("파워-심박 디커플링", f"{drift:.1f}%", border=True, width=220)
    if drift > 5:
        st.write("후반에 같은 심박으로 낸 파워가 5% 넘게 줄었습니다. 초반 강도가 높았거나 지구력이 부족했을 때 나타납니다.")
    elif drift >= -5:
        st.write("같은 심박으로 낸 파워가 전반과 후반에 5% 안에서 유지됐습니다. 지구력에 맞는 페이스로 봅니다.")
    else:
        st.write("후반에 같은 심박으로 더 높은 파워를 냈습니다. 전반에 몸이 덜 풀렸거나 코스가 달랐을 수 있습니다.")
    st.caption("코스, 바람, 기온의 영향도 받으므로 비슷한 코스끼리 비교할 때 가장 정확합니다.")


def ask_gears() -> tuple[list[int], list[int], float]:
    ring_box, cog_box, wheel_box = st.columns(3)
    rings = parse_teeth(ring_box.text_input("체인링", "50-34"))
    choice = cog_box.selectbox(
        "스프라켓", list(CASSETTES), index=list(CASSETTES).index("11-30 (11단)"),
        accept_new_options=True, help="목록에 없으면 톱니 수를 모두 적어주세요. 예: 11-12-13-14-16-18-20-22-25-28-32",
    )
    cogs = CASSETTES.get(choice) or parse_teeth(choice or "")
    wheel = wheel_box.number_input(
        "바퀴 둘레 (mm)", min_value=1000, max_value=3000, value=2105, step=5, help="700×25c는 약 2105mm입니다."
    )
    return rings, cogs, wheel / 1000


def show_climbs(track: pd.DataFrame, climbs: list[dict], weight: float | None) -> None:
    st.subheader("업힐")
    if not has(track, "altitude") or not has(track, "distance"):
        st.info("고도와 거리 기록이 모두 있어야 업힐을 찾을 수 있습니다.")
        return
    if not climbs:
        st.info("평균 경사 2% 이상으로 25m 넘게 오르는 구간이 없습니다.")
        return
    st.altair_chart(
        charts.metric_chart(track, "altitude", "고도", "m", charts.BLUE, True, zero=False, climbs=climbs),
        width="stretch",
    )
    rows = [
        {
            "": number,
            "구간 (km)": f"{c['start'] / 1000:.1f} – {c['end'] / 1000:.1f}",
            "높이 (m)": text(c["height"]),
            "평균 경사 (%)": text(c["grade"], "", 1),
            "최대 경사 (%)": text(c["max_grade"], "", 1),
            "시간": charts.clock(c["moving_time"]),
            "속도 (km/h)": text(c["avg_speed"], "", 1, 3.6),
            "파워 (W)": text(c["avg_power"]),
            "W/kg": text(c["avg_power"] / weight if c["avg_power"] and weight else None, "", 2),
            "심박": text(c["avg_heart_rate"]),
            "케이던스": text(c["avg_cadence"]),
            "VAM (m/h)": text(c["vam"]),
        }
        for number, c in enumerate(climbs, 1)
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height="content")
    st.caption(
        "평균 경사 2% 이상으로 25m 넘게 오른 구간입니다. 시간은 정차를 뺐고, 최대 경사는 200m 평균입니다. "
        "VAM은 한 시간 동안 오르는 높이로 환산한 속도입니다."
    )


def show_gears(track: pd.DataFrame, climbs: list[dict]) -> None:
    st.subheader("업힐 기어")
    if not climbs:
        st.info("업힐이 없어 기어를 분석하지 않습니다.")
        return
    if not has(track, "cadence") or not has(track, "speed"):
        st.info("케이던스와 속도 기록이 모두 있어야 기어를 추정할 수 있습니다.")
        return
    rings, cogs, wheel = ask_gears()
    if not rings or len(cogs) < 5:
        st.warning("체인링과 스프라켓의 톱니 수를 확인해 주세요. 스프라켓은 11-12-13처럼 모두 적어야 합니다.")
        return
    gears = assign_gears(track, rings, cogs, wheel)
    lowest = (min(rings), max(cogs))

    def share_of_lowest(usage: list[dict]) -> float:
        return sum(row["share"] for row in usage if row["gear"] == lowest)

    rows, uphill = [], pd.Series(False, index=track.index)
    for number, climb in enumerate(climbs, 1):
        part = slice(climb["first"], climb["last"] + 1)
        uphill.iloc[part] = True
        usage = gear_usage(track.iloc[part], gears.iloc[part])
        main = max(usage, key=lambda row: row["share"], default=None)
        rows.append(
            {
                "": number,
                "평균 경사 (%)": text(climb["grade"], "", 1),
                "케이던스": text(climb["avg_cadence"]),
                "많이 쓴 기어": "–" if main is None else f"{main['gear'][0]}×{main['gear'][1]}",
                f"최저단 {lowest[0]}×{lowest[1]} 비율": f"{share_of_lowest(usage):.0%}" if usage else "–",
            }
        )
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height="content")

    usage = gear_usage(track[uphill], gears[uphill])
    if usage:
        bars = [
            {**row, "name": f"{row['gear'][0]}×{row['gear'][1]}", "range": f"({row['ratio']:.2f})"}
            for row in usage if row["share"] >= 0.01
        ]
        st.altair_chart(charts.zone_chart(bars, charts.GREEN), width="stretch")
    st.caption(
        "속도와 케이던스로 추정한 값입니다. 50×19와 34×13처럼 기어비가 비슷한 조합은 서로 섞일 수 있습니다. "
        "업힐 전체에서 1% 미만으로 쓴 기어는 뺐습니다."
    )


def show_course(track: pd.DataFrame, climbs: list[dict], long_stops: pd.DataFrame) -> None:
    parts = course(track, climbs, long_stops)
    if not parts:
        return
    st.subheader("코스를 따라서")
    rows = []
    number = 0
    for part in parts:
        kind = part["kind"]
        if kind == "오르막":
            number += 1
            kind = f"오르막 {number}"
        stopped = part["kind"] == "정차"
        height = part.get("height")
        rows.append(
            {
                "구간": kind,
                "위치 (km)": f"{part['start'] / 1000:.1f}"
                + ("" if stopped else f" – {part['end'] / 1000:.1f}"),
                "시간": charts.clock(part["elapsed_time"] if stopped else part["moving_time"]),
                "높이 (m)": "–" if height is None else f"{height:+.0f}",
                "속도 (km/h)": text(part.get("avg_speed"), "", 1, 3.6),
                "파워 (W)": text(part.get("avg_power")),
                "심박": text(part.get("avg_heart_rate")),
                "케이던스": text(part.get("avg_cadence")),
            }
        )
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height="content")
    st.caption("내리막은 40m 이상 내려간 구간, 정차는 1분 30초 이상 멈춘 곳만 적습니다.")


st.set_page_config(page_title="라이딩 분석", page_icon="🚴", layout="wide")
st.title("라이딩 분석")
st.caption("파일은 이 브라우저 안에서만 분석하며, 저장하거나 전송하지 않습니다.")

# 파일을 올리기 전이나 오류가 났을 때도 보이도록 하단 표시를 먼저 그린다
body = st.container()
st.divider()
st.caption("© 2026 이명섭 · [GitHub](https://github.com/leemyungsub324/fit-ride-analyzer)")

with body:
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
    climbs = find_climbs(track)

    summary_tab, graph_tab, zone_tab, analysis_tab = st.tabs(["요약", "그래프", "존", "분석"])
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
    with analysis_tab:
        show_pacing(track)
        show_climbs(track, climbs, weight)
        show_gears(track, climbs)
        show_course(track, climbs, long_stops)
