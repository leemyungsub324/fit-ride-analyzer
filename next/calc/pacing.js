// 전반과 후반 비교, 파워-심박 디커플링, 오르막 페이싱.
import { bestAverages, mean, normalized, perSecond } from "./intensity.js";
import { cumsum, search, secondHalf } from "./num.js";
import { segment } from "./summary.js";

const MINIMUM = 1200; // 초. 이보다 짧게 움직였으면 전후반을 나눠도 의미가 없다

/**
 * 이동 시간을 반으로 나눈 두 구간. 이동 시간이 20분보다 짧으면 null.
 * segment()의 값에 start, end (m), np, power_per_beat (W/bpm)를 더한다.
 */
export function halves(track) {
  const moving = cumsum(track.dt.map((step, i) => (track.moving[i] ? step : 0)));
  const last = moving.length - 1;
  if (moving[last] < MINIMUM) return null;
  const middle = search(moving, moving[last] / 2);
  return [[0, middle], [middle + 1, last]].map(([first, end]) => ({
    ...segment(track, first, end),
    start: track.distance[first],
    end: track.distance[end],
    np: normalized(perSecond(track, "power", first, end)),
    power_per_beat: powerPerBeat(track, first, end),
  }));
}

/** 전반보다 후반에 심박 1회당 파워가 줄어든 비율 (%). 늘었으면 음수. */
export function decoupling(parts) {
  if (!parts) return null;
  const [before, after] = parts.map((part) => part.power_per_beat);
  return before && after ? (1 - after / before) * 100 : null;
}

/** 1시간 넘게 FTP보다 높은 NP로 탔거나 20분 최대 파워의 95%가 FTP보다 높으면 true. */
export function ftpTooLow(track, ftp) {
  const power = perSecond(track, "power");
  const np = normalized(power);
  if (np === null) return false;
  const best = bestAverages(power, [1200])[0]?.[1] ?? 0;
  return (power.length >= 3600 && np > ftp) || best * 0.95 > ftp;
}

/** 긴 라이딩의 초반 오르막에서 무리하지 않는 강도 (FTP 대비). 오래 오를수록 낮다. */
const limit = (seconds) => (seconds < 300 ? 1.1 : seconds < 1200 ? 1 : 0.95);

/**
 * 오르막마다의 강도와, 초반 오르막에 비해 뒤쪽 오르막의 파워가 얼마나 줄었는지.
 * 파워가 기록된 오르막이 없으면 null.
 * - climbs: number, late(이동 시간의 후반에 시작), power, intensity(FTP 대비),
 *   over(limit보다 셌는지), fade(그 오르막 안에서 후반 파워 변화 %)
 * - drop: 전반 오르막보다 후반 오르막의 평균 파워가 줄어든 비율 (%). 한쪽이 없으면 null
 */
export function climbPacing(track, climbs, ftp) {
  const isLate = secondHalf(track);
  const rows = [];
  climbs.forEach((climb, i) => {
    const power = perSecond(track, "power", climb.first, climb.last);
    if (power.length < 60) return;
    const half = Math.floor(power.length / 2);
    const before = mean(power.slice(0, half)), after = mean(power.slice(half));
    const average = mean(power);
    const ratio = ftp ? average / ftp : null;
    rows.push({
      number: i + 1,
      late: isLate[climb.first],
      seconds: power.length,
      power: average,
      intensity: ratio,
      limit: limit(power.length),
      over: ratio !== null && ratio > limit(power.length),
      fade: before ? (after / before - 1) * 100 : null,
    });
  });
  if (!rows.length) return null;
  const [early, late] = [false, true].map((side) => {
    const part = rows.filter((row) => row.late === side);
    const time = part.reduce((total, row) => total + row.seconds, 0);
    return time ? part.reduce((total, row) => total + row.power * row.seconds, 0) / time : null;
  });
  return { climbs: rows, early, late, drop: early && late !== null ? (1 - late / early) * 100 : null };
}

function powerPerBeat(track, first, last) {
  // 심박계가 늦게 잡힌 라이딩에서 어긋나지 않게 둘 다 기록된 시간만 쓴다
  let work = 0, beats = 0;
  for (let i = first; i <= last; i++) {
    const power = track.power[i], heartRate = track.heart_rate[i];
    if (Number.isNaN(power) || Number.isNaN(heartRate)) continue;
    work += power * track.weight[i];
    beats += heartRate * track.weight[i];
  }
  return beats ? work / beats : null;
}
