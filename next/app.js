import { FitFileError, parseFit } from "./calc/fit.js";
import { buildTrack } from "./calc/track.js";
import { showRide } from "./ride-view.js";
import { showRun } from "./run-view.js";
import { choices, h, notice } from "./view.js";

const drop = document.getElementById("drop");
const input = document.getElementById("file");
const result = document.getElementById("result");
let latest = 0;

async function open(file) {
  if (!file) return;
  const turn = ++latest; // 읽는 동안 다른 파일을 고르면 앞의 결과는 버린다
  document.getElementById("drop-text").textContent = `${file.name} · 다른 파일을 열려면 끌어다 놓거나 누르세요`;
  let content;
  try {
    const buffer = await file.arrayBuffer();
    if (turn !== latest) return;
    content = show(parseFit(buffer));
  } catch (error) {
    if (turn !== latest) return;
    if (!(error instanceof FitFileError)) console.error(error);
    content = [notice(error instanceof FitFileError ? error.message : "파일을 분석하지 못했습니다. 다른 파일로 다시 해주세요.", "error")];
  }
  result.replaceChildren(...content);
}

function show(ride) {
  const track = buildTrack(ride.records);
  const content = ride.truncated ? [notice("파일 뒷부분이 손상되어 읽을 수 있는 앞부분만 표시합니다.", "warning")] : [];
  if (ride.sport === "running") return [...content, showRun(ride, track)];
  if (ride.sport === "cycling" || ride.sport === "e_biking") return [...content, showRide(ride, track)];
  const body = h("div", {}, showRide(ride, track));
  return [
    ...content, notice("파일에서 라이딩인지 러닝인지 알 수 없습니다."),
    choices("종목", ["라이딩", "러닝"], "라이딩", (sport) => body.replaceChildren((sport === "러닝" ? showRun : showRide)(ride, track))),
    body,
  ];
}

input.addEventListener("change", () => {
  open(input.files[0]);
  input.value = ""; // 같은 파일을 다시 골라도 열리게 한다
});
document.addEventListener("dragover", (event) => {
  event.preventDefault();
  drop.classList.add("over");
});
document.addEventListener("dragleave", (event) => {
  if (!event.relatedTarget) drop.classList.remove("over");
});
document.addEventListener("drop", (event) => {
  event.preventDefault();
  drop.classList.remove("over");
  open(event.dataTransfer.files[0]);
});
