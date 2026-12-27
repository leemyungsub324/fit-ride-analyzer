"""라이딩 화면과 러닝 화면이 함께 쓰는 부분."""

import pandas as pd
import streamlit as st

import charts
from ride.assessment import FAIR, GOOD, POOR, highlights
from ride.summary import value_range


def text(value: float | None, unit: str = "", digits: int = 0, scale: float = 1) -> str:
    return "–" if value is None else f"{value * scale:,.{digits}f}{unit}"


def has(track: pd.DataFrame, column: str) -> bool:
    return bool(track[column].notna().any())


def show_route(track: pd.DataFrame, long_stops: pd.DataFrame, names: list[str]) -> None:
    """names는 charts.ROUTE_METRICS에서 경로 색상으로 고를 수 있는 값의 이름."""
    st.subheader("경로")
    data = charts.route_data(track)
    located = data.dropna(subset=["latitude", "longitude"])
    metrics = [n for n in names if located[charts.ROUTE_METRICS[n][0]].notna().any()]
    if len(located[["latitude", "longitude"]].drop_duplicates()) < 2 or not metrics:
        st.info("이 파일에는 GPS 기록이 없어 경로를 그릴 수 없습니다.")
        return
    metric = st.radio("경로 색상", metrics, horizontal=True)
    theme = "light" if st.context.theme.type == "light" else "dark"
    st.altair_chart(charts.route_map(data, long_stops, metric, theme, metrics), width="stretch")
    if not long_stops.empty:
        st.caption("빨간 원은 1분 30초 이상 멈춘 곳입니다.")


LEVEL_ICONS = {GOOD: "🟢", FAIR: "🟡", POOR: "🔴"}


def show_assessment(verdicts: list) -> None:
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


def graph_tools(track: pd.DataFrame, summary: dict):
    """가로축을 고르게 하고, 그래프 한 칸을 그리는 section과 metric 함수를 돌려준다."""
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

    return by_distance, section, metric
