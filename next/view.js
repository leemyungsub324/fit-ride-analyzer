// 라이딩 화면과 러닝 화면이 함께 쓰는 부분.
import { FAIR, GOOD, highlights, POOR } from "./calc/assessment.js";
import { text } from "./calc/format.js";
import { has } from "./calc/num.js";
import { routePoints } from "./calc/series.js";
import { valueRange } from "./calc/summary.js";
import { metricChart, ROUTE_METRICS, routeMap } from "./charts.js";

/** 요소를 만든다. 글자는 모두 텍스트로 넣으므로 파일이나 입력값에 섞인 HTML이 실행되지 않는다. */
export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (value === true) node.setAttribute(name, "");
    else if (value !== false && value !== null && value !== undefined) node.setAttribute(name, value);
  }
  node.append(...children.filter((child) => child !== null));
  return node;
}

export const title = (name) => h("h2", {}, name);
export const say = (words) => h("p", {}, words);
export const note = (words) => h("p", { class: "note" }, words);
export const notice = (words, kind = "") => h("p", { class: `notice ${kind}` }, words);

export const tiles = (items) => h("div", { class: "tiles" }, ...items.map(([name, value]) => (
  h("div", { class: "tile" }, h("span", {}, name), h("strong", {}, value))
)));

/** 첫 줄이 제목인 표. */
export function table([head, ...rows]) {
  return h("div", { class: "table" }, h("table", {},
    h("thead", {}, h("tr", {}, ...head.map((name) => h("th", { scope: "col" }, name)))),
    h("tbody", {}, ...rows.map((row) => h("tr", {}, ...row.map((cell) => h("td", {}, String(cell))))))));
}

/** 파일에서 채운 값과 사용자가 고친 값. 파일이 채우는 값이 앞 파일과 같으면 고친 값을 지킨다. */
export function remembered() {
  let filled = {};
  const values = {
    fill(next) {
      for (const [key, value] of Object.entries(next)) if (filled[key] !== value) values[key] = value;
      filled = next;
    },
  };
  return values;
}

let fieldId = 0;
function labeled(name, help, ...inputs) {
  const id = `field-${++fieldId}`;
  inputs[0].id = id;
  if (help) inputs[0].setAttribute("aria-describedby", `${id}-help`);
  return h("div", { class: "field" }, h("label", { for: id }, name), ...inputs, help ? h("small", { id: `${id}-help` }, help) : null);
}

/** 숫자 입력란. 비었거나 범위를 벗어나면 change(null)을 부른다. */
export function numberField(name, { value, min, max = Infinity, step = 1, help }, change) {
  const input = h("input", {
    type: "number", inputmode: "decimal", min, max: max === Infinity ? null : max, step, value, placeholder: "입력해 주세요",
  });
  input.addEventListener("change", () => {
    const typed = input.valueAsNumber;
    const valid = typed >= min && typed <= max;
    input.setAttribute("aria-invalid", !valid && (!Number.isNaN(typed) || input.validity.badInput));
    change(valid ? typed : null);
  });
  return labeled(name, help, input);
}

export function textField(name, { value = "", placeholder, help }, change) {
  const input = h("input", { type: "text", value, placeholder, autocomplete: "off" });
  input.addEventListener("change", () => change(input.value));
  return labeled(name, help, input);
}

/** 목록에서 고르거나 직접 적는 입력란. */
export function choiceField(name, { options, value, placeholder, help }, change) {
  const custom = !options.includes(value);
  const select = h("select", {},
    ...options.map((option) => h("option", { selected: option === value }, option)),
    h("option", { value: "", selected: custom }, "직접 입력"));
  const typed = h("input", { type: "text", value: custom ? value : "", placeholder, hidden: !custom, autocomplete: "off", "aria-label": `${name} 직접 입력` });
  select.addEventListener("change", () => {
    typed.hidden = select.value !== "";
    if (!typed.hidden) typed.focus();
    change(select.value || typed.value);
  });
  typed.addEventListener("change", () => change(typed.value));
  return labeled(name, help, select, typed);
}

let choiceId = 0;
export function choices(name, options, value, change) {
  const group = `choice-${++choiceId}`;
  return h("fieldset", { class: "choices" }, h("legend", {}, name), ...options.map((option) => (
    h("label", {}, h("input", {
      type: "radio", name: group, checked: option === value, onchange: () => change(option),
    }), ` ${option}`)
  )));
}

/** 탭 묶음. panels는 {이름: 내용을 넣을 요소}. */
export function tabs(panels) {
  const names = Object.keys(panels);
  const select = (chosen, focus) => names.forEach((name, i) => {
    const on = name === chosen;
    buttons[i].setAttribute("aria-selected", on);
    buttons[i].tabIndex = on ? 0 : -1;
    panels[name].hidden = !on;
    if (on && focus) buttons[i].focus();
  });
  const buttons = names.map((name, i) => {
    const button = h("button", { type: "button", role: "tab", id: `tab-${i}`, "aria-controls": `panel-${i}` }, name);
    Object.entries({ role: "tabpanel", id: `panel-${i}`, "aria-labelledby": `tab-${i}` })
      .forEach(([key, value]) => panels[name].setAttribute(key, value));
    button.addEventListener("click", () => select(name));
    button.addEventListener("keydown", ({ key }) => {
      const move = { ArrowLeft: -1, ArrowRight: 1 }[key];
      if (move) select(names[(i + move + names.length) % names.length], true);
    });
    return button;
  });
  select(names[0]);
  return h("div", {}, h("div", { class: "tabs", role: "tablist" }, ...buttons), ...Object.values(panels));
}

/** names는 ROUTE_METRICS에서 경로 색상으로 고를 수 있는 값의 이름. */
export function route(track, stops, names) {
  const points = routePoints(track);
  const metrics = names.filter((name) => points.some((point) => !Number.isNaN(ROUTE_METRICS[name].value(point))));
  const [first] = points;
  const moved = points.some((point) => point.latitude !== first.latitude || point.longitude !== first.longitude);
  if (!moved || !metrics.length) return [title("경로"), notice("이 파일에는 GPS 기록이 없어 경로를 그릴 수 없습니다.")];
  const map = h("div");
  const draw = (metric) => map.replaceChildren(routeMap(points, stops, metric, metrics));
  draw(metrics[0]);
  return [
    title("경로"), choices("경로 색상", metrics, metrics[0], draw), map,
    stops.length ? note("빨간 원은 1분 30초 이상 멈춘 곳입니다.") : null,
  ].filter(Boolean);
}

const ICONS = { [GOOD]: "🟢", [FAIR]: "🟡", [POOR]: "🔴" };

export function assessment(verdicts) {
  const { good, fixes } = highlights(verdicts);
  const list = (name, items) => [h("p", {}, h("strong", {}, name)), h("ul", {}, ...items.map((item) => h("li", {}, item)))];
  return [
    h("div", { class: "verdicts" }, ...verdicts.map((v) => (
      h("div", { class: "verdict" }, h("b", {}, v.area), `${ICONS[v.level] ?? "⚪"} ${v.level}`, h("p", {}, v.reason))
    ))),
    ...(good ? list("잘한 점", [`${good.area}: ${good.reason}`]) : []),
    ...(fixes.length ? list("다음에 바꿔볼 점", fixes.map((v) => `${v.area}: ${v.advice}`)) : []),
    note("AI 없이 정해진 수치 기준으로 평가합니다. 기록이 없거나 추정이 약한 항목은 판단하지 않습니다."),
  ];
}

const RANGE_NAMES = { min: "최소", avg: "평균", max: "최대" };

/** 가로축을 고르는 칸과, draw({section, metric})가 돌려준 그래프들. */
export function graphs(track, summary, draw) {
  const body = h("div");
  const render = (byDistance) => {
    const section = (name, columns, words, chart) => [
      title(name),
      ...(columns.some(has) ? [note(words), chart(byDistance)] : [notice(`이 파일에는 ${name} 기록이 없습니다.`)]),
    ];
    const metric = (name, column, unit, color, { show, scale = 1, digits = 0, skipZero = false, extra = "", ...options }) => {
      const found = valueRange(track, column, skipZero);
      const words = show.map((key) => `${RANGE_NAMES[key]} ${text(found[key], digits, scale)}`).join(" · ") + extra;
      return section(name, [track[column]], words, () => metricChart(track, track[column], {
        name, unit, color, byDistance, scale, digits, average: show.includes("avg") ? found.avg : null, ...options,
      }));
    };
    body.replaceChildren(...draw({ section, metric }).flat());
  };
  render(Boolean(summary.distance));
  return [summary.distance ? choices("가로축", ["거리", "시간"], "거리", (name) => render(name === "거리")) : null, body].filter(Boolean);
}

/** 고도 그래프 설명 뒤에 붙는 말. */
export const climbNote = (summary, stops) => (
  ` · 상승 ${text(summary.ascent)} · 하강 ${text(summary.descent)}${stops.length ? " · 빨간 점선은 1분 30초 이상 정차" : ""}`
);
