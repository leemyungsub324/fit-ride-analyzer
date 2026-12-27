// 토크와 케이던스로 페달링 스타일을 본다.
import { average, bandOf, range, secondHalf, seconds, sum } from "./num.js";

const HEAVY_CADENCE = 70; // rpm. 이보다 느리면서 힘을 많이 쓰면 무겁게 밟는 것으로 본다
const LIGHT_CADENCE = 85; // rpm. 이 이상이면 가볍게 돌리는 것으로 본다
const CADENCE_BANDS = [30, 60, 70, 80, 90, 100];
const GRADE_BANDS = [-1, 1, 3, 6, 25]; // %. 내리막은 전반과 후반을 비교할 때 쓰지 않는다
const MIN_SECONDS = 120; // 비교하려면 경사대마다 전반과 후반에 이만큼은 있어야 한다
const angular = (cadence) => (cadence * 2 * Math.PI) / 60;

/** 페달을 돌리는 동안의 평균 토크 (Nm). 파워나 케이던스가 없으면 NaN. */
export const torque = (track) => track.power.map((power, i) => (
  power > 0 && track.cadence[i] >= 30 && track.weight[i] > 0 ? power / angular(track.cadence[i]) : NaN
));

/**
 * 파워와 케이던스가 모두 있어야 한다. 페달을 돌린 시간이 10분보다 짧으면 null.
 * - torque, cadence: 페달을 돌린 시간의 평균
 * - heavy: 70rpm 미만이고 FTP 75%(모르면 평균 파워)를 70rpm으로 낼 때보다 토크가 큰 비율
 * - light: 85rpm 이상인 비율
 * - coasting: 이동 중 페달을 멈춘 비율
 * - bands: 케이던스대마다 쓴 시간과 평균 토크
 * - change: 같은 경사대끼리 비교한 후반의 변화. change() 참고
 */
export function style(track, ftp) {
  const force = torque(track);
  const { cadence, power } = track;
  const rows = range(0, force.length - 1).filter((i) => !Number.isNaN(force[i]));
  const time = (test) => seconds(track, rows.filter(test));
  const total = time(() => true);
  if (total < 600) return null;
  const heavyTorque = (ftp ? 0.75 * ftp : average(track, power, rows)) / angular(HEAVY_CADENCE);
  const all = range(0, force.length - 1);
  const stopped = seconds(track, all.filter((i) => cadence[i] === 0 && !(power[i] > 0)));
  return {
    torque: average(track, force, rows),
    cadence: average(track, cadence, rows),
    heavy: time((i) => cadence[i] < HEAVY_CADENCE && force[i] >= heavyTorque) / total,
    light: time((i) => cadence[i] >= LIGHT_CADENCE) / total,
    coasting: stopped / seconds(track, all),
    bands: CADENCE_BANDS.map((low, b) => {
      const high = CADENCE_BANDS[b + 1] ?? Infinity;
      const band = rows.filter((i) => cadence[i] >= low && cadence[i] < high);
      const spent = seconds(track, band);
      return { low, high, seconds: spent, share: spent / total, torque: average(track, force, band) };
    }),
    change: change(track, force, rows),
  };
}

/**
 * 후반 - 전반의 케이던스(rpm), 토크(Nm), 파워(W).
 * 코스가 달라서 생긴 차이를 줄이려고 경사대마다 비교한 뒤, 겹치는 시간으로 평균 낸다.
 * 겹치는 시간이 10분보다 짧으면 null.
 */
function change(track, force, rows) {
  const isLate = secondHalf(track);
  const columns = { cadence: track.cadence, torque: force, power: track.power };
  const parts = [];
  for (let band = 0; band + 1 < GRADE_BANDS.length; band++) {
    const same = rows.filter((i) => bandOf(track.grade[i], GRADE_BANDS) === band);
    const before = same.filter((i) => !isLate[i]), after = same.filter((i) => isLate[i]);
    const shared = Math.min(seconds(track, before), seconds(track, after));
    if (shared >= MIN_SECONDS) parts.push({ before, after, shared });
  }
  const total = sum(parts.map((part) => part.shared));
  if (total < 600) return null;
  return Object.fromEntries(Object.entries(columns).map(([name, column]) => [
    name,
    sum(parts.map(({ before, after, shared }) => (
      (average(track, column, after) - average(track, column, before)) * shared
    ))) / total,
  ]));
}

/**
 * 페달을 밟는 동안의 오른발 비율 (%): right, first, second.
 * 기록이 10분보다 짧거나 값이 늘 같으면(한쪽만 재는 파워미터) null.
 */
export function balance(track) {
  const right = track.right_balance;
  const rows = range(0, right.length - 1).filter(
    (i) => right[i] >= 1 && right[i] <= 99 && track.power[i] > 0 && track.weight[i] > 0,
  );
  if (seconds(track, rows) < 600 || rows.every((i) => right[i] === right[rows[0]])) return null;
  const isLate = secondHalf(track);
  return {
    right: average(track, right, rows),
    first: average(track, right, rows.filter((i) => !isLate[i])),
    second: average(track, right, rows.filter((i) => isLate[i])),
  };
}
