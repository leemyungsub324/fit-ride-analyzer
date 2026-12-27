// 기어, 페달링, 페이싱, 지구력을 정해진 기준으로 평가한다.
// 수치로 확인되는 것만 말하고, 기록이 없거나 추정이 약하면 '판단 보류'로 둔다.
import { gearName, percent } from "./format.js";
import { LOW_CADENCE } from "./gears.js";

export const GOOD = "좋음", FAIR = "보통", POOR = "개선", UNKNOWN = "판단 보류";

/** reason은 근거 수치, advice는 다음에 바꿔볼 것(없으면 null). */
export const verdict = (area, level, reason, advice = null) => ({ area, level, reason, advice });

const n = (value, digits = 0) => value.toFixed(digits);

export const assess = ({ gear, newCog, pedaling, sides, pacing, parts, drift, ftpLow }) => [
  assessGears(gear, newCog),
  assessPedaling(pedaling, sides),
  assessPacing(pacing, parts, ftpLow),
  assessEndurance(parts, drift),
];

/** 잘한 점 하나와 고칠 점. 기준에 걸린 것이 없으면 억지로 채우지 않는다. */
export function highlights(verdicts) {
  const fixes = [POOR, FAIR].flatMap((level) => verdicts.filter((v) => v.level === level && v.advice));
  return { good: verdicts.find((v) => v.level === GOOD) ?? null, fixes: fixes.slice(0, 3) };
}

function assessGears(gear, newCog) {
  const area = "기어";
  if (!gear) return verdict(area, UNKNOWN, "오르막에서 속도와 케이던스를 함께 기록한 구간이 없습니다.");
  const { total } = gear;
  if (gear.input_wrong) {
    return verdict(area, UNKNOWN,
      `입력한 기어보다 가벼운 기어비가 오르막의 ${percent(total.too_light)}에서 나왔습니다. `
      + "체인링, 스프라켓, 바퀴 둘레를 확인해 주세요.");
  }
  if (total.verdict === "유지") {
    return verdict(area, GOOD, `오르막에서 ${LOW_CADENCE}rpm 아래로 떨어진 시간이 ${percent(total.low_share)}뿐입니다.`);
  }
  const level = total.low_share >= 0.4 ? POOR : FAIR;
  const lowest = gearName(gear.lowest);
  const reason = `오르막의 ${percent(total.low_share)}를 ${LOW_CADENCE}rpm 미만으로 밟았습니다`
    + `(그때 평균 ${n(total.low_cadence)}rpm). `;
  if (total.verdict === "부족") {
    const wider = newCog && total.cadence_new
      ? ` 스프라켓을 ${newCog}T까지 넓히면 같은 속도에서 ${n(total.low_cadence)}rpm이 ${n(total.cadence_new)}rpm으로 올라갑니다.`
      : "";
    return verdict(area, level, `${reason}그중 ${percent(total.at_lowest_share)}는 이미 가장 가벼운 ${lowest}였습니다.`,
      `더 가벼운 기어가 필요합니다.${wider}`);
  }
  const unsure = gear.lowest_used ? "" : ` 다만 ${lowest}을 쓴 기록이 없으니 실제 스프라켓이 맞는지 확인해 주세요.`;
  return verdict(area, level, `${reason}그중 ${percent(1 - total.at_lowest_share)}는 더 가벼운 기어가 남아 있었습니다.`,
    `오르막에서 ${LOW_CADENCE}rpm 아래로 떨어지기 전에 가볍게 바꿔보세요. `
    + `${gearName(total.advised)} 정도면 같은 속도에서 ${n(total.cadence_advised)}rpm입니다.${unsure}`);
}

function assessPedaling(style, balance) {
  const area = "페달링";
  if (!style) return verdict(area, UNKNOWN, "파워와 케이던스 기록이 모두 10분 이상 있어야 합니다.");
  const reasons = [
    `평균 ${n(style.cadence)}rpm, 토크 ${n(style.torque)}Nm이고 무겁게 밟은 시간이 ${percent(style.heavy)}입니다.`,
  ];
  const advice = [];
  let points = 0;
  if (style.heavy >= 0.15) {
    points += style.heavy >= 0.3 ? 2 : 1;
    advice.push("힘을 많이 쓰는 구간에서 한 단 가볍게 놓고 70rpm 이상을 유지해 보세요.");
  }
  const { change } = style;
  if (change && change.cadence <= -5) {
    // 토크까지 늘었으면 단순히 힘이 빠진 것이 아니라 더 무겁게 밟게 된 것이다
    points += 1;
    reasons.push(`비슷한 경사에서 후반 케이던스가 ${n(-change.cadence)}rpm 낮아졌`
      + (change.torque > 0 ? `고 토크는 ${n(change.torque)}Nm 늘었습니다.` : "습니다."));
    advice.push("후반에는 의식적으로 가벼운 기어를 써서 케이던스를 지켜보세요.");
  }
  if (balance) {
    const stronger = Math.max(balance.right, 100 - balance.right);
    const drift = Math.abs(balance.second - balance.first);
    if (stronger >= 53) {
      points += 1;
      reasons.push(`${balance.right >= 50 ? "오른발" : "왼발"} 비중이 ${n(stronger)}%입니다.`);
      advice.push("좌우 차이가 계속되면 클릿과 안장 위치를 확인해 보세요.");
    }
    if (drift >= 2) {
      points += 1;
      reasons.push(`좌우 균형이 후반에 ${n(drift)}%p 달라졌습니다.`);
    }
  }
  return verdict(area, points === 0 ? GOOD : points === 1 ? FAIR : POOR, reasons.join(" "), advice.join(" ") || null);
}

function assessPacing(pacing, parts, ftpLow) {
  const area = "페이싱";
  const trend = (drop) => `${n(Math.abs(drop))}% ${drop >= 0 ? "줄었습니다" : "늘었습니다"}.`;
  if (pacing && pacing.drop !== null) {
    const { drop } = pacing;
    const over = ftpLow ? [] : pacing.climbs.filter((c) => c.over && !c.late);
    const reason = `후반 오르막의 파워가 전반 오르막보다 ${trend(drop)}`;
    if (over.length) {
      const hardest = over.reduce((a, b) => (b.intensity / b.limit > a.intensity / a.limit ? b : a));
      return verdict(area, drop >= 10 ? POOR : FAIR,
        `전반의 ${hardest.number}번 오르막을 FTP의 ${percent(hardest.intensity)}로 올랐습니다`
        + `(권장 ${percent(hardest.limit)} 이하). ${reason}`,
        `${hardest.number}번 같은 초반 오르막은 `
        + `${n((hardest.power / hardest.intensity) * hardest.limit)}W 아래로 올라보세요.`);
    }
    const note = ftpLow ? " FTP 입력값이 낮아 보여 강도는 평가하지 않았습니다." : "";
    if (drop < 10) return verdict(area, GOOD, reason + note);
    return verdict(area, drop >= 20 ? POOR : FAIR, reason + note, "초반 오르막의 파워를 조금 낮춰 끝까지 고르게 써보세요.");
  }
  if (!parts || !parts[0].avg_power || parts[1].avg_power === null) {
    return verdict(area, UNKNOWN, "20분 이상 이동한 파워 기록이 있어야 합니다.");
  }
  const drop = (1 - parts[1].avg_power / parts[0].avg_power) * 100;
  const reason = `전반과 후반에 비교할 오르막이 없어 전체 평균으로 보면, 후반 파워가 ${trend(drop)}`;
  if (drop < 10) return verdict(area, GOOD, reason);
  return verdict(area, drop >= 20 ? POOR : FAIR, reason, "전반 파워를 조금 낮춰 끝까지 고르게 써보세요.");
}

function assessEndurance(parts, drift) {
  const area = "지구력";
  if (drift === null) return verdict(area, UNKNOWN, "20분 이상 이동한 파워와 심박 기록이 모두 있어야 합니다.");
  if (parts[0].moving_time + parts[1].moving_time < 3600) {
    return verdict(area, UNKNOWN, "이동 시간이 1시간보다 짧아 지구력을 평가하지 않습니다.");
  }
  if (drift <= 5) {
    const change = drift >= 0.5 ? `${n(drift)}%만 줄었습니다` : "줄지 않았습니다";
    return verdict(area, GOOD, `같은 심박으로 내는 파워가 후반에 ${change}.`);
  }
  return verdict(area, drift > 10 ? POOR : FAIR,
    `같은 심박으로 내는 파워가 후반에 ${n(drift)}% 줄었습니다. 5% 이하가 기준입니다.`,
    "낮은 강도로 오래 타는 라이딩을 늘리고, 물과 보급을 일찍 시작해 보세요.");
}
