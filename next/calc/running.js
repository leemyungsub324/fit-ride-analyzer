// 러닝 계산: 페이스, 경사 환산 페이스, 강도, 주법.
import { FAIR, GOOD, POOR, UNKNOWN, verdict } from "./assessment.js";
import { pace } from "./format.js";
import { countBands, normalized, perSecond } from "./intensity.js";
import { average, bandOf, centeredMean, clamp, has, interpolate, range, secondHalf, seconds, sum } from "./num.js";
import { laps } from "./summary.js";

// 역치 페이스 속도의 %로 나눈 존. [이름, 아래 경계]
const PACE_ZONES = [["회복", 0], ["지구력", 78], ["템포", 88], ["역치", 94], ["인터벌", 101]];
const RUNNING_CADENCE = 140; // spm. 이보다 느리면 걷는 것으로 보고 주법 계산에서 뺀다
const GRADE_BANDS = [-30, -3, -1, 1, 3, 30]; // %
const MIN_SECONDS = 60; // 경사대마다 전반과 후반에 이만큼은 있어야 비교한다
const FORM = ["cadence", "step_length", "stance_time", "vertical_oscillation", "speed", "vertical_ratio"];

/**
 * 케이던스를 1분당 걸음 수로 바꾸고 step_length (m), flat_speed (m/s)를 채운다.
 * flat_speed는 경사를 감안해 평지에서 같은 힘으로 달렸을 때의 속도다. 고도가 없으면 원래 속도다.
 */
export function runningTrack(track) {
  const run = { ...track };
  // FIT은 한 발 기준으로 저장한다. 120을 넘으면 이미 두 발 기준으로 저장한 기기로 본다
  if (median(run.cadence.filter((value) => value > 0)) <= 120) run.cadence = run.cadence.map((value) => value * 2);
  if (!has(run.speed)) {
    run.speed = centeredMean(
      run.dt.map((step, i) => (step > 0 ? (run.distance[i + 1] - run.distance[i]) / step : NaN)), 2,
    );
  }
  run.step_length = run.step_length.map((measured, i) => (
    measured > 0 ? measured : run.cadence[i] > 0 ? run.speed[i] / (run.cadence[i] / 60) : NaN
  ));
  run.flat_speed = run.speed.map((speed, i) => speed * effort(run.grade[i] || 0));
  run.vertical_ratio = run.vertical_oscillation.map((height, i) => height / run.step_length[i]);
  return run;
}

function median(values) {
  const sorted = values.sort();
  const middle = sorted.length >> 1;
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

/** 평지에 비해 같은 속도로 달릴 때 드는 에너지의 배수 (Minetti 외, 2002). grade는 %. */
export function effort(grade) {
  const i = clamp(grade, -30, 30) / 100;
  return (155.4 * i ** 5 - 30.4 * i ** 4 - 43.3 * i ** 3 + 46.3 * i ** 2 + 19.5 * i + 3.6) / 3.6;
}

/** '5:30'(1km에 5분 30초)을 m/s로. 2:00에서 15:00 사이가 아니면 null. */
export function parsePace(text) {
  const found = text.trim().match(/^(\d{1,2})[:.](\d{2})$/);
  if (!found || Number(found[2]) >= 60) return null;
  const total = Number(found[1]) * 60 + Number(found[2]);
  return total >= 120 && total <= 900 ? 1000 / total : null;
}

/**
 * threshold는 역치 페이스의 속도 (m/s). 없으면 if와 tss가 null.
 * ngs는 경사 환산 속도를 30초 평균해 네제곱 평균 낸 값이다. 파워의 NP와 같은 방식이다.
 */
export function runIntensity(run, threshold) {
  const speed = perSecond(run, "flat_speed");
  const ngs = normalized(speed);
  const factor = ngs && threshold ? ngs / threshold : null;
  return { ngs, if: factor, tss: factor ? (speed.length / 3600) * factor ** 2 * 100 : null };
}

/** 입력한 역치 페이스보다 빠르게 1시간 넘게 달렸으면 true. */
export function thresholdTooSlow(run, threshold) {
  const { ngs } = runIntensity(run, null);
  return ngs !== null && sum(run.weight) >= 3600 && ngs > threshold;
}

/** 경사 환산 페이스로 나눈 존마다 머문 시간. 빠른 존부터. */
export function paceZones(run, threshold) {
  // GPS 속도는 1초마다 흔들려 그대로 나누면 양 끝 존이 부풀려진다
  const speed = centeredMean(perSecond(run, "flat_speed"), 7);
  const starts = PACE_ZONES.map(([, percent]) => (percent / 100) * threshold);
  const label = (i) => (
    i === PACE_ZONES.length - 1 ? `${pace(starts[i])}보다 빠름`
      : i === 0 ? `${pace(starts[1])}보다 느림` : `${pace(starts[i])}–${pace(starts[i + 1])}`
  );
  return countBands(speed, starts).map((count, i) => ({
    name: PACE_ZONES[i][0], range: label(i), seconds: count, share: speed.length ? count / speed.length : 0,
  })).reverse();
}

/** 거리(m)마다 가장 빨랐던 시간 (초): [[거리, 초], ...]. 멈춘 시간도 들어간다. */
export function bestEfforts(run, lengths = [400, 1000, 5000, 10000, 21097.5, 42195]) {
  const distance = [], arrive = [], leave = []; // 그 거리에 처음 닿은 때와 떠난 때
  run.distance.forEach((d, i) => {
    if (Number.isNaN(d)) return;
    if (d !== distance[distance.length - 1]) {
      distance.push(d);
      arrive.push(run.elapsed_s[i]);
      leave.push(0);
    }
    leave[leave.length - 1] = run.elapsed_s[i];
  });
  const result = [];
  for (const length of lengths) {
    let best = Infinity;
    for (let i = 0; distance[i] + length <= distance[distance.length - 1]; i++) {
      best = Math.min(best, interpolate(distance[i] + length, distance, arrive) - leave[i]);
    }
    if (best < Infinity) result.push([length, best]);
  }
  return result;
}

/** 이동 시간을 반으로 나눈 기록 번호 두 묶음. 이동 시간이 20분보다 짧으면 null. */
export function runHalves(run) {
  if (sum(run.weight) < 1200) return null;
  const isLate = secondHalf(run);
  const middle = isLate.indexOf(true);
  return [range(0, middle - 1), range(middle, isLate.length - 1)];
}

/** 심박 1회당 경사 환산 속도가 후반에 줄어든 비율 (%). */
export function runDecoupling(run, parts) {
  if (!parts) return null;
  const ratios = parts.map((rows) => {
    const both = rows.filter((i) => !Number.isNaN(run.heart_rate[i]) && !Number.isNaN(run.flat_speed[i]));
    const speed = average(run, run.flat_speed, both), beats = average(run, run.heart_rate, both);
    return speed && beats ? speed / beats : null;
  });
  return ratios[0] && ratios[1] ? (1 - ratios[1] / ratios[0]) * 100 : null;
}

/**
 * 달린 시간(걷기 제외)의 평균 주법. 케이던스가 없거나 10분보다 짧으면 null.
 * - cadence (spm), step_length (m), stance_time (ms), vertical_oscillation (cm): 기록이 없으면 null
 * - vertical_ratio: 상하 진폭 ÷ 보폭 (%)
 * - walking: 이동 시간 중 걸은 비율
 * - change: 비슷한 경사끼리 비교한 후반의 변화 (%). 겹치는 시간이 5분보다 짧으면 null
 */
export function runningForm(run) {
  const all = range(0, run.weight.length - 1);
  const rows = all.filter((i) => run.cadence[i] >= RUNNING_CADENCE && run.speed[i] >= 1.5 && run.weight[i] > 0);
  const time = seconds(run, rows);
  if (time < 600) return null;
  return {
    ...Object.fromEntries(FORM.map((name) => [name, average(run, run[name], rows)])),
    walking: 1 - time / seconds(run, all.filter((i) => !Number.isNaN(run.cadence[i]))),
    change: formChange(run, rows),
  };
}

function formChange(run, rows) {
  const isLate = secondHalf(run);
  const parts = [];
  for (let band = 0; band + 1 < GRADE_BANDS.length; band++) {
    const same = rows.filter((i) => bandOf(clamp(run.grade[i] || 0, -29.9, 30), GRADE_BANDS) === band);
    const before = same.filter((i) => !isLate[i]), after = same.filter((i) => isLate[i]);
    const shared = Math.min(seconds(run, before), seconds(run, after));
    if (shared >= MIN_SECONDS) parts.push({ before, after, shared });
  }
  const total = sum(parts.map((part) => part.shared));
  if (total < 300) return null;
  return Object.fromEntries(FORM.map((name) => {
    const changes = parts.map(({ before, after, shared }) => {
      const a = average(run, run[name], before), b = average(run, run[name], after);
      return a && b ? (b / a - 1) * 100 * shared : NaN;
    });
    const change = sum(changes) / total;
    return [name, Number.isNaN(change) ? null : change];
  }));
}

/** length(m)마다 나눈 구간. laps()의 값에 flat_speed (경사 환산 속도)를 더한다. */
export function runLaps(run, length = 1000) {
  const all = range(0, run.weight.length - 1);
  return laps(run, length).map((lap) => ({
    ...lap,
    flat_speed: average(run, run.flat_speed, all.filter((i) => run.distance[i] >= lap.start && run.distance[i] < lap.end)),
  }));
}

/** 오르막의 경사 환산 속도를 나머지 구간과 비교한 비율: ratio, climbs(오르막마다의 비율). */
export function climbEffort(run, climbs) {
  if (!climbs.length) return null;
  const uphill = new Set(climbs.flatMap((climb) => range(climb.first, climb.last)));
  const rest = range(0, run.weight.length - 1).filter((i) => !uphill.has(i));
  const base = average(run, run.flat_speed, rest), total = average(run, run.flat_speed, uphill);
  if (!base || !total || seconds(run, rest) < 600) return null;
  return {
    ratio: total / base,
    climbs: climbs.map((climb) => {
      const speed = average(run, run.flat_speed, range(climb.first, climb.last));
      return speed ? speed / base : null;
    }),
  };
}

export const assessRun = (run, { parts, drift, form, hills }) => [
  assessPacing(run, parts), assessForm(form), assessHills(hills), assessEndurance(run, drift),
];

function assessPacing(run, parts) {
  const area = "페이싱";
  if (!parts) return verdict(area, UNKNOWN, "이동 시간이 20분보다 짧습니다.");
  const [before, after] = parts.map((rows) => average(run, run.flat_speed, rows));
  if (!before || !after) return verdict(area, UNKNOWN, "속도 기록이 없습니다.");
  const slower = (1 - after / before) * 100;
  const reason = `경사 환산 페이스가 전반 ${pace(before)}, 후반 ${pace(after)}입니다.`;
  if (slower <= 3) return verdict(area, GOOD, reason);
  return verdict(area, slower > 8 ? POOR : FAIR, reason,
    `전반을 평지 기준 ${pace((before + after) / 2)} 정도로 시작해 후반까지 같은 페이스를 지켜보세요.`);
}

function assessForm(form) {
  const area = "주법";
  if (!form) return verdict(area, UNKNOWN, "10분 이상 달린 케이던스 기록이 있어야 합니다.");
  let reason = `평균 ${form.cadence.toFixed(0)}spm, 보폭 ${form.step_length.toFixed(2)}m입니다.`;
  const { change } = form;
  if (!change) {
    return verdict(area, UNKNOWN, `${reason} 전반과 후반에 비슷한 경사가 부족해 변화는 비교하지 않았습니다.`);
  }
  const signs = [];
  if (change.cadence <= -3) signs.push(`케이던스가 ${(-change.cadence).toFixed(0)}% 낮아졌`);
  if (change.stance_time >= 4) signs.push(`지면 접촉 시간이 ${change.stance_time.toFixed(0)}% 길어졌`);
  if (change.vertical_ratio >= 5) signs.push(`보폭 대비 상하 움직임이 ${change.vertical_ratio.toFixed(0)}% 커졌`);
  if (!signs.length) return verdict(area, GOOD, `${reason} 비슷한 경사에서 후반에도 자세가 유지됐습니다.`);
  reason += ` 비슷한 경사에서 후반에 ${signs.join("고, ")}습니다.`;
  const slower = change.speed !== null && change.speed <= -5;
  // 느려지면 케이던스와 접촉 시간도 저절로 바뀌므로 자세 탓으로 단정하지 않는다
  if (slower) reason += " 페이스도 함께 느려져, 자세만의 변화로 보기는 어렵습니다.";
  return verdict(area, signs.length > 1 && !slower ? POOR : FAIR, reason,
    "후반에는 보폭을 늘리기보다 짧고 빠른 걸음으로 케이던스를 지켜보세요.");
}

function assessHills(hills) {
  const area = "오르막";
  if (!hills) return verdict(area, UNKNOWN, "비교할 오르막이 없거나 평지와 내리막 기록이 부족합니다.");
  const change = (hills.ratio - 1) * 100;
  const size = Math.abs(change).toFixed(0);
  if (Math.abs(change) <= 10) return verdict(area, GOOD, `오르막의 힘 배분이 나머지 구간과 ${size}% 차이로 고릅니다.`);
  if (change < 0) {
    return verdict(area, FAIR, `오르막에서 나머지 구간보다 ${size}% 힘을 덜 썼습니다. 걸었거나 아껴 달린 구간입니다.`);
  }
  return verdict(area, change > 20 ? POOR : FAIR, `오르막에서 나머지 구간보다 ${size}% 더 힘을 썼습니다.`,
    "오르막에서는 페이스를 늦춰 숨이 평지와 비슷하게 유지되도록 달려보세요.");
}

function assessEndurance(run, drift) {
  const area = "지구력";
  if (drift === null) return verdict(area, UNKNOWN, "20분 이상 이동한 속도와 심박 기록이 모두 있어야 합니다.");
  if (sum(run.weight) < 2400) return verdict(area, UNKNOWN, "이동 시간이 40분보다 짧아 지구력을 평가하지 않습니다.");
  if (drift <= 5) {
    const change = drift >= 0.5 ? `${drift.toFixed(0)}%만 느려졌습니다` : "느려지지 않았습니다";
    return verdict(area, GOOD, `같은 심박으로 달리는 속도가 후반에 ${change}.`);
  }
  return verdict(area, drift > 10 ? POOR : FAIR,
    `같은 심박으로 달리는 속도가 후반에 ${drift.toFixed(0)}% 느려졌습니다. 5% 이하가 기준입니다.`,
    "편하게 대화할 수 있는 강도로 오래 달리는 날을 늘려보세요.");
}
