import altair as alt
import streamlit as st

from ride.parser import FitFileError, Ride, parse_fit
from ride.series import chart_series

CHARTS = [
    # 열, 이름, 단위, 색
    ("power", "파워", "W", "#257de0"),
    ("heart_rate", "심박", "bpm", "#f47230"),
    ("cadence", "케이던스", "rpm", "#00a888"),
]


@st.cache_data(max_entries=1, show_spinner="파일을 읽는 중입니다…")
def load_ride(data: bytes) -> Ride:
    return parse_fit(data)


def line_chart(ride: Ride, column: str, name: str, unit: str, color: str) -> alt.LayerChart:
    data = chart_series(ride.records, column)
    data["minutes"] = data["elapsed_s"] / 60
    data["clock"] = data["elapsed_s"].map(
        lambda s: f"{int(s) // 3600}:{int(s) % 3600 // 60:02d}:{int(s) % 60:02d}"
    )
    x = alt.X(
        "minutes:Q",
        title="경과 시간 (분)",
        scale=alt.Scale(domain=[0, max(ride.records["elapsed_s"].iloc[-1] / 60, 1)], nice=False),
        axis=alt.Axis(grid=False),
    )
    # 심박은 0부터 그리면 변화가 눌려 보인다.
    y = alt.Y("value:Q", title=unit, scale=alt.Scale(zero=column != "heart_rate"))
    nearest = alt.selection_point(
        on="pointerover", clear="pointerout", nearest=True, fields=["minutes"], empty=False
    )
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


st.set_page_config(page_title="라이딩 분석", page_icon="🚴", layout="wide")
st.title("라이딩 분석")
st.caption("파일은 이 브라우저 안에서만 분석하며, 저장하거나 전송하지 않습니다.")

uploaded = st.file_uploader(".fit 파일을 올려주세요", type="fit")
if uploaded is None:
    st.stop()

try:
    ride = load_ride(uploaded.getvalue())
except FitFileError as error:
    st.error(str(error))
    st.stop()

if ride.truncated:
    st.warning("파일 뒷부분이 손상되어 읽을 수 있는 앞부분만 표시합니다.")

for column, name, unit, color in CHARTS:
    st.subheader(name)
    if ride.has(column):
        st.altair_chart(line_chart(ride, column, name, unit, color), width="stretch")
    else:
        st.info(f"이 파일에는 {name} 기록이 없습니다.")
