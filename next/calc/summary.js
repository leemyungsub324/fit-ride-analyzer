// 전체 요약, 거리별 랩, 정차 구간.
import { average, extent, known, range } from "./num.js";

const LONG_STOP = 90; // 초

/** 알 수 없는 값은 null. 단위: m, 초, m/s, W, bpm, rpm, kcal. 평균은 이동 시간 기준이다. */
export function summarize(track, totals = {}) {
  const summary = segment(track, 0, track.dt.length - 1);
  summary.ascent = totals.total_ascent ?? summary.ascent;
  summary.descent = totals.total_descent ?? summary.descent;
  summary.calories = totals.total_calories ?? null;
  return summary;
}

/** first번째부터 last번째 기록까지의 요약. 파워 평균은 0W를 포함하고, 케이던스 평균은 0을 뺀다. */
export function segment(track, first, last) {
  // 다음 구간의 첫 기록까지 보아야 거리와 고도 차이가 빠지지 않는다
  const next = Math.min(last + 1, track.dt.length - 1);
  const rows = range(first, last);
  let moving = 0, elapsed = 0;
  for (const i of rows) {
    elapsed += track.dt[i];
    if (track.moving[i]) moving += track.dt[i];
  }
  const change = (column) => known(column[next] - column[first]);
  const distance = change(track.distance);
  return {
    distance,
    moving_time: moving,
    elapsed_time: elapsed,
    ascent: change(track.ascent),
    descent: change(track.descent),
    avg_speed: moving > 0 && distance !== null ? distance / moving : null,
    max_speed: known(extent(track.speed.subarray(first, next + 1))[1]),
    avg_power: average(track, track.power, rows),
    avg_heart_rate: average(track, track.heart_rate, rows),
    avg_cadence: average(track, track.cadence, rows.filter((i) => track.cadence[i] > 0)),
  };
}

/** 한 열의 min, avg, max. 평균은 이동 시간 기준. 기록이 없으면 모두 null. */
export function valueRange(track, name, skipZero = false) {
  const values = skipZero ? track[name].map((value) => (value > 0 ? value : NaN)) : track[name];
  const [min, max] = extent(values);
  return { min: known(min), avg: average(track, values), max: known(max) };
}

/** length(m)마다 나눈 구간. 거리를 모르면 빈 목록. */
export function laps(track, length = 5000) {
  const { distance } = track;
  const total = distance[distance.length - 1];
  if (!(total > 0)) return [];
  const count = Math.ceil(total / length);
  const result = [];
  let first = 0;
  for (let i = 0; i < distance.length; i++) {
    const lap = (row) => Math.min(Math.floor(distance[row] / length), count - 1);
    if (i + 1 < distance.length && lap(i + 1) === lap(i)) continue;
    const n = lap(i);
    result.push({ ...segment(track, first, i), start: n * length, end: Math.min((n + 1) * length, total) });
    first = i + 1;
  }
  return result;
}

/** minimum초 이상 멈춘 곳: elapsed_s, duration, distance, latitude, longitude. */
export function stops(track, minimum = LONG_STOP) {
  const result = [];
  let stop = null;
  // 마지막 줄은 다음 기록이 없으니 뺀다
  for (let i = 0; i + 1 < track.dt.length; i++) {
    if (track.moving[i]) {
      stop = null;
      continue;
    }
    if (!stop) {
      stop = { elapsed_s: track.elapsed_s[i], duration: 0, distance: null, latitude: null, longitude: null };
      result.push(stop);
    }
    stop.duration += track.dt[i];
    for (const name of ["distance", "latitude", "longitude"]) stop[name] ??= known(track[name][i]);
  }
  return result.filter((found) => found.duration >= minimum);
}
