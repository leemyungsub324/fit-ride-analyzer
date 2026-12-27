// 러닝 화면. 계산은 calc/running.js에 있다.
import { findClimbs } from "./calc/climbs.js";
import { clock, pace, percent, signed, text } from "./calc/format.js";
import { HEART_RATE_ZONES, perSecond, zones } from "./calc/intensity.js";
import { average, has, range } from "./calc/num.js";
import {
  assessRun, bestEfforts, climbEffort, paceZones, parsePace, runDecoupling, runHalves, runIntensity, runLaps, runningForm, runningTrack,
  thresholdTooSlow,
} from "./calc/running.js";
import { stops as findStops, summarize, valueRange } from "./calc/summary.js";
import { metricChart, paceChart, shareBars } from "./charts.js";
import { storyMaker } from "./share.js";
import {
  assessment, climbNote, graphs, h, note, notice, numberField, remembered, route, say, table, tabs, textField, tiles, title,
} from "./view.js";

const BEST_NAMES = { 400: "400m", 1000: "1km", 5000: "5km", 10000: "10km", 21097.5: "하프", 42195: "풀코스" };

// 고친 입력값. 다른 파일을 열어도 다시 적지 않도록 페이지가 열려 있는 동안 기억한다
const runner = remembered();
let typedPace = "";

export function showRun(ride, track) {
  const run = runningTrack(track);
  const summary = summarize(run, ride.totals);
  const stops = findStops(run);
  const climbs = findClimbs(run);
  const parts = runHalves(run);
  const drift = runDecoupling(run, parts);
  const form = runningForm(run);
  const hills = climbEffort(run, climbs);

  const saved = ride.settings.max_heart_rate;
  const highest = valueRange(run, "heart_rate").max;
  runner.fill({ maxHeartRate: saved ?? highest });
  const totals = h("div"), zonePanel = h("div"), warning = h("div");
  const render = () => {
    const threshold = parsePace(typedPace);
    const problem = typedPace.trim() && !threshold ? "역치 페이스는 5:00처럼 2:00에서 15:00 사이로 적어주세요."
      : threshold && thresholdTooSlow(run, threshold)
        ? "입력한 역치 페이스보다 빠르게 1시간 넘게 달렸습니다. 역치 페이스를 더 빠르게 고쳐주세요." : null;
    warning.replaceChildren(...(problem ? [notice(problem, "warning")] : []));
    totals.replaceChildren(...showTiles(summary, form, runIntensity(run, threshold)));
    zonePanel.replaceChildren(...showZones(run, threshold, runner.maxHeartRate));
  };
  render();

  return h("div", {},
    h("div", { class: "fields" },
      textField("역치 페이스 (분:초/km)", {
        value: typedPace, placeholder: "예: 5:00",
        help: "1시간 동안 전력으로 달릴 수 있는 페이스입니다. 10km 최고 기록이 1시간 안팎이면 그 페이스를 적으면 됩니다.",
      }, (typed) => {
        typedPace = typed;
        render();
      }),
      numberField("최대 심박 (bpm)", { value: runner.maxHeartRate, min: 1 }, (value) => {
        runner.maxHeartRate = value;
        render();
      })),
    highest && !saved ? note("최대 심박은 이 러닝의 최고값으로 채웠습니다. 실제와 다르면 바꿔주세요.") : null,
    warning,
    tabs({
      요약: h("div", {}, totals, storyMaker(run, summary, true), ...route(run, stops, ["페이스", "심박", "고도", "파워"]), ...showLaps(run), ...showBest(run)),
      그래프: h("div", {}, ...showGraphs(run, summary, stops)),
      존: zonePanel,
      분석: h("div", {},
        title("총평"), ...assessment(assessRun(run, { parts, drift, form, hills })),
        ...showForm(form), ...showClimbs(run, climbs, hills), ...showHalves(run, parts, drift)),
    }));
}

const showTiles = (summary, form, power) => [
  tiles([
    ["거리 (km)", text(summary.distance, 2, 0.001)],
    ["이동 시간", clock(summary.moving_time)],
    ["총 시간", clock(summary.elapsed_time)],
    ["평균 페이스 (분/km)", pace(summary.avg_speed)],
    ["경사 환산 (분/km)", pace(power.ngs)],
    ["획득고도 (m)", text(summary.ascent)],
    ["열량 (kcal)", text(summary.calories)],
    ["평균 심박 (bpm)", text(summary.avg_heart_rate)],
    ["케이던스 (spm)", text(summary.avg_cadence)],
    ["보폭 (m)", text(form?.step_length, 2)],
    ["IF", text(power.if, 2)],
    ["rTSS", text(power.tss)],
    ...(summary.avg_power === null ? [] : [["평균 파워 (W)", text(summary.avg_power)]]),
  ]),
  note("경사 환산은 오르막과 내리막에서 쓴 힘을 평지로 바꾼 페이스입니다. 빠르게 달린 구간에 비중을 더 둡니다. "
    + "IF와 rTSS는 역치 페이스를 적으면 나옵니다."),
];

function showLaps(run) {
  const rows = runLaps(run).map((lap) => [
    text(lap.end / 1000, lap.end % 1000 ? 2 : 0), clock(lap.moving_time), pace(lap.avg_speed), pace(lap.flat_speed),
    text(lap.avg_heart_rate), text(lap.avg_cadence), `${text(lap.ascent)} / ${text(lap.descent)}`,
  ]);
  if (!rows.length) return [];
  return [
    title("1km 구간 기록"),
    table([["구간 (km)", "시간", "페이스", "경사 환산", "심박", "케이던스", "상승 / 하강 (m)"], ...rows]),
    note("시간과 페이스는 정차를 뺀 값입니다. 케이던스는 두 발을 합친 1분당 걸음 수입니다."),
  ];
}

function showBest(run) {
  const best = bestEfforts(run);
  if (!best.length) return [];
  return [
    title("거리별 최고 기록"),
    table([["거리", "시간", "페이스"], ...best.map(([length, seconds]) => [BEST_NAMES[length], clock(seconds), pace(length / seconds)])]),
    note("이 러닝 안에서 그 거리를 가장 빨리 지난 시간입니다. 멈춘 시간도 포함합니다."),
  ];
}

const showGraphs = (run, summary, stops) => graphs(run, summary, ({ section, metric }) => [
  section("페이스", [run.speed], `평균 ${pace(summary.avg_speed)}`, (byDistance) => paceChart(run, byDistance, summary.avg_speed)),
  metric("심박", "heart_rate", "bpm", "var(--red)", { show: ["avg", "max"], zero: false }),
  metric("케이던스", "cadence", "spm", "var(--pink)", { show: ["avg", "max"], zero: false, skipZero: true }),
  metric("보폭", "step_length", "m", "var(--blue)", { show: ["avg"], digits: 2 }),
  metric("지면 접촉 시간", "stance_time", "ms", "var(--orange)", { show: ["avg"], zero: false }),
  metric("상하 진폭", "vertical_oscillation", "cm", "var(--blue)", { show: ["avg"], digits: 1 }),
  has(run.power) ? metric("파워", "power", "W", "var(--orange)", { show: ["avg", "max"] }) : [],
  metric("고도", "altitude", "m", "var(--blue)", { show: ["min", "max"], zero: false, stops, extra: climbNote(summary, stops) }),
  metric("경사도", "grade", "%", "var(--blue)", { show: ["min", "max"], digits: 1 }),
  has(run.temperature) ? metric("온도", "temperature", "°C", "var(--orange)", { show: ["min", "avg", "max"], zero: false }) : [],
]);

function showZones(run, threshold, maxHeartRate) {
  const beats = perSecond(run, "heart_rate");
  return [
    title("심박 존 (bpm)"),
    !beats.length ? notice("이 파일에는 심박 기록이 없습니다.")
      : maxHeartRate ? shareBars(zones(beats, maxHeartRate, HEART_RATE_ZONES), "var(--red)")
        : notice("위에 최대 심박을 입력하면 존을 계산합니다."),
    title("페이스 존 (분/km)"),
    ...(!has(run.flat_speed) ? [notice("이 파일에는 속도 기록이 없습니다.")]
      : threshold
        ? [shareBars(paceZones(run, threshold), "var(--green)"), note("경사 환산 페이스를 역치 페이스와 비교해 나눴습니다.")]
        : [notice("위에 역치 페이스를 입력하면 존을 계산합니다.")]),
  ];
}

function showForm(form) {
  if (!form) return [title("주법"), notice("10분 이상 달린 케이던스와 속도 기록이 있어야 주법을 분석합니다.")];
  const rows = [
    ["케이던스 (spm)", "cadence", 0],
    ["보폭 (m)", "step_length", 2],
    ["지면 접촉 시간 (ms)", "stance_time", 0],
    ["상하 진폭 (cm)", "vertical_oscillation", 1],
    ["상하 진폭 ÷ 보폭 (%)", "vertical_ratio", 1],
  ].map(([name, key, digits]) => {
    const change = form.change?.[key] ?? null;
    return [name, text(form[key], digits), change === null ? "–" : `${signed(change, 1)}%`];
  });
  return [
    title("주법"), table([["", "평균", "후반 변화"], ...rows]),
    note("후반 변화는 비슷한 경사끼리 비교한 값입니다. 케이던스가 낮아지고 지면 접촉 시간이 길어지면 자세가 무너지는 신호입니다. "
      + "적당한 케이던스는 키와 페이스에 따라 달라, 평균값만으로는 좋고 나쁨을 정하지 않습니다."),
    ...(form.walking >= 0.05
      ? [say(`이동 시간의 ${percent(form.walking)}는 걷거나 아주 천천히 달린 시간이라 주법 계산에서 뺐습니다.`)] : []),
  ];
}

function showClimbs(run, climbs, hills) {
  const heading = title("오르막");
  if (!has(run.altitude) || !has(run.distance)) return [heading, notice("고도와 거리 기록이 모두 있어야 오르막을 찾을 수 있습니다.")];
  if (!climbs.length) return [heading, notice("평균 경사 2% 이상으로 25m 넘게 오르는 구간이 없습니다.")];
  return [
    heading,
    metricChart(run, run.altitude, { name: "고도", unit: "m", color: "var(--blue)", byDistance: true, zero: false, climbs }),
    table([
      ["", "구간 (km)", "높이 (m)", "평균 경사 (%)", "시간", "페이스", "경사 환산", "나머지 구간 대비 힘", "심박", "케이던스"],
      ...climbs.map((c, i) => {
        const share = hills?.climbs[i] ?? null;
        return [
          i + 1, `${text(c.start / 1000, 1)} – ${text(c.end / 1000, 1)}`, text(c.height), text(c.grade, 1), clock(c.moving_time),
          pace(c.avg_speed), pace(average(run, run.flat_speed, range(c.first, c.last))),
          share === null ? "–" : `${signed((share - 1) * 100)}%`, text(c.avg_heart_rate), text(c.avg_cadence),
        ];
      }),
    ]),
    note("경사 환산은 같은 힘으로 평지를 달렸을 때의 페이스입니다. 평균적인 에너지 소모로 계산한 추정값이라 "
      + "실제로 느끼는 힘과 조금 다를 수 있습니다."),
  ];
}

function showHalves(run, parts, drift) {
  const heading = title("전반과 후반");
  if (!parts) return [heading, notice("이동 시간이 20분보다 짧아 전반과 후반을 비교하지 않습니다.")];
  const row = (name, column, show) => [name, ...parts.map((rows) => show(average(run, run[column], rows)))];
  return [
    heading,
    table([
      ["", "전반", "후반"],
      row("페이스 (분/km)", "speed", pace), row("경사 환산 (분/km)", "flat_speed", pace),
      row("심박 (bpm)", "heart_rate", (value) => text(value)), row("케이던스 (spm)", "cadence", (value) => text(value)),
    ]),
    ...(drift === null ? [notice("속도와 심박 기록이 모두 있어야 디커플링을 계산합니다.")] : [
      tiles([["페이스-심박 디커플링", `${text(drift, 1)}%`]]),
      note("같은 심박으로 달리는 속도가 후반에 줄어든 비율입니다. 5% 이하면 지구력이 잘 유지된 것으로 봅니다."),
    ]),
  ];
}
