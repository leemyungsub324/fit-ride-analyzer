// 속도와 케이던스로 어떤 기어를 썼는지 추정한다.
import { has, range } from "./num.js";

// 시마노 로드 카세트. 여기에 없는 것은 사용자가 톱니 수를 직접 적는다.
export const CASSETTES = {
  "11-30 (11단)": [11, 12, 13, 14, 15, 17, 19, 21, 24, 27, 30],
  "11-34 (11단)": [11, 13, 15, 17, 19, 21, 23, 25, 27, 30, 34],
  "11-30 (12단)": [11, 12, 13, 14, 15, 16, 17, 19, 21, 24, 27, 30],
  "11-34 (12단)": [11, 12, 13, 14, 15, 17, 19, 21, 24, 27, 30, 34],
};
export const TIRES = [23, 25, 28, 30, 32, 35, 38, 40, 45].map((width) => `700×${width}c`);
export const LOW_CADENCE = 60; // rpm. 오르막에서 이보다 느리면 무겁게 밟는 것으로 본다
const TOLERANCE = 0.04; // 기어비가 이보다 크게 어긋나면 변속 중이거나 헛도는 순간으로 보고 뺀다
const TARGET_CADENCE = 75; // rpm. 추천 기어를 고를 때 목표로 하는 오르막 케이던스
const LOW_SHARE = 0.2; // 느린 시간이 이 비율보다 적으면 케이던스를 유지한 것으로 본다

/** '50-34'나 '11, 12, 13'처럼 적은 톱니 수. 잘못 적었으면 빈 목록. */
export function parseTeeth(text) {
  const teeth = [...new Set((text.match(/\d+/g) ?? []).map(Number))];
  return teeth.every((t) => t >= 9 && t <= 70) ? teeth.sort((a, b) => a - b) : [];
}

/**
 * '700×30c'처럼 적은 타이어나 '2143'처럼 mm로 적은 둘레를 m로. 알 수 없으면 null.
 * 타이어는 림 지름 622mm에 폭을 두 번 더해 계산한다. 실제 둘레는 공기압과 체중에 따라 1% 정도 다르다.
 */
export function wheelCircumference(text) {
  const tire = text.trim().match(/^700\s*[xX×*]\s*(\d{2})\s*[cC]?$/);
  if (tire) return ((622 + 2 * Number(tire[1])) * Math.PI) / 1000;
  const length = Number(text.trim().match(/^(\d{4})\s*(mm)?$/)?.[1]);
  return length >= 1000 && length <= 3000 ? length / 1000 : null;
}

/** 기어비를 믿을 수 있을 만큼 페달을 돌린 기록만 speed ÷ 바퀴 회전으로 구한 기어비. 나머지는 NaN. */
function gearRatios(track, circumference) {
  const powered = has(track.power);
  return track.speed.map((speed, i) => {
    const turning = track.cadence[i] >= 30 && speed >= 1.2 && track.weight[i] > 0 && (!powered || track.power[i] >= 30);
    return turning ? speed / (track.cadence[i] / 60) / circumference : NaN;
  });
}

/** 기록마다 추정한 기어 [체인링, 스프라켓]. 페달을 돌리지 않았거나 맞는 기어가 없으면 null. */
export function assignGears(track, { rings, cogs, circumference }) {
  // 기어비가 같은 조합은 앞에 적은 것(큰 체인링)으로 센다
  const gears = [...rings].sort((a, b) => b - a).flatMap((ring) => cogs.map((cog) => [ring, cog]));
  return Array.from(gearRatios(track, circumference), (ratio) => {
    if (Number.isNaN(ratio)) return null;
    let best = gears[0];
    for (const gear of gears) {
      if (Math.abs(gear[0] / gear[1] - ratio) < Math.abs(best[0] / best[1] - ratio)) best = gear;
    }
    return Math.abs(best[0] / best[1] - ratio) / ratio < TOLERANCE ? best : null;
  });
}

/** 기어마다 쓴 시간: gear, ratio, seconds, share. 가벼운 기어부터. rows는 기록 번호. */
export function gearUsage(track, gears, rows) {
  const used = new Map();
  let total = 0;
  for (const i of rows) {
    if (!gears[i]) continue;
    used.set(gears[i], (used.get(gears[i]) ?? 0) + track.weight[i]);
    total += track.weight[i];
  }
  return [...used]
    .map(([gear, seconds]) => ({ gear, ratio: gear[0] / gear[1], seconds, share: seconds / total }))
    .sort((a, b) => a.ratio - b.ratio);
}

/**
 * 오르막에서 케이던스가 낮았던 이유가 기어 부족인지 가려낸다. 볼 기록이 없으면 null.
 * - climbs: 오르막마다 climbGears()의 값. 페달을 돌린 기록이 없으면 null
 * - total: 오르막 전체를 합친 값
 * - lowest: 가장 가벼운 기어 [체인링, 스프라켓]
 * - lowest_used: 그 기어를 쓴 적이 있는지. 없으면 실제로 달려 있는지 확신할 수 없다
 * - input_wrong: 입력한 기어로는 나올 수 없는 가벼운 기어비가 많은지
 */
export function diagnose(track, climbs, { rings, cogs, circumference, newCog }) {
  const ratios = gearRatios(track, circumference);
  const lowest = [Math.min(...rings), Math.max(...cogs)];
  const look = (rows) => {
    const turning = rows.filter((i) => !Number.isNaN(ratios[i]));
    return turning.length ? climbGears(track, ratios, turning, lowest, cogs, newCog) : null;
  };
  const parts = climbs.map((climb) => range(climb.first, climb.last));
  const total = look(parts.flat());
  if (!total) return null;
  let lowestSeconds = 0;
  ratios.forEach((ratio, i) => {
    if (Math.abs(ratio / (lowest[0] / lowest[1]) - 1) < TOLERANCE) lowestSeconds += track.weight[i];
  });
  return {
    climbs: parts.map(look), total, lowest, lowest_used: lowestSeconds >= 30, input_wrong: total.too_light > 0.1,
  };
}

/**
 * verdict는 유지(케이던스가 충분), 부족(가장 가벼운 기어로도 느림), 남음(더 가벼운 기어가 있었음).
 * advised는 케이던스가 낮았던 시간에 같은 속도로 75rpm에 가장 가까워지는 기어(작은 체인링 기준),
 * cadence_advised와 cadence_new는 그 기어나 newCog를 썼을 때의 케이던스다.
 * 이미 그보다 가벼운 기어였다면 그대로 둔다.
 */
function climbGears(track, ratios, rows, lowest, cogs, newCog) {
  const time = (list) => list.reduce((total, i) => total + track.weight[i], 0);
  const easiest = lowest[0] / lowest[1];
  const all = time(rows);
  const low = rows.filter((i) => track.cadence[i] < LOW_CADENCE);
  const lowSeconds = time(low);
  const share = lowSeconds / all;
  const atLowest = lowSeconds ? time(low.filter((i) => ratios[i] <= easiest * (1 + TOLERANCE))) / lowSeconds : 0;

  const shifted = (target) => {
    if (!lowSeconds) return null;
    const turns = low.reduce((sum, i) => sum + track.cadence[i] * Math.max(ratios[i] / target, 1) * track.weight[i], 0);
    return turns / lowSeconds;
  };
  // 차이가 같으면 더 가벼운 기어
  const options = [...cogs].reverse().map((cog) => ({ cog, cadence: shifted(lowest[0] / cog) }));
  const off = (option) => Math.abs(option.cadence - TARGET_CADENCE);
  const best = lowSeconds ? options.reduce((a, b) => (off(b) < off(a) ? b : a)) : null;
  return {
    verdict: share < LOW_SHARE ? "유지" : atLowest >= 0.5 ? "부족" : "남음",
    low_share: share,
    at_lowest_share: atLowest,
    low_cadence: shifted(Infinity),
    advised: best && [lowest[0], best.cog],
    cadence_advised: best && best.cadence,
    cadence_new: newCog ? shifted(lowest[0] / newCog) : null,
    too_light: time(rows.filter((i) => ratios[i] < easiest * (1 - TOLERANCE))) / all,
  };
}
