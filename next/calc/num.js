// 배열 계산 도구. 열은 Float64Array이고 없는 값은 NaN이다. 숫자 하나를 알 수 없으면 null이다.

export const known = (value) => (value === undefined || Number.isNaN(value) ? null : value);
export const has = (column) => column.some((value) => !Number.isNaN(value));
export const range = (first, last) => Array.from({ length: Math.max(last - first + 1, 0) }, (_, i) => first + i);
export const sum = (values) => values.reduce((total, value) => total + value, 0);
export const clamp = (value, low, high) => Math.min(Math.max(value, low), high);

/** NaN을 뺀 [최솟값, 최댓값]. 값이 없으면 [NaN, NaN]. 긴 배열도 되도록 Math.max(...)를 쓰지 않는다. */
export function extent(values) {
  let low = NaN, high = NaN;
  for (const value of values) {
    if (!(value >= low)) low = Number.isNaN(value) ? low : value;
    if (!(value <= high)) high = Number.isNaN(value) ? high : value;
  }
  return [low, high];
}

export function cumsum(values) {
  const result = new Float64Array(values.length);
  let total = 0;
  for (let i = 0; i < values.length; i++) result[i] = total += values[i];
  return result;
}

/** track.weight(이동한 시간)로 가중한 평균. rows는 기록 번호. 값이 있는 기록이 없으면 null. */
export function average(track, column, rows) {
  let total = 0, seconds = 0;
  const { weight } = track;
  for (const i of rows ?? weight.keys()) {
    if (Number.isNaN(column[i])) continue;
    total += column[i] * weight[i];
    seconds += weight[i];
  }
  return seconds > 0 ? total / seconds : null;
}

export function seconds(track, rows) {
  let total = 0;
  for (const i of rows) total += track.weight[i];
  return total;
}

/** 길이 window의 이동 평균. 결과는 window - 1만큼 짧다. */
export function rollingMean(values, window) {
  const result = new Float64Array(Math.max(values.length - window + 1, 0));
  let total = 0;
  for (let i = 0; i < values.length; i++) {
    total += values[i];
    if (i >= window) total -= values[i - window];
    if (i >= window - 1) result[i - window + 1] = total / window;
  }
  return result;
}

/** 앞뒤 half개까지의 평균. 양 끝은 있는 값만, NaN은 빼고 평균 낸다. */
export function centeredMean(values, half) {
  return Float64Array.from(values, (_, i) => {
    let total = 0, count = 0;
    for (let j = Math.max(i - half, 0); j <= Math.min(i + half, values.length - 1); j++) {
      if (Number.isNaN(values[j])) continue;
      total += values[j];
      count++;
    }
    return count ? total / count : NaN;
  });
}

/** 정렬된 배열에서 value 이상인 첫 위치. after가 참이면 value보다 큰 첫 위치. */
export function search(sorted, value, after = false) {
  let low = 0, high = sorted.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (sorted[middle] < value || (after && sorted[middle] === value)) low = middle + 1;
    else high = middle;
  }
  return low;
}

/** xs, ys를 잇는 선에서 x의 값. 범위 밖은 양 끝 값. */
export function interpolate(x, xs, ys) {
  const next = search(xs, x);
  if (next === 0) return ys[0];
  if (next === xs.length) return ys[next - 1];
  const share = (x - xs[next - 1]) / (xs[next] - xs[next - 1]);
  return ys[next - 1] + share * (ys[next] - ys[next - 1]);
}

/** 거리마다의 고도 {distance, altitude}. 같은 거리에 머문 기록은 평균 낸다. */
export function elevationProfile(track) {
  const distance = [], altitude = [];
  let count = 0;
  for (let i = 0; i < track.distance.length; i++) {
    const d = track.distance[i], a = track.altitude[i];
    if (Number.isNaN(d) || Number.isNaN(a)) continue;
    const last = distance.length - 1;
    if (distance[last] === d) {
      count++;
      altitude[last] += (a - altitude[last]) / count;
    } else {
      distance.push(d);
      altitude.push(a);
      count = 1;
    }
  }
  return { distance, altitude };
}

/** value가 들어가는 (edges[i], edges[i+1]] 구간의 번호. 없으면 -1. */
export function bandOf(value, edges) {
  for (let i = 0; i + 1 < edges.length; i++) if (value > edges[i] && value <= edges[i + 1]) return i;
  return -1;
}

/** 기록마다 이동 시간의 후반인지. */
export function secondHalf(track) {
  const moving = cumsum(track.weight);
  const middle = moving[moving.length - 1] / 2;
  return Array.from(moving, (value) => value > middle);
}

/** NaN을 뺀 값의 분위수. share는 0에서 1. 값이 없으면 NaN. */
export function quantile(values, share) {
  const sorted = Float64Array.from(values.filter((value) => !Number.isNaN(value))).sort();
  const position = (sorted.length - 1) * share;
  const below = sorted[Math.floor(position)];
  return sorted.length ? below + (sorted[Math.ceil(position)] - below) * (position % 1) : NaN;
}
