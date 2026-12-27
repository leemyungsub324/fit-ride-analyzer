// NP, IF, TSS, 최대 평균값, 존처럼 강도를 나타내는 값.
import { extent, rollingMean, sum } from "./num.js";

export const BEST_DURATIONS = [5, 10, 20, 30, 60, 120, 300, 600, 1200, 2400, 3600, 5400, 7200, 10800, 14400];

// [이름, 아래 경계 %]. 경계값 자체는 아래 존에 들어간다. 예: 역치는 FTP의 90% 초과 105% 이하
export const POWER_ZONES = [
  ["회복", 0], ["지구력", 55], ["템포", 75], ["역치", 90], ["VO₂ 맥스", 105], ["무산소", 120], ["신경근", 150],
];
export const HEART_RATE_ZONES = [
  ["휴식", 0], ["가벼운 운동", 50], ["지방 연소", 60], ["유산소", 70], ["역치", 80], ["최대", 90],
];

export const mean = (values) => (values.length ? sum(values) / values.length : null);

/** 이동 중인 시간만 이어 붙인 1초 간격 값. 정차한 시간은 빠진다. first, last는 기록 번호. */
export function perSecond(track, name, first = 0, last = track.weight.length - 1) {
  const result = [];
  for (let i = first; i <= last; i++) {
    const value = track[name][i];
    if (Number.isNaN(value)) continue;
    for (let s = Math.round(track.weight[i]); s > 0; s--) result.push(value);
  }
  return result;
}

/** 30초 이동 평균을 네제곱해 평균 낸 값의 네제곱근. 30초보다 짧으면 null. */
export function normalized(values) {
  if (values.length < 30) return null;
  return mean(rollingMean(values, 30).map((value) => value ** 4)) ** 0.25;
}

/** 알 수 없는 값은 null. ftp가 없으면 IF와 TSS, weight가 없으면 W/kg이 null이다. */
export function intensity(track, ftp, weight) {
  const power = perSecond(track, "power");
  const average = mean(power);
  const heartRate = mean(perSecond(track, "heart_rate"));
  const np = normalized(power);
  const factor = np && ftp ? np / ftp : null;
  return {
    np,
    if: factor,
    tss: factor ? (power.length / 3600) * factor ** 2 * 100 : null,
    vi: np && average ? np / average : null,
    ef: np && heartRate ? np / heartRate : null,
    work: power.length ? sum(power) / 1000 : null,
    avg_wkg: average && weight ? average / weight : null,
  };
}

/** 지속 시간(초)마다 가장 높은 평균: [[초, 값], ...]. 기록보다 긴 시간은 뺀다. */
export function bestAverages(values, durations = BEST_DURATIONS) {
  return durations.filter((d) => d <= values.length).map((d) => [d, extent(rollingMean(values, d))[1]]);
}

/** reference(FTP나 최대 심박)의 %로 나눈 존마다 머문 시간. 높은 존부터. */
export function zones(values, reference, table) {
  // 존마다 가장 작은 정수값. 예: FTP 130의 55%는 71.5라서 지구력은 72W부터
  const starts = table.map(([, percent]) => (percent ? Math.floor((percent * reference) / 100) + 1 : 0));
  const label = (i) => (i === table.length - 1 ? `${starts[i]} 이상` : `${starts[i]}–${starts[i + 1] - 1}`);
  return countBands(values, starts).map((count, i) => ({
    name: table[i][0], range: label(i), seconds: count, share: values.length ? count / values.length : 0,
  })).reverse();
}

/** starts[i] 이상 starts[i+1] 미만인 값의 개수. */
export function countBands(values, starts) {
  const counts = starts.map(() => 0);
  for (const value of values) {
    const band = starts.findLastIndex((start) => value >= start);
    if (band >= 0) counts[band]++;
  }
  return counts;
}
