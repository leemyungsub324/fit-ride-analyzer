// SVG 그래프. 계산은 calc/에서 끝난 값을 받는다.
import { clock, duration, pace, text } from "./calc/format.js";
import { centeredMean, clamp, extent, quantile } from "./calc/num.js";
import { chartSeries } from "./calc/series.js";
import { h } from "./view.js";

const SLOWEST_PACE = 15; // 분/km. 이보다 느리면 멈췄거나 걷는 것으로 보고 페이스 그래프에서 뺀다
const RAMP_STEPS = 12;
const TICKS = [1, 2, 2.5, 5, 10];
const PACE_TICKS = [5, 10, 15, 30, 60, 120, 300].map((seconds) => seconds / 60);

// 지도 색상으로 고를 수 있는 값
export const ROUTE_METRICS = {
  속도: { unit: "km/h", value: (point) => point.speed * 3.6, label: (value) => text(value) },
  파워: { unit: "W", value: (point) => point.power, label: (value) => text(value) },
  심박: { unit: "bpm", value: (point) => point.heart_rate, label: (value) => text(value) },
  고도: { unit: "m", value: (point) => point.altitude, label: (value) => text(value) },
  페이스: { unit: "분/km", value: (point) => minutes(point.speed), label: paceLabel },
};

const minutes = (speed) => (speed > 0 && 1000 / 60 / speed <= SLOWEST_PACE ? 1000 / 60 / speed : NaN);
function paceLabel(value) {
  return Number.isNaN(value) ? "–" : pace(1000 / 60 / value);
}

function s(tag, attributes = {}, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

/** 자리의 폭이 정해지거나 바뀔 때마다 draw(폭)으로 다시 그린다. 가려진 탭의 그래프는 열 때 그려진다. */
function chart(height, label, draw) {
  const box = h("div", { class: "chart" });
  box.style.height = `${height}px`;
  let drawn = 0;
  new ResizeObserver(() => {
    const width = Math.floor(box.clientWidth);
    if (width < 50 || width === drawn) return;
    drawn = width;
    const svg = s("svg", { role: "img", "aria-label": label });
    box.replaceChildren(svg);
    draw(svg, width, box);
  }).observe(box);
  return box;
}

/** 가리킨 곳에 값을 보여준다. find(x, y)는 {x, y, rows: [[이름, 값], ...]}나 null을 돌려준다. */
function addTip(box, svg, width, mark, find) {
  const tip = h("div", { class: "tip", hidden: true });
  box.append(tip);
  const hide = () => {
    tip.hidden = true;
    mark.setAttribute("visibility", "hidden");
  };
  const show = (event) => {
    const area = svg.getBoundingClientRect();
    const found = find(event.clientX - area.left, event.clientY - area.top);
    if (!found) return hide();
    mark.setAttribute("visibility", "visible");
    tip.replaceChildren(...found.rows.map(([name, value]) => h("div", {}, h("span", {}, name), value)));
    tip.hidden = false;
    const left = found.x + 14 + tip.offsetWidth > width ? found.x - 14 - tip.offsetWidth : found.x + 14;
    tip.style.transform = `translate(${Math.max(left, 0)}px, ${Math.max(found.y - tip.offsetHeight - 8, 0)}px)`;
  };
  svg.addEventListener("pointermove", show);
  svg.addEventListener("pointerdown", show);
  svg.addEventListener("pointerleave", hide);
  hide();
}

/** low와 high 사이에서 읽기 좋은 눈금. steps를 주면 그 간격 중에서 고른다. */
function ticks(low, high, count, steps) {
  const rough = (high - low) / count;
  if (!(rough > 0)) return [low];
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = steps ? steps.find((value) => value >= rough) ?? steps.at(-1) : TICKS.find((t) => t * power >= rough) * power;
  const result = [];
  for (let i = Math.ceil(low / step - 1e-9); i * step <= high + step * 1e-9; i++) result.push(i * step);
  return result;
}

const plain = (value) => text(value, Number.isInteger(Number(value.toFixed(6))) ? 0 : Math.abs(value * 10 % 1) < 1e-6 ? 1 : 2);

/**
 * 가로축 하나에 값을 그린 그래프.
 * - points: [{x, y: [선마다의 값], tip: [[이름, 값], ...]}]. 값이 NaN이면 선을 끊는다
 * - colors: 선마다의 색. area면 domain의 아래쪽(0이 있으면 0)까지 칠하고, dots면 선 대신 점을 찍는다
 * - domain: [아래, 위]. xDomain: [왼쪽, 오른쪽]
 * - yTicks, xTicks: [{at, label}]
 * - average: 회색 점선의 값, stops: 빨간 점선 [{x, tip}], bands: 칠할 구간 [{start, end}]
 */
function lineChart({
  label, points, colors, domain, xDomain, yTicks, xTicks, unit, xTitle,
  area = false, dots = false, markers = false, average = null, stops = [], bands = [], height = 200,
}) {
  return chart(height, label, (svg, width, box) => {
    const [left, right, top, bottom] = [48, 10, 22, 40];
    const plotBottom = height - bottom;
    const X = (value) => left + ((value - xDomain[0]) / (xDomain[1] - xDomain[0])) * (width - left - right);
    const Y = (value) => {
      const share = clamp((value - domain[0]) / (domain[1] - domain[0]), 0, 1);
      return plotBottom - share * (plotBottom - top);
    };
    const line = (x1, y1, x2, y2, more) => s("line", { x1, y1, x2, y2, ...more });

    for (const { start, end } of bands) {
      svg.append(s("rect", {
        x: X(start), y: top, width: Math.max(X(end) - X(start), 1), height: plotBottom - top, fill: "var(--orange)", opacity: 0.25,
      }));
    }
    for (const tick of yTicks) {
      svg.append(line(left, Y(tick.at), width - right, Y(tick.at), { class: "grid" }));
      svg.append(s("text", { x: left - 6, y: Y(tick.at) + 4, "text-anchor": "end" }, tick.label));
    }
    svg.append(s("text", { x: 0, y: 11 }, unit));
    let used = -Infinity;
    for (const tick of xTicks(width)) {
      const half = [...tick.label].reduce((total, letter) => total + (letter > "~" ? 12 : 7), 0) / 2;
      const at = clamp(X(tick.at), half, width - half);
      if (at - half < used + 6) continue;
      used = at + half;
      svg.append(s("text", { x: at, y: plotBottom + 16, "text-anchor": "middle" }, tick.label));
    }
    svg.append(s("text", { x: (left + width - right) / 2, y: height - 4, "text-anchor": "middle" }, xTitle));

    colors.forEach((color, n) => {
      if (dots) {
        for (const point of points) {
          if (Number.isNaN(point.y[n])) continue;
          svg.append(s("circle", { cx: X(point.x), cy: Y(point.y[n]), r: 2, fill: color, opacity: 0.6 }));
        }
        return;
      }
      // 페이스처럼 뒤집힌 축은 아래쪽 끝에서부터 칠한다
      const base = domain[0] > domain[1] ? plotBottom : Y(clamp(0, ...domain));
      let path = "", fill = "", start = null, last = null;
      const close = () => {
        if (start !== null) fill += `L${last},${base}L${start},${base}Z`;
        start = null;
      };
      for (const point of points) {
        if (Number.isNaN(point.y[n]) || Number.isNaN(point.x)) {
          close();
          continue;
        }
        const at = X(point.x).toFixed(1);
        const step = `${start === null ? "M" : "L"}${at},${Y(point.y[n]).toFixed(1)}`;
        path += step;
        fill += step;
        start ??= at;
        last = at;
      }
      close();
      if (area) svg.append(s("path", { d: fill, fill: color, opacity: 0.3 }));
      svg.append(s("path", {
        d: path, fill: "none", stroke: color, "stroke-width": markers ? 2 : 1.3, "stroke-linejoin": "round", "stroke-linecap": "round",
      }));
      if (markers) for (const point of points) svg.append(s("circle", { cx: X(point.x), cy: Y(point.y[n]), r: 4, fill: color }));
    });
    bands.forEach(({ start, end }, i) => {
      svg.append(s("text", {
        x: (X(start) + X(end)) / 2, y: top + 14, "text-anchor": "middle",
        class: "band",
      }, String(i + 1)));
    });
    if (average !== null) {
      svg.append(line(left, Y(average), width - right, Y(average), { stroke: "var(--gray)", "stroke-dasharray": "5 4" }));
    }
    for (const stop of stops) {
      svg.append(line(X(stop.x), top, X(stop.x), plotBottom, { stroke: "var(--red)", "stroke-width": 1.5, "stroke-dasharray": "4 3" }));
    }

    const cursor = line(0, top, 0, plotBottom, { class: "cursor" });
    const rings = colors.map((color) => s("circle", { r: 4.5, fill: color }));
    const mark = s("g", {}, cursor, ...rings);
    svg.append(mark);
    const known = points.filter((point) => point.y.some((value) => !Number.isNaN(value)));
    addTip(box, svg, width, mark, (x) => {
      const near = nearest(known, (point) => Math.abs(X(point.x) - x));
      if (!near) return null;
      const at = X(near.x);
      cursor.setAttribute("x1", at);
      cursor.setAttribute("x2", at);
      rings.forEach((ring, n) => {
        const value = near.y[n];
        ring.setAttribute("visibility", Number.isNaN(value) ? "hidden" : "inherit");
        ring.setAttribute("cx", at);
        ring.setAttribute("cy", Number.isNaN(value) ? 0 : Y(value));
      });
      const stop = stops.find((found) => Math.abs(X(found.x) - x) < 8);
      const height = Math.min(...near.y.filter((value) => !Number.isNaN(value)).map(Y));
      return { x: at, y: height, rows: stop ? [...near.tip, stop.tip] : near.tip };
    });
  });
}

function nearest(items, distance) {
  let best = null, least = Infinity;
  for (const item of items) {
    const away = distance(item);
    if (away < least) [best, least] = [item, away];
  }
  return best;
}

// 거리나 시간 가로축을 쓰는 그래프의 공통 부분
function along(track, byDistance) {
  const at = (row) => (byDistance ? row.distance / 1000 : row.elapsed_s / 60);
  const last = track.elapsed_s.length - 1;
  const end = Math.max(at({ distance: track.distance[last], elapsed_s: track.elapsed_s[last] }), 0.1);
  return {
    at,
    axis: {
      xDomain: [0, end],
      xTicks: (width) => ticks(0, end, clamp(width / 90, 3, 10)).map((value) => ({ at: value, label: plain(value) })),
      xTitle: byDistance ? "거리 (km)" : "경과 시간 (분)",
    },
  };
}

const marks = (values, label = plain) => values.map((value) => ({ at: value, label: label(value) }));
export const stopNote = (stop) => ["정차", `${text(stop.duration / 60, 1)}분`];

/** 값 하나를 면으로 그린 그래프. average는 scale을 곱하기 전의 값이다. climbs는 거리 축에서만 쓴다. */
export function metricChart(track, column, {
  name, unit, color, byDistance, scale = 1, zero = true, average = null, digits = 0, stops = [], climbs = [],
}) {
  const { at, axis } = along(track, byDistance);
  const points = chartSeries(track, column).map((row) => ({
    x: at(row), y: [row.value * scale],
    tip: [["경과 시간", clock(row.elapsed_s)], [`${name} (${unit})`, text(row.value, digits, scale)]],
  }));
  const [low, high] = extent(points.map((point) => point.y[0]));
  let domain, yTicks;
  if (zero) {
    yTicks = ticks(Math.min(low, 0), Math.max(high, 0), 4);
    const step = yTicks.length > 1 ? yTicks[1] - yTicks[0] : 1;
    domain = [Math.floor(Math.min(low, 0) / step) * step, Math.max(Math.ceil(high / step) * step, step)];
    yTicks = ticks(...domain, (domain[1] - domain[0]) / step);
  } else {
    // 0부터 칠하면 변화가 눌리므로 값의 범위에 맞춘 바닥에서부터 칠한다
    const margin = Math.max((high - low) * 0.1, 1);
    domain = [low - margin, high + margin];
    yTicks = ticks(...domain, 4);
  }
  return lineChart({
    ...axis, label: `${name} 그래프`, points, colors: [color], area: true, domain, yTicks: marks(yTicks), unit,
    average: average === null ? null : average * scale,
    stops: stops.map((stop) => ({ x: at(stop), tip: stopNote(stop) })),
    bands: climbs.map((climb) => ({ start: climb.start / 1000, end: climb.end / 1000 })),
  });
}

/** 페이스 그래프. 빠를수록 위로 간다. average는 m/s. */
export function paceChart(track, byDistance, average) {
  const { at, axis } = along(track, byDistance);
  const rows = chartSeries(track, track.speed);
  // GPS 속도의 흔들림을 줄인다. 기록이 끊긴 곳은 이어 붙이지 않는다
  const smooth = centeredMean(rows.map((row) => row.value), 2);
  const points = rows.map((row, i) => {
    const speed = Number.isNaN(row.value) ? NaN : smooth[i];
    return { x: at(row), y: [minutes(speed)], tip: [["경과 시간", clock(row.elapsed_s)], ["페이스 (분/km)", pace(speed)]] };
  });
  const values = points.map((point) => point.y[0]);
  const fast = extent(values)[0], slow = quantile(values, 0.98);
  const margin = Math.max((slow - fast) * 0.1, 0.1);
  const domain = [slow + margin, Math.max(fast - margin, 0)];
  return lineChart({
    ...axis, label: "페이스 그래프", points, colors: ["var(--green)"], area: true, domain, unit: "분/km",
    yTicks: marks(ticks(domain[1], domain[0], 4, PACE_TICKS), paceLabel),
    average: average ? 1000 / 60 / average : null,
  });
}

export function smoothnessChart(track, byDistance) {
  const { at, axis } = along(track, byDistance);
  const right = chartSeries(track, track.right_smoothness);
  const points = chartSeries(track, track.left_smoothness).map((row, i) => ({
    x: at(row), y: [row.value, right[i].value],
    tip: [["경과 시간", clock(row.elapsed_s)], ["왼쪽 (%)", text(row.value)], ["오른쪽 (%)", text(right[i].value)]],
  }));
  const high = Math.max(...[0, 1].map((n) => extent(points.map((point) => point.y[n]))[1] || 0), 1);
  const colors = ["var(--blue)", "var(--orange)"];
  return h("div", {},
    h("div", { class: "legend" }, ...["왼쪽", "오른쪽"].map((side, n) => {
      const key = h("i", { class: "key" });
      key.style.background = colors[n];
      return h("span", {}, key, side);
    })),
    lineChart({
      ...axis, label: "페달 부드러움 그래프", points, colors, domain: [0, high * 1.05], yTicks: marks(ticks(0, high * 1.05, 4)), unit: "%",
      height: 240,
    }));
}

/** column은 페달을 밟는 동안의 오른발 비율 (%). */
export function balanceChart(track, column, byDistance) {
  const { at, axis } = along(track, byDistance);
  const points = chartSeries(track, column).map((row) => ({
    x: at(row), y: [row.value],
    tip: [["경과 시간", clock(row.elapsed_s)], ["왼쪽 (%)", text(100 - row.value)], ["오른쪽 (%)", text(row.value)]],
  }));
  return lineChart({
    ...axis, label: "좌우 균형 그래프", points, colors: ["var(--purple)"], dots: true, domain: [0, 100],
    yTicks: marks([0, 25, 50, 75, 100]), unit: "오른쪽 %", average: 50,
  });
}

/** best는 [[초, 값], ...]. */
export function bestCurve(best, { name, unit, color, zero }) {
  const points = best.map(([seconds, value]) => ({
    x: Math.log10(seconds), y: [value], tip: [["지속 시간", duration(seconds)], [unit, text(value)]],
  }));
  const [low, high] = extent(best.map(([, value]) => value));
  const margin = Math.max((high - low) * 0.1, 1);
  const domain = zero ? [0, high * 1.05] : [low - margin, high + margin];
  const edge = (points.at(-1).x - points[0].x) * 0.02;
  return lineChart({
    label: `최대 평균 ${name} 그래프`, points, colors: [color], markers: true, domain, yTicks: marks(ticks(...domain, 4)), unit,
    xDomain: [points[0].x - edge, points.at(-1).x + edge], xTitle: "지속 시간", height: 240,
    xTicks: () => best.map(([seconds]) => ({ at: Math.log10(seconds), label: duration(seconds) })),
  });
}

/** 존이나 기어마다 쓴 시간. rows는 name, range, seconds, share. */
export function shareBars(rows, color) {
  const longest = Math.max(...rows.map((row) => row.share), 0.01);
  return h("div", { class: "bars" }, ...rows.flatMap((row) => {
    const bar = h("div", { class: "bar" });
    // 가장 긴 막대 옆에도 글자가 들어가도록 여백을 둔다
    bar.style.width = `calc((100% - 125px) * ${row.share / longest})`;
    bar.style.background = color;
    return [
      h("div", {}, `${row.name}  ${row.range}`),
      h("div", { class: "track" }, bar, h("span", { class: "value" }, `${clock(row.seconds)}  ·  ${(row.share * 100).toFixed(1)}%`)),
    ];
  }));
}

/** 외부 지도 타일 없이 GPS 점만으로 그린 경로. names는 가리켰을 때 보여줄 값의 이름. */
export function routeMap(points, stops, metric, names) {
  const { unit, value, label } = ROUTE_METRICS[metric];
  const values = points.map(value);
  let [low, high] = [quantile(values, 0.02), quantile(values, 0.98)]; // 순간적으로 튀는 값에 색이 쏠리지 않게
  if (metric === "페이스") [low, high] = [high, low]; // 빠를수록 진하게
  const legend = h("div", { class: "legend" }, `${metric} (${unit})`, h("span", {}, label(low)), h("div", { class: "ramp" }), h("span", {}, label(high)));

  // 메르카토르 도법. 단위는 상관없고 가로세로 비율만 맞으면 된다
  const flat = ({ latitude, longitude }) => [
    (longitude * Math.PI) / 180, -Math.log(Math.tan(Math.PI / 4 + (latitude * Math.PI) / 360)),
  ];
  const places = points.map(flat);
  const [west, east] = extent(places.map(([x]) => x)), [north, south] = extent(places.map(([, y]) => y));
  const height = Math.min(460, window.innerWidth); // 휴대폰에서는 위아래가 남지 않게
  const map = chart(height, "경로 지도", (svg, width, box) => {
    const margin = 14;
    const scale = Math.min((width - 2 * margin) / (east - west || 1e-9), (height - 2 * margin) / (south - north || 1e-9));
    const fit = ([x, y]) => [
      width / 2 + (x - (west + east) / 2) * scale, height / 2 + (y - (north + south) / 2) * scale,
    ];
    const spots = places.map(fit);
    const point = ([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`;
    const path = (d, stroke, size) => s("path", {
      d, stroke, fill: "none", "stroke-width": size, "stroke-linecap": "round", "stroke-linejoin": "round",
    });
    svg.append(path(`M${spots.map(point).join("L")}`, "var(--gray)", 2));
    // 색이 같은 선끼리 묶어 그린다
    const steps = Array.from({ length: RAMP_STEPS }, () => "");
    for (let i = 0; i + 1 < spots.length; i++) {
      if (Number.isNaN(values[i])) continue;
      const share = high === low ? 0.5 : clamp((values[i] - low) / (high - low), 0, 1);
      steps[Math.min(Math.floor(share * RAMP_STEPS), RAMP_STEPS - 1)] += `M${point(spots[i])}L${point(spots[i + 1])}`;
    }
    steps.forEach((d, i) => {
      if (!d) return;
      const share = (i / (RAMP_STEPS - 1)) * 2;
      const [from, to] = share <= 1 ? ["--low", "--middle"] : ["--middle", "--high"];
      const line = path(d, "", 5);
      line.style.stroke = `color-mix(in oklab, var(${to}) ${((share <= 1 ? share : share - 1) * 100).toFixed(0)}%, var(${from}))`;
      svg.append(line);
    });
    const rests = stops.filter((stop) => stop.latitude !== null && stop.longitude !== null)
      .map((stop) => ({ stop, spot: fit(flat(stop)) }));
    for (const { spot } of rests) {
      svg.append(s("circle", { cx: spot[0], cy: spot[1], r: 7, fill: "none", stroke: "var(--red)", "stroke-width": 2.5 }));
    }
    const mark = s("circle", { r: 6.5, fill: "var(--orange)" });
    svg.append(mark);
    addTip(box, svg, width, mark, (x, y) => {
      const away = ([a, b]) => Math.hypot(a - x, b - y);
      const i = nearest(spots.keys(), (n) => away(spots[n]));
      if (i === null) return null;
      const near = points[i];
      mark.setAttribute("cx", spots[i][0]);
      mark.setAttribute("cy", spots[i][1]);
      const rest = rests.find(({ spot }) => away(spot) < 12);
      return {
        x: spots[i][0], y: spots[i][1],
        rows: [
          ["경과 시간", clock(near.elapsed_s)],
          ...(Number.isNaN(near.distance) ? [] : [["거리 (km)", text(near.distance, 1, 0.001)]]),
          ...names.map((name) => [`${name} (${ROUTE_METRICS[name].unit})`, ROUTE_METRICS[name].label(ROUTE_METRICS[name].value(near))]),
          ...(rest ? [stopNote(rest.stop)] : []),
        ],
      };
    });
  });
  return h("div", {}, legend, map);
}

