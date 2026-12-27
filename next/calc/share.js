// 공유 이미지에 넣을 경로와 수치를 고른다. 그리기는 share.js가 한다.
import { clock, pace, text } from "./format.js";
import { extent } from "./num.js";
import { mercator, routePoints } from "./series.js";

export const HIDE_RADIUS = 500; // m. 집이나 직장이 드러나지 않게 출발점과 도착점 둘레를 이만큼 지운다

/** 두 곳 사이의 거리 (m). 수 km 안에서만 쓴다. */
function apart(a, b) {
  const north = (a.latitude - b.latitude) * 111195;
  const east = (a.longitude - b.longitude) * 111195 * Math.cos((a.latitude * Math.PI) / 180);
  return Math.hypot(north, east);
}

/**
 * 그릴 선들: [[점, 점, ...], ...]. hideEnds면 출발점과 도착점에서 HIDE_RADIUS 안의 점을 모두 뺀다.
 * 앞뒤만 자르지 않고 둘레를 지우는 것은, 중간에 다시 지나가도 그 자리가 드러나지 않게 하려는 것이다.
 */
export function routeLines(track, hideEnds) {
  const points = routePoints(track);
  const ends = hideEnds && points.length ? [points[0], points.at(-1)] : [];
  const lines = [];
  let line = null;
  for (const point of points) {
    if (ends.some((end) => apart(point, end) < HIDE_RADIUS)) {
      line = null;
      continue;
    }
    if (!line) lines.push(line = []);
    line.push(point);
  }
  return lines.filter((found) => found.length > 1);
}

/** 선들을 상자 {x, y, width, height} 가운데에 비율을 지켜 맞춘 화면 좌표. */
export function fitLines(lines, box) {
  const flat = lines.map((line) => line.map(mercator));
  const all = flat.flat();
  const [west, east] = extent(all.map(([x]) => x)), [north, south] = extent(all.map(([, y]) => y));
  const scale = Math.min(box.width / (east - west || 1e-9), box.height / (south - north || 1e-9));
  return flat.map((line) => line.map(([x, y]) => [
    box.x + box.width / 2 + (x - (west + east) / 2) * scale,
    box.y + box.height / 2 + (y - (north + south) / 2) * scale,
  ]));
}

/** 이미지에 넣을 수 있는 수치 [이름, 값, 단위]. 기록이 없는 것은 뺀다. 앞에 있는 것이 먼저 보인다. */
export function figures(summary, running) {
  const time = ["이동 시간", clock(summary.moving_time), ""];
  const climb = ["획득고도", text(summary.ascent), "m"];
  const heart = ["평균 심박", text(summary.avg_heart_rate), "bpm"];
  const power = ["평균 파워", text(summary.avg_power), "W"];
  const calories = ["열량", text(summary.calories), "kcal"];
  const all = running
    ? [time, ["평균 페이스", pace(summary.avg_speed), "/km"], climb, heart, ["케이던스", text(summary.avg_cadence), "spm"], power, calories]
    : [time, climb, ["평균 속도", text(summary.avg_speed, 1, 3.6), "km/h"], power, heart, ["케이던스", text(summary.avg_cadence), "rpm"], calories];
  return all.filter(([, value]) => value !== "–");
}
