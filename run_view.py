"""러닝 화면. 계산은 ride/running.py에 있다."""

import pandas as pd
import streamlit as st

import charts
from ride.climbs import find_climbs
from ride.intensity import HEART_RATE_ZONES, per_second, zones
from ride.parser import Ride
from ride.running import (
    assess_run,
    average,
    best_efforts,
    climb_effort,
    pace,
    pace_zones,
    parse_pace,
    run_decoupling,
    run_halves,
    run_intensity,
    run_laps,
    running_form,
    running_track,
    threshold_too_slow,
)
from ride.summary import stops, summarize, value_range
from views import graph_tools, has, show_assessment, show_route, text

BEST_NAMES = {400: "400m", 1000: "1km", 5000: "5km", 10000: "10km", 21097.5: "하프", 42195: "풀코스"}


def show_run(ride: Ride, track: pd.DataFrame) -> None:
    run = running_track(track)
    threshold, max_heart_rate = ask_runner(ride, run)
    summary = summarize(run, ride.device_totals)
    long_stops = stops(run)
    climbs = find_climbs(run)
    parts = run_halves(run)
    drift = run_decoupling(parts)
    form = running_form(run)
    hills = climb_effort(run, climbs) if climbs else None

    summary_tab, graph_tab, zone_tab, analysis_tab = st.tabs(["요약", "그래프", "존", "분석"])
    with summary_tab:
        show_tiles(summary, form, run_intensity(run, threshold))
        show_route(run, long_stops, ["페이스", "심박", "고도", "파워"])
        show_laps(run)
        show_best(run)
    with graph_tab:
        show_graphs(run, summary, long_stops)
    with zone_tab:
        show_zones(run, threshold, max_heart_rate)
    with analysis_tab:
        st.subheader("총평")
        show_assessment(assess_run(parts, drift, form, hills))
        show_form(form)
        show_climbs(run, climbs, hills)
        show_halves(parts, drift)


def ask_runner(ride: Ride, run: pd.DataFrame) -> tuple[float | None, int | None]:
    """역치 페이스의 속도 (m/s)와 최대 심박."""
    pace_box, hr_box = st.columns(2)
    typed = pace_box.text_input(
        "역치 페이스 (분:초/km)", placeholder="예: 5:00",
        help="1시간 동안 전력으로 달릴 수 있는 페이스입니다. 10km 최고 기록이 1시간 안팎이면 그 페이스를 적으면 됩니다.",
    )
    max_hr = ride.settings.get("max_heart_rate") or value_range(run, "heart_rate")["max"]
    max_heart_rate = hr_box.number_input(
        "최대 심박 (bpm)", min_value=1, step=1, value=int(max_hr) if max_hr else None, placeholder="입력해 주세요",
    )
    if max_hr and not ride.settings.get("max_heart_rate"):
        st.caption("최대 심박은 이 러닝의 최고값으로 채웠습니다. 실제와 다르면 바꿔주세요.")
    threshold = parse_pace(typed)
    if typed and threshold is None:
        st.warning("역치 페이스는 5:00처럼 2:00에서 15:00 사이로 적어주세요.")
    if threshold and threshold_too_slow(run, threshold):
        st.warning("입력한 역치 페이스보다 빠르게 1시간 넘게 달렸습니다. 역치 페이스를 더 빠르게 고쳐주세요.")
    return threshold, max_heart_rate


def show_tiles(summary: dict, form: dict | None, power: dict) -> None:
    tiles = [
        ("거리 (km)", text(summary["distance"], "", 2, 0.001)),
        ("이동 시간", charts.clock(summary["moving_time"])),
        ("총 시간", charts.clock(summary["elapsed_time"])),
        ("평균 페이스 (분/km)", pace(summary["avg_speed"])),
        ("경사 환산 (분/km)", pace(power["ngs"])),
        ("획득고도 (m)", text(summary["ascent"])),
        ("열량 (kcal)", text(summary["calories"])),
        ("평균 심박 (bpm)", text(summary["avg_heart_rate"])),
        ("케이던스 (spm)", text(summary["avg_cadence"])),
        ("보폭 (m)", text(form["step_length"] if form else None, "", 2)),
        ("IF", text(power["if"], "", 2)),
        ("rTSS", text(power["tss"])),
    ]
    if summary["avg_power"] is not None:
        tiles.append(("평균 파워 (W)", text(summary["avg_power"])))
    with st.container(horizontal=True, gap="small"):
        for label, value in tiles:
            st.metric(label, value, border=True, width=155)
    st.caption(
        "경사 환산은 오르막과 내리막에서 쓴 힘을 평지로 바꾼 페이스입니다. 빠르게 달린 구간에 비중을 더 둡니다. "
        "IF와 rTSS는 역치 페이스를 적으면 나옵니다."
    )


def show_laps(run: pd.DataFrame) -> None:
    rows = [
        {
            "구간 (km)": text(lap["end"], "", 0 if lap["end"] % 1000 == 0 else 2, 0.001),
            "시간": charts.clock(lap["moving_time"]),
            "페이스": pace(lap["avg_speed"]),
            "경사 환산": pace(lap["flat_speed"]),
            "심박": text(lap["avg_heart_rate"]),
            "케이던스": text(lap["avg_cadence"]),
            "상승 / 하강 (m)": f"{text(lap['ascent'])} / {text(lap['descent'])}",
        }
        for lap in run_laps(run)
    ]
    if rows:
        st.subheader("1km 구간 기록")
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height="content")
        st.caption("시간과 페이스는 정차를 뺀 값입니다. 케이던스는 두 발을 합친 1분당 걸음 수입니다.")


def show_best(run: pd.DataFrame) -> None:
    best = best_efforts(run)
    if not best:
        return
    st.subheader("거리별 최고 기록")
    rows = [
        {"거리": BEST_NAMES[length], "시간": charts.clock(seconds), "페이스": pace(length / seconds)}
        for length, seconds in best.items()
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height="content")
    st.caption("이 러닝 안에서 그 거리를 가장 빨리 지난 시간입니다. 멈춘 시간도 포함합니다.")


def show_graphs(run: pd.DataFrame, summary: dict, long_stops: pd.DataFrame) -> None:
    by_distance, section, metric = graph_tools(run, summary)
    section(
        "페이스", ["speed"], f"평균 {pace(summary['avg_speed'])}",
        lambda: charts.pace_chart(run, by_distance, summary["avg_speed"]),
    )
    metric("심박", "heart_rate", "bpm", charts.RED, show=("avg", "max"), zero=False)
    metric("케이던스", "cadence", "spm", "#d9508a", show=("avg", "max"), zero=False, skip_zero=True)
    metric("보폭", "step_length", "m", charts.BLUE, show=("avg",), digits=2)
    metric("지면 접촉 시간", "stance_time", "ms", charts.ORANGE, show=("avg",), zero=False)
    metric("상하 진폭", "vertical_oscillation", "cm", charts.BLUE, show=("avg",), digits=1)
    if has(run, "power"):
        metric("파워", "power", "W", charts.ORANGE, show=("avg", "max"))
    metric(
        "고도", "altitude", "m", charts.BLUE, show=("min", "max"), zero=False, marks=long_stops,
        extra=f" · 상승 {text(summary['ascent'])} · 하강 {text(summary['descent'])}"
        + ("" if long_stops.empty else " · 빨간 점선은 1분 30초 이상 정차"),
    )
    metric("경사도", "grade", "%", charts.BLUE, show=("min", "max"), digits=1)
    if has(run, "temperature"):
        metric("온도", "temperature", "°C", charts.ORANGE, show=("min", "avg", "max"), zero=False)


def show_zones(run: pd.DataFrame, threshold: float | None, max_heart_rate: int | None) -> None:
    st.subheader("심박 존 (bpm)")
    beats = per_second(run, "heart_rate")
    if not len(beats):
        st.info("이 파일에는 심박 기록이 없습니다.")
    elif max_heart_rate:
        st.altair_chart(charts.zone_chart(zones(beats, max_heart_rate, HEART_RATE_ZONES), charts.RED), width="stretch")
    else:
        st.info("위에 최대 심박을 입력하면 존을 계산합니다.")
    st.subheader("페이스 존 (분/km)")
    if not has(run, "flat_speed"):
        st.info("이 파일에는 속도 기록이 없습니다.")
    elif threshold:
        st.altair_chart(charts.zone_chart(pace_zones(run, threshold), charts.GREEN), width="stretch")
        st.caption("경사 환산 페이스를 역치 페이스와 비교해 나눴습니다.")
    else:
        st.info("위에 역치 페이스를 입력하면 존을 계산합니다.")


def show_form(form: dict | None) -> None:
    st.subheader("주법")
    if form is None:
        st.info("10분 이상 달린 케이던스와 속도 기록이 있어야 주법을 분석합니다.")
        return
    rows = []
    for name, key, digits in (
        ("케이던스 (spm)", "cadence", 0),
        ("보폭 (m)", "step_length", 2),
        ("지면 접촉 시간 (ms)", "stance_time", 0),
        ("상하 진폭 (cm)", "vertical_oscillation", 1),
        ("상하 진폭 ÷ 보폭 (%)", "vertical_ratio", 1),
    ):
        change = form["change"][key] if form["change"] else None
        rows.append(
            {"": name, "평균": text(form[key], "", digits), "후반 변화": "–" if change is None else f"{change:+.1f}%"}
        )
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption(
        "후반 변화는 비슷한 경사끼리 비교한 값입니다. 케이던스가 낮아지고 지면 접촉 시간이 길어지면 자세가 무너지는 신호입니다. "
        "적당한 케이던스는 키와 페이스에 따라 달라, 평균값만으로는 좋고 나쁨을 정하지 않습니다."
    )
    if form["walking"] >= 0.05:
        st.write(f"이동 시간의 {form['walking']:.0%}는 걷거나 아주 천천히 달린 시간이라 주법 계산에서 뺐습니다.")


def show_climbs(run: pd.DataFrame, climbs: list[dict], hills: dict | None) -> None:
    st.subheader("오르막")
    if not has(run, "altitude") or not has(run, "distance"):
        st.info("고도와 거리 기록이 모두 있어야 오르막을 찾을 수 있습니다.")
        return
    if not climbs:
        st.info("평균 경사 2% 이상으로 25m 넘게 오르는 구간이 없습니다.")
        return
    st.altair_chart(
        charts.metric_chart(run, "altitude", "고도", "m", charts.BLUE, True, zero=False, climbs=climbs),
        width="stretch",
    )
    efforts = hills["climbs"] if hills else [None] * len(climbs)
    rows = [
        {
            "": number,
            "구간 (km)": f"{c['start'] / 1000:.1f} – {c['end'] / 1000:.1f}",
            "높이 (m)": text(c["height"]),
            "평균 경사 (%)": text(c["grade"], "", 1),
            "시간": charts.clock(c["moving_time"]),
            "페이스": pace(c["avg_speed"]),
            "경사 환산": pace(average(run.iloc[c["first"] : c["last"] + 1], "flat_speed")),
            "나머지 구간 대비 힘": "–" if share is None else f"{(share - 1) * 100:+.0f}%",
            "심박": text(c["avg_heart_rate"]),
            "케이던스": text(c["avg_cadence"]),
        }
        for number, (c, share) in enumerate(zip(climbs, efforts), 1)
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height="content")
    st.caption(
        "경사 환산은 같은 힘으로 평지를 달렸을 때의 페이스입니다. 평균적인 에너지 소모로 계산한 추정값이라 "
        "실제로 느끼는 힘과 조금 다를 수 있습니다."
    )


def show_halves(parts: list[pd.DataFrame] | None, drift: float | None) -> None:
    st.subheader("전반과 후반")
    if parts is None:
        st.info("이동 시간이 20분보다 짧아 전반과 후반을 비교하지 않습니다.")
        return
    before, after = parts
    rows = [
        {"": name, "전반": pace(average(before, key)), "후반": pace(average(after, key))}
        for name, key in (("페이스 (분/km)", "speed"), ("경사 환산 (분/km)", "flat_speed"))
    ]
    rows += [
        {"": name, "전반": text(average(before, key)), "후반": text(average(after, key))}
        for name, key in (("심박 (bpm)", "heart_rate"), ("케이던스 (spm)", "cadence"))
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    if drift is None:
        st.info("속도와 심박 기록이 모두 있어야 디커플링을 계산합니다.")
    else:
        st.metric("페이스-심박 디커플링", f"{drift:.1f}%", border=True, width=240)
        st.caption("같은 심박으로 달리는 속도가 후반에 줄어든 비율입니다. 5% 이하면 지구력이 잘 유지된 것으로 봅니다.")
