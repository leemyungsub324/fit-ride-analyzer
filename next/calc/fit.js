// FIT 파일을 열마다의 배열로 바꾼다. 기록이 없는 값은 NaN이다.

export class FitFileError extends Error {}

// 열 이름: [FIT record 필드 번호, 나누는 값, 빼는 값] 후보. 앞의 필드가 비어 있으면 다음 필드를 쓴다.
const RECORD_FIELDS = {
  power: [[7, 1, 0]],
  heart_rate: [[3, 1, 0]],
  cadence: [[4, 1, 0]],
  speed: [[73, 1000, 0], [6, 1000, 0]],
  altitude: [[78, 5, 500], [2, 5, 500]],
  distance: [[5, 100, 0]],
  latitude: [[0, 2 ** 31 / 180, 0]],
  longitude: [[1, 2 ** 31 / 180, 0]],
  grade: [[9, 100, 0]],
  temperature: [[13, 1, 0]],
  left_smoothness: [[45, 2, 0]],
  right_smoothness: [[46, 2, 0]],
  stance_time: [[41, 10, 0]], // ms
  vertical_oscillation: [[39, 100, 0]], // 파일에는 0.1mm, 표에는 cm
  step_length: [[85, 10000, 0]], // 파일에는 0.1mm, 표에는 m
};
export const COLUMNS = [...Object.keys(RECORD_FIELDS), "right_balance"];

const FILE_SESSION = 18, FILE_SPORT = 12, FILE_ZONES = 7, FILE_USER = 3, RECORD = 20;
const WANTED = new Set([RECORD, FILE_SESSION, FILE_SPORT, FILE_ZONES, FILE_USER]);
const TIMESTAMP = 253;
const SPORTS = { 1: "running", 2: "cycling", 21: "e_biking" };
// 기기가 계산해 session에 저장한 값. 기록만으로는 똑같이 구할 수 없어 있으면 쓴다.
const TOTALS = { 22: "total_ascent", 23: "total_descent", 11: "total_calories" };
// 기기에 입력된 라이더 설정: [메시지, 필드, 이름, 나누는 값]. 앞에 있는 것을 먼저 쓴다.
const SETTINGS = [
  [FILE_SESSION, 45, "ftp", 1],
  [FILE_ZONES, 3, "ftp", 1],
  [FILE_ZONES, 1, "max_heart_rate", 1],
  [FILE_USER, 11, "max_heart_rate", 1],
  [FILE_USER, 4, "weight", 10],
];

// FIT 기본 타입 번호: [크기, DataView 함수, 결측값]
const TYPES = {
  0: [1, "getUint8", 0xff], 1: [1, "getInt8", 0x7f], 2: [1, "getUint8", 0xff],
  3: [2, "getInt16", 0x7fff], 4: [2, "getUint16", 0xffff],
  5: [4, "getInt32", 0x7fffffff], 6: [4, "getUint32", 0xffffffff],
  8: [4, "getFloat32", NaN], 9: [8, "getFloat64", NaN],
  10: [1, "getUint8", 0], 11: [2, "getUint16", 0], 12: [4, "getUint32", 0], 13: [1, "getUint8", 0xff],
};

/**
 * @param {ArrayBuffer} buffer
 * @returns {{records: Object<string, Float64Array>, truncated: boolean, totals: object, settings: object, sport: ?string}}
 *   records에는 elapsed_s (초)와 COLUMNS가 있다. truncated는 끝이 손상되어 앞부분만 읽었는지.
 *   settings는 기기에 저장된 ftp (W), weight (kg), max_heart_rate (bpm). 없는 항목은 키도 없다.
 *   sport는 cycling, running, e_biking, other. 파일에 없으면 null이고, 여러 종목이면 첫 종목이다.
 */
export function parseFit(buffer) {
  const rows = [];
  const totals = {};
  const found = new Map();
  let sport = null;
  let truncated = false;
  try {
    readMessages(buffer, (message, get, timestamp) => {
      if (message === RECORD) {
        rows.push(readRecord(get, timestamp));
        return;
      }
      if (sport === null && (message === FILE_SESSION || message === FILE_SPORT)) {
        const value = get(message === FILE_SESSION ? 5 : 0);
        if (value !== null) sport = SPORTS[value] ?? "other";
      }
      if (message === FILE_SESSION) {
        for (const [field, name] of Object.entries(TOTALS)) {
          const value = get(Number(field));
          if (value !== null) totals[name] = (totals[name] ?? 0) + value;
        }
      }
      for (const setting of SETTINGS) {
        if (setting[0] !== message) continue;
        const value = get(setting[1]);
        if (value) found.set(setting, value / setting[3]); // 0은 입력하지 않은 값이다
      }
    });
  } catch (error) {
    if (!(error instanceof RangeError) && !(error instanceof FitFileError)) throw error;
    if (!rows.length) {
      throw new FitFileError("FIT 파일로 읽을 수 없습니다. 파일이 손상되었거나 다른 형식입니다.");
    }
    truncated = true;
  }

  const records = toColumns(rows);
  if (!records.elapsed_s.length) {
    throw new FitFileError("이 파일에는 운동 기록이 없습니다. 코스나 설정 파일이 아닌지 확인해 주세요.");
  }
  const settings = {};
  for (const setting of SETTINGS) {
    if (found.has(setting)) settings[setting[2]] ??= found.get(setting);
  }
  return { records, truncated, totals, settings, sport };
}

function readRecord(get, timestamp) {
  const row = { timestamp };
  for (const [name, candidates] of Object.entries(RECORD_FIELDS)) {
    row[name] = NaN;
    for (const [field, scale, offset] of candidates) {
      const value = get(field);
      if (value !== null) {
        row[name] = value / scale - offset;
        break;
      }
    }
  }
  // 심박 0은 측정 실패다. 파워와 케이던스의 0은 페달을 멈춘 실제 값이라 남긴다.
  if (!(row.heart_rate > 0)) row.heart_rate = NaN;
  // 러닝 케이던스의 홀수 걸음은 소수 필드에 나뉘어 있다
  row.cadence += (get(53) ?? 0) / 128;
  // 맨 위 비트가 1이면 아래 7비트가 오른발 비율(%)이다. 0이면 어느 발인지 알 수 없다.
  const balance = get(30);
  row.right_balance = balance !== null && balance & 0x80 ? balance & 0x7f : NaN;
  return row;
}

function toColumns(rows) {
  const last = new Map(); // 같은 시각이 겹치면 나중 기록을 쓴다
  for (const row of rows) if (row.timestamp !== null) last.set(row.timestamp, row);
  const sorted = [...last.values()].sort((a, b) => a.timestamp - b.timestamp);
  const records = { elapsed_s: Float64Array.from(sorted, (row) => row.timestamp - sorted[0].timestamp) };
  for (const name of COLUMNS) records[name] = Float64Array.from(sorted, (row) => row[name]);
  return records;
}

/** 필요한 메시지마다 handle(메시지 번호, 필드 읽기 함수, 시각)을 부른다. 파일이 잘렸으면 오류를 던진다. */
function readMessages(buffer, handle) {
  const view = new DataView(buffer);
  let position = 0;
  do { // 파일 여러 개를 이어 붙인 것도 FIT 규격이다
    const headerSize = view.getUint8(position);
    if (headerSize < 12 || view.getUint32(position + 8) !== 0x2e464954) throw new FitFileError(); // ".FIT"
    const end = position + headerSize + view.getUint32(position + 4, true);
    position = readBody(view, position + headerSize, end, handle);
    view.getUint16(position); // CRC. 값은 확인하지 않지만 없으면 잘린 파일이다
    position += 2;
  } while (position < view.byteLength);
}

function readBody(view, position, end, handle) {
  const definitions = [];
  let clock = 0; // 마지막으로 읽은 시각
  while (position < end) {
    const header = view.getUint8(position++);
    const compressed = (header & 0x80) !== 0;
    if (!compressed && header & 0x40) {
      const definition = readDefinition(view, position, (header & 0x20) !== 0);
      definitions[header & 0x0f] = definition;
      position = definition.next;
      continue;
    }
    const definition = definitions[compressed ? (header >> 5) & 3 : header & 0x0f];
    if (!definition) throw new FitFileError();
    const start = position;
    position += definition.size;
    if (position > view.byteLength) throw new FitFileError();

    const get = (number) => {
      const field = definition.fields.get(number);
      if (!field) return null;
      const value = view[field.read](start + field.offset, definition.little);
      return value === field.invalid || Number.isNaN(value) ? null : value;
    };
    let timestamp = get(TIMESTAMP);
    if (compressed) {
      // 시각의 아래 5비트만 적혀 있다. 줄어들었으면 한 바퀴(32초) 돈 것이다
      const offset = header & 0x1f;
      timestamp = clock - (clock % 32) + offset + (offset < clock % 32 ? 32 : 0);
    }
    if (timestamp !== null) clock = timestamp;
    if (WANTED.has(definition.message)) handle(definition.message, get, timestamp);
  }
  return position;
}

function readDefinition(view, position, hasDeveloperFields) {
  const little = view.getUint8(position + 1) === 0;
  const message = view.getUint16(position + 2, little);
  const count = view.getUint8(position + 4);
  position += 5;
  const fields = new Map();
  let size = 0;
  for (let i = 0; i < count; i++, position += 3) {
    const width = view.getUint8(position + 1);
    const type = TYPES[view.getUint8(position + 2) & 0x1f];
    // 값이 여러 개인 배열 필드는 쓰지 않는다
    if (type && type[0] === width) {
      fields.set(view.getUint8(position), { offset: size, read: type[1], invalid: type[2] });
    }
    size += width;
  }
  if (hasDeveloperFields) {
    const extra = view.getUint8(position++);
    for (let i = 0; i < extra; i++, position += 3) size += view.getUint8(position + 1);
  }
  return { message, little, fields, size, next: position };
}
