// 그래프와 지도에 그릴 점을 만든다. 계산용이 아니라 화면 표시용이다.
import { GAP_SECONDS } from "./track.js";

const MAX_POINTS = 1500;

/** 긴 기록을 구간 평균으로 줄인 {elapsed_s, distance, value} 목록. 기록이 끊긴 곳에는 value가 NaN인 점을 넣는다. */
export function chartSeries(track, column) {
  const { elapsed_s: elapsed, distance } = track;
  const n = elapsed.length;
  const width = Math.max(1, Math.ceil(elapsed[n - 1] / MAX_POINTS));
  const result = [];
  let total = 0, count = 0;
  for (let i = 0; i < n; i++) {
    const gap = i > 0 && elapsed[i] - elapsed[i - 1] > GAP_SECONDS;
    if (gap) result.push({ elapsed_s: elapsed[i - 1] + 0.5, distance: distance[i - 1], value: NaN });
    if (i === 0 || gap || Math.floor(elapsed[i] / width) !== Math.floor(elapsed[i - 1] / width)) {
      result.push({ elapsed_s: elapsed[i], distance: distance[i], value: NaN });
      total = count = 0;
    }
    if (Number.isNaN(column[i])) continue;
    total += column[i];
    count++;
    result[result.length - 1].value = total / count;
  }
  return result;
}

/** 지도에 그릴 점. 위치는 구간의 첫 값, 나머지는 구간 평균이다. 위치가 없는 구간은 뺀다. */
export function routePoints(track) {
  const width = Math.max(1, Math.ceil(track.elapsed_s[track.elapsed_s.length - 1] / MAX_POINTS));
  const names = ["speed", "power", "heart_rate", "altitude"];
  const result = [];
  let bin = null, totals;
  for (let i = 0; i < track.elapsed_s.length; i++) {
    const next = Math.floor(track.elapsed_s[i] / width);
    if (next !== bin) {
      bin = next;
      totals = Object.fromEntries(names.map((name) => [name, [0, 0]]));
      result.push({
        elapsed_s: track.elapsed_s[i], distance: track.distance[i], latitude: NaN, longitude: NaN,
        speed: NaN, power: NaN, heart_rate: NaN, altitude: NaN,
      });
    }
    const point = result[result.length - 1];
    if (Number.isNaN(point.latitude)) point.latitude = track.latitude[i];
    if (Number.isNaN(point.longitude)) point.longitude = track.longitude[i];
    for (const name of names) {
      const value = track[name][i];
      if (Number.isNaN(value)) continue;
      totals[name][0] += value;
      totals[name][1]++;
      point[name] = totals[name][0] / totals[name][1];
    }
  }
  return result.filter((point) => !Number.isNaN(point.latitude) && !Number.isNaN(point.longitude));
}

/** 메르카토르 도법으로 편 [x, y]. 북쪽이 작은 y다. 단위는 없고 가로세로 비율만 맞다. */
export const mercator = ({ latitude, longitude }) => [
  (longitude * Math.PI) / 180, -Math.log(Math.tan(Math.PI / 4 + (latitude * Math.PI) / 360)),
];
