// 오르막과 내리막을 찾아 코스를 구간으로 나눈다.
import { elevationProfile, extent, interpolate, search } from "./num.js";
import { segment } from "./summary.js";

const STEP = 50; // m. 고도를 이 간격으로 다시 뽑아서 본다
const STEEP = 0.02; // 이 경사부터 오르막(내리막)
const CLIMB_GAIN = 25; // m. 이보다 낮은 오르막은 뺀다
const DESCENT_DROP = 40; // m
const MIN_LENGTH = 300; // m
const MIN_FLAT = 1000; // m. 오르막과 내리막 사이가 이보다 짧으면 평지로 따로 적지 않는다

/**
 * 평균 경사 2% 이상이고 25m 이상 오르는 구간.
 * segment()의 값에 start, end (m), height (m), grade, max_grade (%), vam (m/h),
 * first, last (기록 번호)를 더한다. max_grade는 200m 평균 경사의 최댓값이다.
 */
export const findClimbs = (track) => find(track, 1, CLIMB_GAIN);

/** 코스를 따라 순서대로 적은 오르막, 내리막, 평지, 정차. kind로 구분한다. */
export function course(track, climbs, stops) {
  const profile = elevationProfile(track);
  if (!longEnough(profile)) return [];
  const slopes = [
    ...climbs.map((climb) => ({ ...climb, kind: "오르막" })),
    ...find(track, -1, DESCENT_DROP).map((descent) => ({ ...descent, kind: "내리막" })),
  ].sort((a, b) => a.start - b.start);

  const result = [];
  let position = 0;
  for (const part of [...slopes, null]) {
    const flatEnd = part ? part.start : track.distance[track.distance.length - 1];
    if (flatEnd - position >= MIN_FLAT) result.push({ ...between(track, position, flatEnd), kind: "평지" });
    if (part) {
      result.push(part);
      position = Math.max(position, part.end);
    }
  }
  for (const stop of stops) {
    result.push({ kind: "정차", start: stop.distance, end: stop.distance, elapsed_time: stop.duration });
  }
  // 같은 지점이면 정차를 그 지점에서 시작하는 구간보다 먼저 적는다
  return result.sort((a, b) => a.start - b.start || (b.kind === "정차") - (a.kind === "정차"));
}

const longEnough = ({ distance }) => distance.length > 1 && distance[distance.length - 1] - distance[0] >= MIN_LENGTH;

function find(track, sign, minimum) {
  const profile = elevationProfile(track);
  if (!longEnough(profile)) return [];
  const grid = [];
  const end = profile.distance[profile.distance.length - 1];
  for (let d = profile.distance[0]; d < end + 1; d = profile.distance[0] + STEP * grid.length) grid.push(d);
  // 내리막은 뒤집어서 오르막처럼 찾는다
  const raw = grid.map((d) => sign * interpolate(d, profile.distance, profile.altitude));
  // 앞뒤 150m 평균으로 고도 잡음을 없앤다. 양 끝은 있는 값만 평균 낸다
  const height = raw.map((_, i) => mean(raw.slice(Math.max(i - 3, 0), i + 4)));
  const last = grid.length - 1;
  const grade = grid.map((_, i) => {
    const before = Math.max(i - 2, 0), after = Math.min(i + 2, last);
    return (height[after] - height[before]) / (grid[after] - grid[before]);
  });

  const result = [];
  for (let [start, stop] of join(height, runs(grade))) {
    while (start > 0 && grade[start - 1] >= STEEP * 0.75) start--;
    const ahead = height.slice(stop, stop + 4);
    stop += ahead.indexOf(extent(ahead)[1]);
    // 평균을 내면 양 끝이 번지므로, 평균 내지 않은 고도로 바닥과 정상을 다시 잡는다.
    // 1m 안쪽 차이는 같은 높이로 보아 정상의 평지나 거기서 쉰 시간이 섞이지 않게 한다.
    const foot = raw.slice(start, start + 6);
    const bottom = extent(foot)[0];
    start += foot.findLastIndex((value) => value <= bottom + 1);
    const fromTop = Math.max(stop - 5, start);
    const top = raw.slice(fromTop, stop + 1);
    const peak = extent(top)[1];
    stop = fromTop + top.findIndex((value) => value >= peak - 1);
    const previous = result[result.length - 1];
    if (previous && grid[start] < previous.end) start = search(grid, previous.end);
    const length = grid[stop] - grid[start];
    const gain = raw[stop] - raw[start];
    if (length < MIN_LENGTH || gain < minimum || gain / length < STEEP) continue;
    const part = between(track, grid[start], grid[stop]);
    part.height = sign * gain;
    part.grade = ((sign * gain) / length) * 100;
    part.max_grade = sign * extent(grade.slice(start, stop + 1))[1] * 100;
    part.vam = sign > 0 && part.moving_time ? gain / (part.moving_time / 3600) : null;
    result.push(part);
  }
  return result;
}

const mean = (values) => values.reduce((a, b) => a + b, 0) / values.length;

function runs(grade) {
  const result = [];
  grade.forEach((value, i) => {
    if (!(value >= STEEP)) return;
    if (i && grade[i - 1] >= STEEP) result[result.length - 1][1] = i;
    else result.push([i, i]);
  });
  return result;
}

/** 300m 안에 다시 오르고 그사이 10m 넘게 내려가지 않으면 한 오르막으로 본다. */
function join(height, parts) {
  const joined = [];
  for (const [start, end] of parts) {
    const previous = joined[joined.length - 1];
    if (previous) {
      const dip = height[previous[1]] - extent(height.slice(previous[1], start + 1))[0];
      if (start - previous[1] <= 6 && dip < 10) {
        previous[1] = end;
        continue;
      }
    }
    joined.push([start, end]);
  }
  return joined;
}

function between(track, start, end) {
  // 시작점과 끝점에 멈춰 있던 시간은 구간에 넣지 않는다
  const first = Math.max(search(track.distance, start, true) - 1, 0);
  const last = Math.max(search(track.distance, end) - 1, first);
  return { ...segment(track, first, last), start, end, first, last };
}
