import pandas as pd
import streamlit as st

import charts
from ride.climbs import course, find_climbs
from ride.assessment import FAIR, GOOD, POOR, assess, highlights
from ride.gears import (
    CASSETTES,
    LOW_CADENCE,
    TIRE_WIDTHS,
    assign_gears,
    diagnose,
    gear_usage,
    parse_teeth,
    wheel_circumference,
)
from ride.intensity import (
    HEART_RATE_ZONES,
    POWER_ZONES,
    best_averages,
    intensity,
    per_second,
    zones,
)
from ride.pacing import climb_pacing, decoupling, ftp_too_low, halves
from ride.pedaling import balance, style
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


def show_pacing(parts: list[dict] | None, drift: float | None) -> None:
    st.subheader("전반과 후반")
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


def ask_bike() -> tuple[dict | None, float]:
    """기어 입력값과 크랭크 길이 (m). 톱니 수나 타이어를 잘못 적었으면 기어 입력값은 None."""
    ring_box, cog_box, new_box, wheel_box, crank_box = st.columns(5)
    rings = parse_teeth(ring_box.text_input("체인링", "50-34"))
    choice = cog_box.selectbox(
        "스프라켓", list(CASSETTES), index=list(CASSETTES).index("11-30 (11단)"),
        accept_new_options=True, help="목록에 없으면 톱니 수를 모두 적어주세요. 예: 11-12-13-14-16-18-20-22-25-28-32",
    )
    cogs = CASSETTES.get(choice) or parse_teeth(choice or "")
    new_cog = new_box.number_input(
        "바꿔 볼 가장 큰 스프라켓 (T)", min_value=20, max_value=60, value=34,
        help="지금 것보다 크면, 바꿨을 때 오르막 케이던스가 얼마나 오르는지 계산합니다.",
    )
    tires = [f"700×{width}c" for width in TIRE_WIDTHS]
    wheel = wheel_circumference(wheel_box.selectbox(
        "타이어", tires, index=tires.index("700×28c"), accept_new_options=True,
        help="목록에 없으면 바퀴 둘레를 mm로 적어주세요. 예: 2143",
    ) or "")
    crank = crank_box.number_input(
        "크랭크 길이 (mm)", min_value=140.0, max_value=190.0, value=170.0, step=2.5, format="%.1f",
        help="크랭크 암에 적혀 있습니다. 페달을 민 힘을 계산할 때 씁니다.",
    ) / 1000
    if not rings or len(cogs) < 5:
        st.warning("체인링과 스프라켓의 톱니 수를 확인해 주세요. 스프라켓은 11-12-13처럼 모두 적어야 합니다.")
        return None, crank
    if wheel is None:
        st.warning("타이어를 700×30c처럼 적거나 바퀴 둘레를 2143처럼 mm로 적어주세요.")
        return None, crank
    return {
        "rings": rings, "cogs": cogs, "circumference": wheel,
        "new_cog": new_cog if new_cog > max(cogs) else None,
    }, crank


LEVEL_ICONS = {GOOD: "🟢", FAIR: "🟡", POOR: "🔴"}


def show_assessment(verdicts: list, ftp_low: bool) -> None:
    st.subheader("총평")
    if ftp_low:
        st.warning(
            "1시간 넘게 입력한 FTP보다 높은 강도로 탔거나 20분 최대 파워가 FTP를 넘었습니다. "
            "FTP가 실제보다 낮아 보여, FTP가 필요한 평가는 뺐습니다. 위에서 FTP를 고치면 다시 평가합니다."
        )
    for column, verdict in zip(st.columns(len(verdicts)), verdicts):
        with column.container(border=True):
            st.markdown(f"**{verdict.area}**  \n{LEVEL_ICONS.get(verdict.level, '⚪')} {verdict.level}")
            st.caption(verdict.reason)
    good, fixes = highlights(verdicts)
    if good:
        st.markdown(f"**잘한 점**\n- {good.area}: {good.reason}")
    if fixes:
        st.markdown("**다음에 바꿔볼 점**\n" + "\n".join(f"- {v.area}: {v.advice}" for v in fixes))
    st.caption("AI 없이 정해진 수치 기준으로 평가합니다. 기록이 없거나 추정이 약한 항목은 판단하지 않습니다.")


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


def show_gears(track: pd.DataFrame, climbs: list[dict], bike: dict | None, gear: dict | None) -> None:
    st.subheader("기어 진단")
    if not climbs:
        st.info("업힐이 없어 기어를 진단하지 않습니다.")
        return
    if bike is None:
        st.info("위에서 체인링과 스프라켓을 입력하면 진단합니다.")
        return
    if gear is None:
        st.info("케이던스와 속도 기록이 모두 있어야 기어를 추정할 수 있습니다.")
        return
    lowest, new_cog = gear["lowest"], bike["new_cog"]
    if gear["input_wrong"]:
        st.warning("입력한 기어로는 나올 수 없는 가벼운 기어비가 많습니다. 입력값을 확인하기 전에는 아래 진단을 믿기 어렵습니다.")
    elif not gear["lowest_used"]:
        st.info(f"{lowest[0]}×{lowest[1]}을 쓴 기록이 없습니다. 실제로 달린 스프라켓이 맞는지 확인해 주세요.")

    gears = assign_gears(track, bike["rings"], bike["cogs"], bike["circumference"])
    meanings = {"유지": "케이던스 유지", "부족": "기어 부족", "남음": "가벼운 기어 남음"}
    rows, uphill = [], pd.Series(False, index=track.index)
    for number, (climb, found) in enumerate(zip(climbs, gear["climbs"]), 1):
        part = slice(climb["first"], climb["last"] + 1)
        uphill.iloc[part] = True
        if found is None:
            continue
        usage = gear_usage(track.iloc[part], gears.iloc[part])
        main = max(usage, key=lambda row: row["share"], default=None)
        row = {
            "": number,
            "평균 경사 (%)": text(climb["grade"], "", 1),
            "진단": "입력 확인" if gear["input_wrong"] else meanings[found["verdict"]],
            "많이 쓴 기어": "–" if main is None else f"{main['gear'][0]}×{main['gear'][1]}",
            f"{LOW_CADENCE}rpm 미만": f"{found['low_share']:.0%}",
            "그때 케이던스": text(found["low_cadence"]),
            "추천 기어": "–", "추천 기어로": "–",
        }
        if found["verdict"] == "남음" and not gear["input_wrong"]:
            row["추천 기어"] = f"{found['advised'][0]}×{found['advised'][1]}"
            row["추천 기어로"] = f"{found['cadence_advised']:.0f}rpm"
        if new_cog:
            short = found["verdict"] == "부족" and not gear["input_wrong"]
            row[f"{new_cog}T로 바꾸면"] = f"{found['cadence_new']:.0f}rpm" if short else "–"
        rows.append(row)
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height="content")
    st.caption(
        f"오르막에서 페달을 돌린 시간 중 {LOW_CADENCE}rpm 미만이 20%를 넘으면 진단합니다. 그 시간의 절반 이상을 이미 "
        "가장 가벼운 기어로 탔으면 기어 부족, 아니면 가벼운 기어가 남은 것입니다. "
        "추천 기어는 같은 속도에서 75rpm에 가장 가까워지는 기어입니다(작은 체인링 기준). 오른쪽 열은 그 기어로 바꿨을 때의 케이던스입니다."
    )

    usage = gear_usage(track[uphill], gears[uphill])
    if usage:
        bars = [
            {**row, "name": f"{row['gear'][0]}×{row['gear'][1]}", "range": f"({row['ratio']:.2f})"}
            for row in usage if row["share"] >= 0.01
        ]
        st.altair_chart(charts.zone_chart(bars, charts.GREEN), width="stretch")
    st.caption(
        "업힐에서 쓴 기어를 속도와 케이던스로 추정한 값입니다. 50×19와 34×13처럼 기어비가 비슷한 조합은 서로 섞일 수 있습니다. "
        "1% 미만으로 쓴 기어는 뺐습니다."
    )


def show_pedaling(found: dict | None, sides: dict | None, crank: float) -> None:
    st.subheader("페달링 스타일")
    if found is None:
        st.info("파워와 케이던스 기록이 모두 10분 이상 있어야 페달링을 분석합니다.")
        return
    tiles = [
        ("평균 토크 (Nm)", text(found["torque"])),
        ("페달을 민 힘 (kg)", text(found["torque"] / crank / 9.81, "", 1)),
        ("무겁게 밟은 시간", f"{found['heavy']:.0%}"),
        ("가볍게 돌린 시간", f"{found['light']:.0%}"),
        ("페달을 멈춘 시간", f"{found['coasting']:.0%}"),
    ]
    if sides:
        tiles.append(("좌우 균형 (%)", f"{100 - sides['right']:.0f} : {sides['right']:.0f}"))
    with st.container(horizontal=True):
        for label, value in tiles:
            st.metric(label, value, border=True, width=175)
    st.altair_chart(
        charts.zone_chart(
            [
                {**band, "name": f"{band['low']}–{band['high'] - 1}rpm" if band["high"] < 1000 else f"{band['low']}rpm 이상",
                 "range": "" if band["torque"] is None else f"({band['torque']:.0f}Nm)"}
                for band in found["bands"][::-1]
            ],
            charts.GREEN,
        ),
        width="stretch",
    )
    st.caption(
        "페달을 민 힘은 토크를 크랭크 길이로 나눈 값으로, 한 바퀴 동안 두 발이 크랭크를 돌리는 방향으로 준 힘의 평균입니다. "
        "실제로 페달을 가장 세게 누르는 순간의 힘은 이보다 큽니다. 괄호 안은 그 케이던스에서의 평균 토크입니다. 무겁게 밟은 시간은 70rpm 미만이면서 "
        "FTP의 75%를 70rpm으로 낼 때보다 토크가 큰 시간이고, 가볍게 돌린 시간은 85rpm 이상입니다. "
        "FTP를 믿기 어려우면 평균 파워를 기준으로 합니다."
    )
    change = found["change"]
    if change is None:
        st.write("전반과 후반에 비슷한 경사를 탄 시간이 부족해 후반 변화를 비교하지 않았습니다.")
    else:
        st.write(
            f"비슷한 경사끼리 비교하면 후반에 케이던스는 {change['cadence']:+.0f}rpm, "
            f"토크는 {change['torque']:+.0f}Nm, 파워는 {change['power']:+.0f}W 달라졌습니다."
        )
    if sides:
        st.write(f"오른발 비중은 전반 {sides['first']:.1f}%, 후반 {sides['second']:.1f}%입니다.")


def show_climb_pacing(pacing: dict | None, ftp: float | None) -> None:
    st.subheader("오르막 페이싱")
    if pacing is None:
        st.info("파워가 기록된 업힐이 있어야 오르막 페이싱을 분석합니다.")
        return
    rows = [
        {
            "": c["number"],
            "시점": "후반" if c["late"] else "전반",
            "시간": charts.clock(c["seconds"]),
            "파워 (W)": text(c["power"]),
            "FTP 대비": "–" if c["intensity"] is None else f"{c['intensity']:.0%}",
            "권장 상한": "–" if ftp is None else f"{c['limit']:.0%}",
            "강도": "–" if c["intensity"] is None else "넘음" if c["over"] else "안쪽",
            "오르막 안 변화": "–" if c["fade"] is None else f"{c['fade']:+.0f}%",
        }
        for c in pacing["climbs"]
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height="content")
    if pacing["drop"] is not None:
        st.write(f"오르막 평균 파워는 전반 {pacing['early']:.0f}W, 후반 {pacing['late']:.0f}W입니다.")
    st.caption(
        "권장 상한은 이 앱이 정한 기준으로, 5분 미만은 FTP의 110%, 20분 미만은 100%, 그보다 길면 95%입니다. "
        "오르막 안 변화는 한 오르막의 앞 절반과 뒤 절반의 파워 차이입니다."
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
        bike, crank = ask_bike()
        ftp_low = bool(ftp) and ftp_too_low(track, ftp)
        trusted_ftp = None if ftp_low else ftp
        parts = halves(track)
        drift = decoupling(parts) if parts else None
        gear = diagnose(track, climbs, **bike) if bike else None
        pedaling, sides = style(track, trusted_ftp), balance(track)
        pacing = climb_pacing(track, climbs, trusted_ftp)
        new_cog = bike["new_cog"] if bike else None
        show_assessment(assess(gear, pedaling, sides, pacing, parts, drift, ftp_low, new_cog), ftp_low)
        show_climbs(track, climbs, weight)
        show_gears(track, climbs, bike, gear)
        show_pedaling(pedaling, sides, crank)
        show_climb_pacing(pacing, trusted_ftp)
        show_pacing(parts, drift)
        show_course(track, climbs, long_stops)
