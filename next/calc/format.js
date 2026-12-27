// 숫자를 화면에 적는 글자로 바꾼다.

/** 천 단위 쉼표를 넣은 숫자. 알 수 없는 값은 단위 없이 '–'. */
export function text(value, digits = 0, scale = 1, unit = "") {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  const [whole, part] = (value * scale).toFixed(digits).split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+$)/g, ",");
  return (part ? `${grouped}.${part}` : grouped) + unit;
}

export const signed = (value, digits = 0) => (value >= 0 ? "+" : "") + value.toFixed(digits);
export const percent = (share, digits = 0) => `${(share * 100).toFixed(digits)}%`;
export const gearName = ([ring, cog]) => `${ring}×${cog}`;

const two = (number) => String(number).padStart(2, "0");

export function clock(seconds) {
  const total = Math.round(seconds);
  return `${Math.floor(total / 3600)}:${two(Math.floor((total % 3600) / 60))}:${two(total % 60)}`;
}

export function duration(seconds) {
  if (seconds < 60) return `${seconds}초`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}분`;
  const minutes = Math.floor((seconds % 3600) / 60);
  return `${Math.floor(seconds / 3600)}시간${minutes ? ` ${minutes}분` : ""}`;
}

/** m/s를 1km당 '5:30'으로. 1시간에 1km도 못 가는 속도는 '–'. */
export function pace(speed) {
  if (!(speed >= 0.3)) return "–";
  const seconds = Math.round(1000 / speed);
  return `${Math.floor(seconds / 60)}:${two(seconds % 60)}`;
}
