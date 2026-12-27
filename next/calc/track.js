// 기록 한 줄마다 거리, 이동 여부, 누적 상승을 붙인다. 요약과 랩 계산이 함께 쓴다.
import { cumsum, elevationProfile, has, interpolate } from "./num.js";

export const GAP_SECONDS = 10; // 기록 간격이 이보다 길면 정차나 일시정지로 본다
const MOVING_SPEED = 0.5; // m/s. 이보다 느리고 페달도 멈췄으면 정차로 본다
const CLIMB_NOISE = 3; // m. 이보다 작은 고도 변화는 센서 잡음으로 본다
const SENSORS = [
  "power", "cadence", "left_smoothness", "right_smoothness", "stance_time", "vertical_oscillation", "step_length",
];

/**
 * records에 아래 열을 더한다.
 * - distance: 빈 값을 채우고 줄어들지 않게 고친 누적 거리 (m). 알 수 없으면 NaN
 * - dt: 다음 기록까지의 시간 (초). 마지막은 0
 * - moving: 다음 기록까지 이동 중이었는지 (0이나 1)
 * - weight: 평균을 낼 때의 비중 (초). 정차 중이거나 기록이 끊긴 구간은 0
 * - grade: 기기 기록이 없으면 고도와 거리로 계산한 경사도 (%)
 * - SENSORS: 0만 들어 있으면 센서가 없는 것으로 보고 NaN으로 바꾼다
 * - ascent, descent: 누적 상승, 하강 (m). 고도가 없으면 NaN
 */
export function buildTrack(records) {
  const track = { ...records };
  const n = track.elapsed_s.length;
  for (const name of SENSORS) {
    if (!track[name].some((value) => value > 0)) track[name] = new Float64Array(n).fill(NaN);
  }
  track.dt = track.elapsed_s.map((t, i) => (i + 1 < n ? track.elapsed_s[i + 1] - t : 0));
  track.distance = cleanDistance(track);

  const { dt, distance, power, cadence } = track;
  const stepSpeed = dt.map((step, i) => (step > 0 ? (distance[i + 1] - distance[i]) / step : NaN));
  const speed = track.speed.map((value, i) => (Number.isNaN(value) ? stepSpeed[i] : value));
  const pedaling = (i) => power[i] > 0 || cadence[i] > 0;
  const unknown = !has(speed) && !dt.some((_, i) => pedaling(i));
  track.moving = dt.map((step, i) => {
    const gap = step > GAP_SECONDS;
    if (!(step > 0)) return 0;
    if (unknown) return gap ? 0 : 1; // 움직임을 알 수 있는 값이 없으면 기록 중인 시간을 이동으로 본다
    // 기록이 끊긴 동안은 그 직전 속도가 아니라 실제로 늘어난 거리로 판단한다
    return (gap ? stepSpeed[i] > MOVING_SPEED : speed[i] > MOVING_SPEED || pedaling(i)) ? 1 : 0;
  });
  track.weight = dt.map((step, i) => (track.moving[i] && step <= GAP_SECONDS ? step : 0));
  [track.ascent, track.descent] = cumulativeClimb(track.altitude);
  if (!has(track.grade)) track.grade = gradeFromAltitude(track);
  return track;
}

/** 앞뒤 50m, 모두 100m 구간의 평균 경사도. */
function gradeFromAltitude(track) {
  const { distance, altitude } = elevationProfile(track);
  const end = distance[distance.length - 1];
  if (distance.length < 2 || end < 100) return track.grade;
  return track.distance.map((d) => {
    const ahead = Math.min(d + 50, end), behind = Math.max(d - 50, distance[0]);
    const rise = interpolate(ahead, distance, altitude) - interpolate(behind, distance, altitude);
    return (rise / (ahead - behind)) * 100;
  });
}

function cleanDistance(track) {
  if (has(track.distance)) {
    let last = 0;
    return track.distance.map((d) => (last = d > last ? d : last));
  }
  if (!has(track.speed)) return track.distance;
  const steps = track.dt.map((step, i) => (step <= GAP_SECONDS ? (track.speed[i] || 0) * step : 0));
  const total = cumsum(steps);
  return total.map((_, i) => (i ? total[i - 1] : 0));
}

/** CLIMB_NOISE보다 크게 방향이 바뀔 때만 오르막과 내리막을 나눠 더한다. */
function cumulativeClimb(altitude) {
  if (!has(altitude)) return [altitude, altitude];
  let last = altitude.find((value) => !Number.isNaN(value));
  const height = altitude.map((value) => (last = Number.isNaN(value) ? last : value));

  // 꺾이는 지점(골짜기와 봉우리)을 찾는다
  const pivots = [0];
  let low = 0, high = 0, direction = 0;
  height.forEach((value, i) => {
    if (value < height[low]) low = i;
    if (value > height[high]) high = i;
    if (direction >= 0 && height[high] - value >= CLIMB_NOISE) {
      pivots.push(high);
      direction = -1;
      low = i;
    } else if (direction <= 0 && value - height[low] >= CLIMB_NOISE) {
      pivots.push(low);
      direction = 1;
      high = i;
    }
  });
  if (direction) pivots.push(direction > 0 ? high : low);

  const up = new Float64Array(height.length), down = new Float64Array(height.length);
  for (let p = 0; p + 1 < pivots.length; p++) {
    const [start, end] = [pivots[p], pivots[p + 1]];
    const rising = height[end] > height[start];
    let reached = height[start];
    for (let i = start + 1; i <= end; i++) {
      const next = rising ? Math.max(reached, height[i]) : Math.min(reached, height[i]);
      (rising ? up : down)[i] = Math.abs(next - reached);
      reached = next;
    }
  }
  return [cumsum(up), cumsum(down)];
}

