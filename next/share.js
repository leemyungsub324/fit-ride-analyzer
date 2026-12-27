// 인스타그램 스토리용 이미지. 브라우저 안에서 그리고, 공유나 저장은 사용자가 누를 때만 한다.
import { text } from "./calc/format.js";
import { figures, fitLines, HIDE_RADIUS, routeLines } from "./calc/share.js";
import { choices, h, note, notice, textField } from "./view.js";

const WIDTH = 1080, HEIGHT = 1920;
const FONT = 'system-ui, "Malgun Gothic", "Apple SD Gothic Neo", sans-serif';
const MOST = 6; // 수치는 세 칸씩 두 줄까지
// 스토리 화면의 위 250px과 아래 340px은 계정 이름과 답장 칸에 가리므로 비워 둔다
const ROUTE_BOX = { x: 130, y: 400, width: 820, height: 600 };
const ROUTES = ["출발·도착 가리기", "전체 표시", "숨기기"];

/** 누르면 이미지 만드는 칸이 열리는 버튼. */
export function storyMaker(track, summary, running) {
  const panel = h("div", { hidden: true });
  const button = h("button", { type: "button", class: "button", "aria-expanded": "false" }, "인스타 스토리 이미지 만들기");
  button.addEventListener("click", () => {
    if (!panel.childElementCount) panel.append(editor(track, summary, running));
    panel.hidden = !panel.hidden;
    button.setAttribute("aria-expanded", !panel.hidden);
  });
  return h("div", { class: "story" }, button, panel);
}

function editor(track, summary, running) {
  const all = figures(summary, running);
  const state = { title: running ? "러닝" : "라이딩", route: ROUTES[0], chosen: all.slice(0, 4).map(([name]) => name), photo: null };
  const located = routeLines(track, false).length > 0;
  const canvas = h("canvas", { width: WIDTH, height: HEIGHT, role: "img", "aria-label": "스토리 이미지 미리보기" });
  const message = h("div", { "aria-live": "polite" });
  const send = h("button", { type: "button", class: "button main" });
  let file = null, turn = 0;

  const render = () => {
    const lines = state.route === "숨기기" ? [] : routeLines(track, state.route === ROUTES[0]);
    draw(canvas.getContext("2d"), {
      ...state, lines, distance: summary.distance, figures: all.filter(([name]) => state.chosen.includes(name)),
    });
    message.replaceChildren(...(!located || state.route === "숨기기" ? []
      : state.route === "전체 표시" ? [notice("경로의 시작과 끝으로 집이나 직장 위치가 드러날 수 있습니다.", "warning")]
        : lines.length ? [] : [notice("가리고 나니 남는 경로가 없어 경로 없이 만들었습니다.")]));
    // 누른 뒤에 만들면 공유 창이 막히는 브라우저가 있어 파일을 미리 만들어 둔다
    const mine = ++turn;
    send.disabled = true;
    canvas.toBlob((blob) => {
      if (mine !== turn || !blob) return;
      file = new File([blob], `${running ? "run" : "ride"}-story.jpg`, { type: "image/jpeg" });
      send.textContent = canShare(file) ? "공유하기" : "이미지 저장";
      send.disabled = false;
    }, "image/jpeg", 0.92);
  };

  const save = () => {
    const url = URL.createObjectURL(file);
    h("a", { href: url, download: file.name }).click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  };
  send.addEventListener("click", async () => {
    if (!canShare(file)) return save();
    try {
      await navigator.share({ files: [file] });
    } catch (error) {
      if (error.name !== "AbortError") save(); // 사용자가 공유 창을 닫은 것은 오류가 아니다
    }
  });

  const photo = h("input", { type: "file", accept: "image/*", id: "story-photo" });
  const remove = h("button", { type: "button", class: "button", hidden: true }, "사진 빼기");
  const setPhoto = (bitmap) => {
    state.photo?.close();
    state.photo = bitmap;
    remove.hidden = !bitmap;
    render();
  };
  photo.addEventListener("change", async () => {
    const [picked] = photo.files;
    if (!picked) return;
    try {
      setPhoto(await createImageBitmap(picked));
    } catch {
      photo.value = "";
      message.replaceChildren(notice("이 사진은 열 수 없습니다. JPG나 PNG 사진을 골라주세요.", "error"));
    }
  });
  remove.addEventListener("click", () => {
    photo.value = "";
    setPhoto(null);
  });

  const boxes = all.map(([name]) => {
    const box = h("input", { type: "checkbox", checked: state.chosen.includes(name) });
    box.addEventListener("change", () => {
      state.chosen = box.checked ? [...state.chosen, name] : state.chosen.filter((other) => other !== name);
      limit();
      render();
    });
    return { name, box };
  });
  const limit = () => boxes.forEach(({ box }) => { box.disabled = !box.checked && state.chosen.length >= MOST; });

  render();
  return h("div", { class: "story-editor" },
    canvas,
    h("div", {},
      textField("제목", { value: state.title }, (value) => {
        state.title = value.trim();
        render();
      }),
      h("div", { class: "field" }, h("label", { for: "story-photo" }, "배경 사진"), photo, remove,
        h("small", {}, "고르지 않으면 기본 배경을 씁니다.")),
      located ? choices("경로", ROUTES, state.route, (value) => {
        state.route = value;
        render();
      }) : null,
      located ? note(`가리기는 출발점과 도착점에서 ${HIDE_RADIUS}m 안의 경로를 지웁니다.`) : null,
      h("fieldset", { class: "choices" }, h("legend", {}, "수치"),
        ...boxes.map(({ name, box }) => h("label", {}, box, ` ${name}`))),
      message, send,
      note("사진과 이미지는 이 브라우저 안에서만 처리합니다. 휴대폰에서는 공유 창에서 Instagram을 고르고, 목록에 없으면 이미지를 저장해 스토리에 올리세요.")));
}

const canShare = (file) => Boolean(navigator.canShare?.({ files: [file] })) && matchMedia("(pointer: coarse)").matches;

function draw(context, { title, photo, lines, distance, figures: shown }) {
  context.reset?.();
  drawBackground(context, photo);
  context.textAlign = "center";
  context.fillStyle = "#ffffff";
  // 경로가 없으면 기본 배경에서는 글자를 가운데로 올린다. 사진은 가리지 않게 아래에 둔다
  const lift = lines.length || photo ? 0 : 330;
  if (title) write(context, title, WIDTH / 2, 330 + lift * 0.9, 60, 600, 900);
  if (lines.length) drawRoute(context, fitLines(lines, ROUTE_BOX));
  if (distance) {
    write(context, `${text(distance, distance < 100000 ? 2 : 1, 0.001)} km`, WIDTH / 2, 1210 - lift, 170, 800, 940);
  }
  const rows = shown.length <= 3 ? [shown] : shown.length === 4 ? [shown.slice(0, 2), shown.slice(2)] : [shown.slice(0, 3), shown.slice(3)];
  rows.forEach((row, r) => row.forEach(([name, value, unit], i) => {
    const column = 900 / row.length;
    const x = 90 + column * (i + 0.5), y = 1345 - lift + r * 160;
    write(context, `${value}${unit && !unit.startsWith("/") ? " " : ""}${unit}`, x, y, 66, 700, column - 24);
    context.globalAlpha = 0.8;
    write(context, name, x, y + 50, 34, 400, column - 24);
    context.globalAlpha = 1;
  }));
}

/** 폭을 넘으면 글자를 줄여서 적는다. */
function write(context, words, x, y, size, weight, width) {
  const font = (px) => { context.font = `${weight} ${px}px ${FONT}`; };
  font(size);
  const wide = context.measureText(words).width;
  if (wide > width) font(Math.floor((size * width) / wide));
  context.fillText(words, x, y);
}

function drawBackground(context, photo) {
  const down = (stops) => {
    const gradient = context.createLinearGradient(0, 0, 0, HEIGHT);
    stops.forEach(([at, color]) => gradient.addColorStop(at, color));
    context.fillStyle = gradient;
    context.fillRect(0, 0, WIDTH, HEIGHT);
  };
  if (!photo) return down([[0, "#14305c"], [0.55, "#101a30"], [1, "#0b0f1a"]]);
  // 사진을 비율대로 키워 화면을 채우고, 흰 글자가 읽히도록 어둡게 덮는다
  const scale = Math.max(WIDTH / photo.width, HEIGHT / photo.height);
  const [width, height] = [photo.width * scale, photo.height * scale];
  context.drawImage(photo, (WIDTH - width) / 2, (HEIGHT - height) / 2, width, height);
  return down([[0, "#0000008c"], [0.3, "#00000040"], [0.5, "#00000059"], [0.65, "#000000a6"], [1, "#000000bf"]]);
}

function drawRoute(context, lines) {
  context.lineJoin = context.lineCap = "round";
  for (const [color, size] of [["#00000066", 20], ["#ff7a3d", 12]]) {
    context.strokeStyle = color;
    context.lineWidth = size;
    context.beginPath();
    for (const line of lines) line.forEach(([x, y], i) => (i ? context.lineTo(x, y) : context.moveTo(x, y)));
    context.stroke();
  }
}
