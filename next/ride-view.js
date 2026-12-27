// 라이딩 화면.
import { assess } from "./calc/assessment.js";
import { course, findClimbs } from "./calc/climbs.js";
import { clock, duration, gearName, percent, signed, text } from "./calc/format.js";
import { assignGears, CASSETTES, diagnose, gearUsage, LOW_CADENCE, parseTeeth, TIRES, wheelCircumference } from "./calc/gears.js";
import { bestAverages, HEART_RATE_ZONES, intensity, perSecond, POWER_ZONES, zones } from "./calc/intensity.js";
import { has, range } from "./calc/num.js";
import { climbPacing, decoupling, ftpTooLow, halves } from "./calc/pacing.js";
import { balance, style } from "./calc/pedaling.js";
import { laps, stops as findStops, summarize, valueRange } from "./calc/summary.js";
import { balanceChart, bestCurve, metricChart, shareBars, smoothnessChart } from "./charts.js";
import { storyMaker } from "./share.js";
import {
  assessment, choiceField, climbNote, graphs, h, note, notice, numberField, remembered, route, say, table, tabs, textField, tiles, title,
} from "./view.js";

// 고친 입력값. 다른 파일을 열어도 다시 적지 않도록 페이지가 열려 있는 동안 기억한다
const bike = { rings: "50-34", cogs: "11-30 (11단)", newCog: 34, tire: "700×28c", crank: 170 };
const rider = remembered();

export function showRide(ride, track) {
  const summary = summarize(track, ride.totals);
  const stops = findStops(track);
  const climbs = findClimbs(track);
  const parts = halves(track);
  const drift = decoupling(parts);

  const saved = ride.settings;
  const highest = valueRange(track, "heart_rate").max;
  rider.fill({ ftp: saved.ftp ?? null, weight: saved.weight ?? null, maxHeartRate: saved.max_heart_rate ?? highest });

  const totals = h("div"), best = h("div"), zonePanel = h("div"), analysis = h("div");
  const renderAnalysis = () => analysis.replaceChildren(...showAnalysis(track, { rider, bike, climbs, stops, parts, drift }));
  const render = () => {
    totals.replaceChildren(showTiles(summary, intensity(track, rider.ftp, rider.weight)));
    best.replaceChildren(...showBestPower(track, rider.weight));
    zonePanel.replaceChildren(...showZones(track, rider));
    renderAnalysis();
  };
  const set = (target, key, update) => (value) => {
    target[key] = value;
    update();
  };
  render();

  const notes = [];
  if (saved.ftp) notes.push("FTP는 기기에 저장된 값으로 채웠습니다. 실제와 다르면 바꿔주세요.");
  if (highest && !saved.max_heart_rate) notes.push("최대 심박은 이 라이딩의 최고값으로 채웠습니다.");
  return h("div", {},
    h("div", { class: "fields" },
      numberField("FTP (W)", { value: rider.ftp, min: 1 }, set(rider, "ftp", render)),
      numberField("체중 (kg)", { value: rider.weight, min: 1, step: 0.1 }, set(rider, "weight", render)),
      numberField("최대 심박 (bpm)", { value: rider.maxHeartRate, min: 1 }, set(rider, "maxHeartRate", render))),
    notes.length ? note(notes.join(" ")) : null,
    tabs({
      요약: h("div", {}, totals, storyMaker(track, summary, false), ...route(track, stops, ["속도", "파워", "심박", "고도"]), ...showRanges(track), ...showLaps(track), best),
      그래프: h("div", {}, ...showGraphs(track, summary, stops)),
      존: zonePanel,
      분석: h("div", {},
        h("div", { class: "fields" },
          textField("체인링", { value: bike.rings }, set(bike, "rings", renderAnalysis)),
          choiceField("스프라켓", {
            options: Object.keys(CASSETTES), value: bike.cogs, placeholder: "11-12-13-14-16-18-20-22-25-28-32",
            help: "목록에 없으면 직접 입력을 골라 톱니 수를 모두 적어주세요.",
          }, set(bike, "cogs", renderAnalysis)),
          numberField("바꿔 볼 가장 큰 스프라켓 (T)", {
            value: bike.newCog, min: 20, max: 60,
            help: "지금 것보다 크면, 바꿨을 때 오르막 케이던스가 얼마나 오르는지 계산합니다.",
          }, set(bike, "newCog", renderAnalysis)),
          choiceField("타이어", {
            options: TIRES, value: bike.tire, placeholder: "2143", help: "목록에 없으면 직접 입력을 골라 바퀴 둘레를 mm로 적어주세요.",
          }, set(bike, "tire", renderAnalysis)),
          numberField("크랭크 길이 (mm)", {
            value: bike.crank, min: 140, max: 190, step: 2.5, help: "크랭크 암에 적혀 있습니다. 페달을 민 힘을 계산할 때 씁니다.",
          }, set(bike, "crank", renderAnalysis))),
        analysis),
    }));
}

const showTiles = (summary, power) => tiles([
  ["거리 (km)", text(summary.distance, 2, 0.001)],
  ["이동 시간", clock(summary.moving_time)],
  ["총 시간", clock(summary.elapsed_time)],
  ["평균 속도 (km/h)", text(summary.avg_speed, 1, 3.6)],
  ["획득고도 (m)", text(summary.ascent)],
  ["열량 (kcal)", text(summary.calories)],
  ["평균 파워 (W)", text(summary.avg_power)],
  ["NP (W)", text(power.np)],
  ["평균 W/kg", text(power.avg_wkg, 2)],
  ["IF", text(power.if, 2)],
  ["TSS", text(power.tss)],
  ["변동성 지수 (VI)", text(power.vi, 2)],
  ["평균 심박 (bpm)", text(summary.avg_heart_rate)],
  ["효율성 계수 (EF)", text(power.ef, 2)],
  ["일 (kJ)", text(power.work)],
]);

function showRanges(track) {
  const rows = [
    ["속도 (km/h)", "speed", 1, 3.6],
    ["심박 (bpm)", "heart_rate", 0, 1],
    ["파워 (W)", "power", 0, 1],
    ["케이던스 (rpm)", "cadence", 0, 1],
  ].map(([name, column, digits, scale]) => {
    const found = valueRange(track, column, column === "cadence");
    return [name, ...[found.min, found.avg, found.max].map((value) => text(value, digits, scale))];
  });
  return [
    title("분석"), table([["", "최소", "평균", "최대"], ...rows]),
    note("평균은 정차를 뺀 이동 시간 기준입니다. 케이던스는 페달을 돌린 시간만 계산합니다."),
  ];
}

function showLaps(track) {
  const rows = laps(track).map((lap) => [
    `${text(lap.start, 0, 0.001)} – ${text(lap.end / 1000, lap.end % 1000 ? 1 : 0)}`,
    clock(lap.moving_time), clock(lap.elapsed_time), text(lap.avg_speed, 1, 3.6), text(lap.max_speed, 1, 3.6),
    text(lap.avg_power), text(lap.avg_heart_rate), text(lap.avg_cadence), `${text(lap.ascent)} / ${text(lap.descent)}`,
  ]);
  if (!rows.length) return [];
  return [
    title("5km 구간 기록"),
    note("속도는 km/h입니다. 상승은 고도 기록으로 계산해 합계가 위의 획득고도와 조금 다를 수 있습니다."),
    table([
      ["구간 (km)", "이동", "정차 포함", "평균 속도", "최고 속도", "파워 (W)", "심박", "케이던스", "상승 / 하강 (m)"], ...rows,
    ]),
  ];
}

function showBestPower(track, weight) {
  const best = bestAverages(perSecond(track, "power"), [5, 60, 300, 1200]);
  if (!best.length) return [];
  const rows = best.map(([seconds, watts]) => [duration(seconds), text(watts), text(weight ? watts / weight : null, 2)]);
  return [title("최대 평균 파워"), table([["시간", "파워 (W)", "W/kg"], ...rows])];
}

function showGraphs(track, summary, stops) {
  const rightWhilePedaling = track.right_balance.map((value, i) => (track.power[i] > 0 ? value : NaN));
  return graphs(track, summary, ({ section, metric }) => {
    const right = valueRange({ ...track, right: rightWhilePedaling }, "right").avg;
    const smooth = (side) => text(valueRange(track, `${side}_smoothness`, true).avg, 1, 1, "%");
    return [
      metric("속도", "speed", "km/h", "var(--green)", { show: ["avg", "max"], scale: 3.6, digits: 1 }),
      metric("심박", "heart_rate", "bpm", "var(--red)", { show: ["avg", "max"], zero: false }),
      metric("파워", "power", "W", "var(--orange)", { show: ["avg", "max"] }),
      section("좌우 균형", [rightWhilePedaling],
        `왼쪽 ${text(right === null ? null : 100 - right, 0, 1, "%")} · 오른쪽 ${text(right, 0, 1, "%")}`,
        (byDistance) => balanceChart(track, rightWhilePedaling, byDistance)),
      section("페달 부드러움", [track.left_smoothness, track.right_smoothness],
        `왼쪽 ${smooth("left")} · 오른쪽 ${smooth("right")}`, (byDistance) => smoothnessChart(track, byDistance)),
      metric("케이던스", "cadence", "rpm", "var(--pink)", { show: ["avg", "max"], skipZero: true }),
      metric("고도", "altitude", "m", "var(--blue)", {
        show: ["min", "max"], zero: false, stops, extra: climbNote(summary, stops),
      }),
      metric("경사도", "grade", "%", "var(--blue)", { show: ["min", "max"], digits: 1 }),
      metric("온도", "temperature", "°C", "var(--orange)", { show: ["min", "avg", "max"], zero: false }),
    ];
  });
}

function showZones(track, rider) {
  return [
    ["심박", "heart_rate", rider.maxHeartRate, "최대 심박을", HEART_RATE_ZONES, "bpm", "var(--red)"],
    ["파워", "power", rider.ftp, "FTP를", POWER_ZONES, "W", "var(--orange)"],
  ].flatMap(([name, column, reference, needed, ranges, unit, color]) => {
    const values = perSecond(track, column);
    const heading = title(`${name} 존 (${unit})`);
    if (!values.length) return [heading, notice(`이 파일에는 ${name} 기록이 없습니다.`)];
    const best = bestAverages(values);
    return [
      heading,
      reference ? shareBars(zones(values, reference, ranges), color) : notice(`위에 ${needed} 입력하면 존을 계산합니다.`),
      ...(best.length > 1
        ? [title(`최대 평균 ${name} (${unit})`), bestCurve(best, { name, unit, color, zero: column === "power" })]
        : []),
    ];
  });
}

/** 입력한 글자를 계산에 쓸 값으로 바꾼다. 잘못 적었으면 {warning}. */
function readBike({ rings: ringText, cogs: cogText, newCog, tire }) {
  const rings = parseTeeth(ringText), cogs = CASSETTES[cogText] ?? parseTeeth(cogText);
  if (!rings.length || cogs.length < 5) {
    return { warning: "체인링과 스프라켓의 톱니 수를 확인해 주세요. 스프라켓은 11-12-13처럼 모두 적어야 합니다." };
  }
  const circumference = wheelCircumference(tire);
  if (!circumference) return { warning: "타이어를 700×30c처럼 적거나 바퀴 둘레를 2143처럼 mm로 적어주세요." };
  return { gears: { rings, cogs, circumference, newCog: newCog > Math.max(...cogs) ? newCog : null } };
}

function showAnalysis(track, { rider, bike, climbs, stops, parts, drift }) {
  const { gears, warning } = readBike(bike);
  const ftpLow = Boolean(rider.ftp) && ftpTooLow(track, rider.ftp);
  const ftp = ftpLow ? null : rider.ftp;
  const gear = gears ? diagnose(track, climbs, gears) : null;
  const pedaling = style(track, ftp), sides = balance(track);
  const pacing = climbPacing(track, climbs, ftp);
  return [
    warning ? notice(warning, "warning") : null,
    title("총평"),
    ftpLow ? notice(
      "1시간 넘게 입력한 FTP보다 높은 강도로 탔거나 20분 최대 파워가 FTP를 넘었습니다. "
      + "FTP가 실제보다 낮아 보여, FTP가 필요한 평가는 뺐습니다. 위에서 FTP를 고치면 다시 평가합니다.", "warning",
    ) : null,
    ...assessment(assess({ gear, newCog: gears?.newCog ?? null, pedaling, sides, pacing, parts, drift, ftpLow })),
    ...showClimbs(track, climbs, rider.weight),
    ...showGears(track, climbs, gears, gear),
    ...showPedaling(pedaling, sides, bike.crank),
    ...showClimbPacing(pacing, ftp),
    ...showHalves(parts, drift),
    ...showCourse(track, climbs, stops),
  ].filter(Boolean);
}

function showClimbs(track, climbs, weight) {
  const heading = title("업힐");
  if (!has(track.altitude) || !has(track.distance)) return [heading, notice("고도와 거리 기록이 모두 있어야 업힐을 찾을 수 있습니다.")];
  if (!climbs.length) return [heading, notice("평균 경사 2% 이상으로 25m 넘게 오르는 구간이 없습니다.")];
  return [
    heading,
    metricChart(track, track.altitude, { name: "고도", unit: "m", color: "var(--blue)", byDistance: true, zero: false, climbs }),
    table([
      ["", "구간 (km)", "높이 (m)", "평균 경사 (%)", "최대 경사 (%)", "시간", "속도 (km/h)", "파워 (W)", "W/kg", "심박", "케이던스", "VAM (m/h)"],
      ...climbs.map((c, i) => [
        i + 1, `${text(c.start / 1000, 1)} – ${text(c.end / 1000, 1)}`, text(c.height), text(c.grade, 1), text(c.max_grade, 1),
        clock(c.moving_time), text(c.avg_speed, 1, 3.6), text(c.avg_power), text(c.avg_power && weight ? c.avg_power / weight : null, 2),
        text(c.avg_heart_rate), text(c.avg_cadence), text(c.vam),
      ]),
    ]),
    note("평균 경사 2% 이상으로 25m 넘게 오른 구간입니다. 시간은 정차를 뺐고, 최대 경사는 200m 평균입니다. "
      + "VAM은 한 시간 동안 오르는 높이로 환산한 속도입니다."),
  ];
}

const DIAGNOSES = { 유지: "케이던스 유지", 부족: "기어 부족", 남음: "가벼운 기어 남음" };

function showGears(track, climbs, bike, gear) {
  const heading = title("기어 진단");
  if (!climbs.length) return [heading, notice("업힐이 없어 기어를 진단하지 않습니다.")];
  if (!bike) return [heading, notice("위에서 체인링과 스프라켓을 입력하면 진단합니다.")];
  if (!gear) return [heading, notice("케이던스와 속도 기록이 모두 있어야 기어를 추정할 수 있습니다.")];
  const { newCog } = bike;
  const wrong = gear.input_wrong;
  const gears = assignGears(track, bike);
  const rows = [];
  climbs.forEach((climb, i) => {
    const found = gear.climbs[i];
    if (!found) return;
    const usage = gearUsage(track, gears, range(climb.first, climb.last));
    const main = usage.length ? usage.reduce((a, b) => (b.share > a.share ? b : a)) : null;
    const spare = found.verdict === "남음" && !wrong;
    rows.push([
      i + 1, text(climb.grade, 1), wrong ? "입력 확인" : DIAGNOSES[found.verdict], main ? gearName(main.gear) : "–",
      percent(found.low_share), text(found.low_cadence),
      spare ? gearName(found.advised) : "–", spare ? `${text(found.cadence_advised)}rpm` : "–",
      ...(newCog ? [found.verdict === "부족" && !wrong ? `${text(found.cadence_new)}rpm` : "–"] : []),
    ]);
  });
  const uphill = [...new Set(climbs.flatMap((climb) => range(climb.first, climb.last)))];
  const usage = gearUsage(track, gears, uphill).filter((row) => row.share >= 0.01)
    .map((row) => ({ ...row, name: gearName(row.gear), range: `(${row.ratio.toFixed(2)})` }));
  return [
    heading,
    wrong ? notice("입력한 기어로는 나올 수 없는 가벼운 기어비가 많습니다. 입력값을 확인하기 전에는 아래 진단을 믿기 어렵습니다.", "warning")
      : gear.lowest_used ? null
        : notice(`${gearName(gear.lowest)}을 쓴 기록이 없습니다. 실제로 달린 스프라켓이 맞는지 확인해 주세요.`),
    table([
      ["", "평균 경사 (%)", "진단", "많이 쓴 기어", `${LOW_CADENCE}rpm 미만`, "그때 케이던스", "추천 기어", "추천 기어로",
        ...(newCog ? [`${newCog}T로 바꾸면`] : [])],
      ...rows,
    ]),
    note(`오르막에서 페달을 돌린 시간 중 ${LOW_CADENCE}rpm 미만이 20%를 넘으면 진단합니다. 그 시간의 절반 이상을 이미 `
      + "가장 가벼운 기어로 탔으면 기어 부족, 아니면 가벼운 기어가 남은 것입니다. "
      + "추천 기어는 같은 속도에서 75rpm에 가장 가까워지는 기어입니다(작은 체인링 기준). 오른쪽 열은 그 기어로 바꿨을 때의 케이던스입니다."),
    usage.length ? shareBars(usage, "var(--green)") : null,
    note("업힐에서 쓴 기어를 속도와 케이던스로 추정한 값입니다. 50×19와 34×13처럼 기어비가 비슷한 조합은 서로 섞일 수 있습니다. "
      + "1% 미만으로 쓴 기어는 뺐습니다."),
  ];
}

function showPedaling(found, sides, crank) {
  const heading = title("페달링 스타일");
  if (!found) return [heading, notice("파워와 케이던스 기록이 모두 10분 이상 있어야 페달링을 분석합니다.")];
  const { change } = found;
  return [
    heading,
    tiles([
      ["평균 토크 (Nm)", text(found.torque)],
      ["페달을 민 힘 (kg)", text(crank ? found.torque / (crank / 1000) / 9.81 : null, 1)],
      ["무겁게 밟은 시간", percent(found.heavy)],
      ["가볍게 돌린 시간", percent(found.light)],
      ["페달을 멈춘 시간", percent(found.coasting)],
      ...(sides ? [["좌우 균형 (%)", `${text(100 - sides.right)} : ${text(sides.right)}`]] : []),
    ]),
    shareBars(found.bands.map((band) => ({
      ...band,
      name: band.high < 1000 ? `${band.low}–${band.high - 1}rpm` : `${band.low}rpm 이상`,
      range: band.torque === null ? "" : `(${text(band.torque)}Nm)`,
    })).reverse(), "var(--green)"),
    note("페달을 민 힘은 토크를 크랭크 길이로 나눈 값으로, 한 바퀴 동안 두 발이 크랭크를 돌리는 방향으로 준 힘의 평균입니다. "
      + "실제로 페달을 가장 세게 누르는 순간의 힘은 이보다 큽니다. 괄호 안은 그 케이던스에서의 평균 토크입니다. 무겁게 밟은 시간은 70rpm 미만이면서 "
      + "FTP의 75%를 70rpm으로 낼 때보다 토크가 큰 시간이고, 가볍게 돌린 시간은 85rpm 이상입니다. "
      + "FTP를 믿기 어려우면 평균 파워를 기준으로 합니다."),
    say(change
      ? `비슷한 경사끼리 비교하면 후반에 케이던스는 ${signed(change.cadence)}rpm, `
        + `토크는 ${signed(change.torque)}Nm, 파워는 ${signed(change.power)}W 달라졌습니다.`
      : "전반과 후반에 비슷한 경사를 탄 시간이 부족해 후반 변화를 비교하지 않았습니다."),
    sides ? say(`오른발 비중은 전반 ${text(sides.first, 1)}%, 후반 ${text(sides.second, 1)}%입니다.`) : null,
  ];
}

function showClimbPacing(pacing, ftp) {
  const heading = title("오르막 페이싱");
  if (!pacing) return [heading, notice("파워가 기록된 업힐이 있어야 오르막 페이싱을 분석합니다.")];
  return [
    heading,
    table([
      ["", "시점", "시간", "파워 (W)", "FTP 대비", "권장 상한", "강도", "오르막 안 변화"],
      ...pacing.climbs.map((c) => [
        c.number, c.late ? "후반" : "전반", clock(c.seconds), text(c.power),
        c.intensity === null ? "–" : percent(c.intensity), ftp ? percent(c.limit) : "–",
        c.intensity === null ? "–" : c.over ? "넘음" : "안쪽", c.fade === null ? "–" : `${signed(c.fade)}%`,
      ]),
    ]),
    pacing.drop === null ? null : say(`오르막 평균 파워는 전반 ${text(pacing.early)}W, 후반 ${text(pacing.late)}W입니다.`),
    note("권장 상한은 이 앱이 정한 기준으로, 5분 미만은 FTP의 110%, 20분 미만은 100%, 그보다 길면 95%입니다. "
      + "오르막 안 변화는 한 오르막의 앞 절반과 뒤 절반의 파워 차이입니다."),
  ];
}

function showHalves(parts, drift) {
  const heading = title("전반과 후반");
  if (!parts) return [heading, notice("이동 시간이 20분보다 짧아 전반과 후반을 비교하지 않습니다.")];
  const [before, after] = parts;
  const rows = [
    ["평균 파워 (W)", "avg_power", 0, 1],
    ["NP (W)", "np", 0, 1],
    ["평균 심박 (bpm)", "avg_heart_rate", 0, 1],
    ["파워 ÷ 심박 (W/bpm)", "power_per_beat", 2, 1],
    ["평균 속도 (km/h)", "avg_speed", 1, 3.6],
    ["케이던스 (rpm)", "avg_cadence", 0, 1],
    ["상승 (m)", "ascent", 0, 1],
  ].map(([name, key, digits, scale]) => {
    const a = before[key], b = after[key];
    return [name, text(a, digits, scale), text(b, digits, scale), a && b !== null ? `${signed((b / a - 1) * 100)}%` : "–"];
  });
  const split = before.distance === null ? "" : ` 나뉜 지점은 ${text(before.end / 1000, 1)}km입니다.`;
  return [
    heading, table([["", "전반", "후반", "변화"], ...rows]), note(`정차를 뺀 이동 시간을 반으로 나눴습니다.${split}`),
    ...(drift === null ? [notice("파워와 심박 기록이 모두 있어야 디커플링을 계산합니다.")] : [
      tiles([["파워-심박 디커플링", `${text(drift, 1)}%`]]),
      say(drift > 5
        ? "후반에 같은 심박으로 낸 파워가 5% 넘게 줄었습니다. 초반 강도가 높았거나 지구력이 부족했을 때 나타납니다."
        : drift >= -5
          ? "같은 심박으로 낸 파워가 전반과 후반에 5% 안에서 유지됐습니다. 지구력에 맞는 페이스로 봅니다."
          : "후반에 같은 심박으로 더 높은 파워를 냈습니다. 전반에 몸이 덜 풀렸거나 코스가 달랐을 수 있습니다."),
      note("코스, 바람, 기온의 영향도 받으므로 비슷한 코스끼리 비교할 때 가장 정확합니다."),
    ]),
  ];
}

function showCourse(track, climbs, stops) {
  const parts = course(track, climbs, stops);
  if (!parts.length) return [];
  let number = 0;
  return [
    title("코스를 따라서"),
    table([
      ["구간", "위치 (km)", "시간", "높이 (m)", "속도 (km/h)", "파워 (W)", "심박", "케이던스"],
      ...parts.map((part) => {
        const stopped = part.kind === "정차";
        const start = text(part.start / 1000, 1);
        return [
          part.kind === "오르막" ? `오르막 ${++number}` : part.kind, stopped ? start : `${start} – ${text(part.end / 1000, 1)}`,
          clock(stopped ? part.elapsed_time : part.moving_time), part.height === undefined ? "–" : signed(part.height),
          text(part.avg_speed, 1, 3.6), text(part.avg_power), text(part.avg_heart_rate), text(part.avg_cadence),
        ];
      }),
    ]),
    note("내리막은 40m 이상 내려간 구간, 정차는 1분 30초 이상 멈춘 곳만 적습니다."),
  ];
}
