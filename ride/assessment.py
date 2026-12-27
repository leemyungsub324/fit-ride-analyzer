"""기어, 페달링, 페이싱, 지구력을 정해진 기준으로 평가한다.

수치로 확인되는 것만 말하고, 기록이 없거나 추정이 약하면 '판단 보류'로 둔다.
"""

from dataclasses import dataclass

from ride.gears import LOW_CADENCE

GOOD, FAIR, POOR, UNKNOWN = "좋음", "보통", "개선", "판단 보류"


@dataclass(frozen=True)
class Verdict:
    area: str
    level: str
    reason: str  # 근거 수치
    advice: str | None = None  # 다음에 바꿔볼 것


def assess(
    gear: dict | None, style: dict | None, balance: dict | None, pacing: dict | None,
    halves: list[dict] | None, decoupling: float | None, ftp_low: bool, new_cog: int | None,
) -> list[Verdict]:
    return [
        assess_gears(gear, new_cog),
        assess_pedaling(style, balance),
        assess_pacing(pacing, halves, ftp_low),
        assess_endurance(halves, decoupling),
    ]


def highlights(verdicts: list[Verdict]) -> tuple[Verdict | None, list[Verdict]]:
    """잘한 점 하나와 고칠 점. 기준에 걸린 것이 없으면 억지로 채우지 않는다."""
    good = next((v for v in verdicts if v.level == GOOD), None)
    fixes = [v for level in (POOR, FAIR) for v in verdicts if v.level == level and v.advice]
    return good, fixes[:3]


def assess_gears(gear: dict | None, new_cog: int | None) -> Verdict:
    area = "기어"
    if gear is None:
        return Verdict(area, UNKNOWN, "오르막에서 속도와 케이던스를 함께 기록한 구간이 없습니다.")
    if gear["input_wrong"]:
        return Verdict(
            area, UNKNOWN,
            f"입력한 기어보다 가벼운 기어비가 오르막의 {gear['total']['too_light']:.0%}에서 나왔습니다. "
            "체인링, 스프라켓, 바퀴 둘레를 확인해 주세요.",
        )
    total = gear["total"]
    share = total["low_share"]
    if total["verdict"] == "유지":
        return Verdict(area, GOOD, f"오르막에서 {LOW_CADENCE}rpm 아래로 떨어진 시간이 {share:.0%}뿐입니다.")

    level = POOR if share >= 0.4 else FAIR
    lowest = "×".join(map(str, gear["lowest"]))
    reason = f"오르막의 {share:.0%}를 {LOW_CADENCE}rpm 미만으로 밟았습니다(그때 평균 {total['low_cadence']:.0f}rpm). "
    if total["verdict"] == "부족":
        reason += f"그중 {total['at_lowest_share']:.0%}는 이미 가장 가벼운 {lowest}였습니다."
        advice = "더 가벼운 기어가 필요합니다."
        if new_cog and total["cadence_new"]:
            advice += (
                f" 스프라켓을 {new_cog}T까지 넓히면 같은 속도에서 "
                f"{total['low_cadence']:.0f}rpm이 {total['cadence_new']:.0f}rpm으로 올라갑니다."
            )
        return Verdict(area, level, reason, advice)
    reason += f"그중 {1 - total['at_lowest_share']:.0%}는 더 가벼운 기어가 남아 있었습니다."
    advised = "×".join(map(str, total["advised"]))
    advice = (
        f"오르막에서 {LOW_CADENCE}rpm 아래로 떨어지기 전에 가볍게 바꿔보세요. "
        f"{advised} 정도면 같은 속도에서 {total['cadence_advised']:.0f}rpm입니다."
    )
    if not gear["lowest_used"]:
        advice += f" 다만 {lowest}을 쓴 기록이 없으니 실제 스프라켓이 맞는지 확인해 주세요."
    return Verdict(area, level, reason, advice)


def assess_pedaling(style: dict | None, balance: dict | None) -> Verdict:
    area = "페달링"
    if style is None:
        return Verdict(area, UNKNOWN, "파워와 케이던스 기록이 모두 10분 이상 있어야 합니다.")
    reasons = [
        f"평균 {style['cadence']:.0f}rpm, 토크 {style['torque']:.0f}Nm이고 "
        f"무겁게 밟은 시간이 {style['heavy']:.0%}입니다."
    ]
    advice = []
    points = 0
    if style["heavy"] >= 0.15:
        points += 2 if style["heavy"] >= 0.3 else 1
        advice.append("힘을 많이 쓰는 구간에서 한 단 가볍게 놓고 70rpm 이상을 유지해 보세요.")
    change = style["change"]
    if change and change["cadence"] <= -5:
        # 토크까지 늘었으면 단순히 힘이 빠진 것이 아니라 더 무겁게 밟게 된 것이다
        points += 1
        heavier = change["torque"] > 0
        reasons.append(
            f"비슷한 경사에서 후반 케이던스가 {-change['cadence']:.0f}rpm 낮아졌"
            + (f"고 토크는 {change['torque']:.0f}Nm 늘었습니다." if heavier else "습니다.")
        )
        advice.append("후반에는 의식적으로 가벼운 기어를 써서 케이던스를 지켜보세요.")
    if balance:
        side = "오른발" if balance["right"] >= 50 else "왼발"
        stronger = max(balance["right"], 100 - balance["right"])
        drift = abs(balance["second"] - balance["first"])
        if stronger >= 53:
            points += 1
            reasons.append(f"{side} 비중이 {stronger:.0f}%입니다.")
            advice.append("좌우 차이가 계속되면 클릿과 안장 위치를 확인해 보세요.")
        if drift >= 2:
            points += 1
            reasons.append(f"좌우 균형이 후반에 {drift:.0f}%p 달라졌습니다.")
    level = GOOD if points == 0 else FAIR if points == 1 else POOR
    return Verdict(area, level, " ".join(reasons), " ".join(advice) or None)


def assess_pacing(pacing: dict | None, halves: list[dict] | None, ftp_low: bool) -> Verdict:
    area = "페이싱"
    if pacing and pacing["drop"] is not None:
        drop = pacing["drop"]
        over = [] if ftp_low else [c for c in pacing["climbs"] if c["over"] and not c["late"]]
        trend = "줄었습니다" if drop >= 0 else "늘었습니다"
        reason = f"후반 오르막의 파워가 전반 오르막보다 {abs(drop):.0f}% {trend}."
        if over:
            hardest = max(over, key=lambda c: c["intensity"] / c["limit"])
            reason = (
                f"전반의 {hardest['number']}번 오르막을 FTP의 {hardest['intensity']:.0%}로 올랐습니다"
                f"(권장 {hardest['limit']:.0%} 이하). " + reason
            )
            advice = (
                f"{hardest['number']}번 같은 초반 오르막은 "
                f"{hardest['power'] / hardest['intensity'] * hardest['limit']:.0f}W 아래로 올라보세요."
            )
            return Verdict(area, POOR if drop >= 10 else FAIR, reason, advice)
        if ftp_low:
            reason += " FTP 입력값이 낮아 보여 강도는 평가하지 않았습니다."
        if drop < 10:
            return Verdict(area, GOOD, reason)
        return Verdict(
            area, POOR if drop >= 20 else FAIR, reason, "초반 오르막의 파워를 조금 낮춰 끝까지 고르게 써보세요."
        )
    if not halves or not halves[0]["avg_power"] or halves[1]["avg_power"] is None:
        return Verdict(area, UNKNOWN, "20분 이상 이동한 파워 기록이 있어야 합니다.")
    drop = (1 - halves[1]["avg_power"] / halves[0]["avg_power"]) * 100
    trend = "줄었습니다" if drop >= 0 else "늘었습니다"
    reason = f"전반과 후반에 비교할 오르막이 없어 전체 평균으로 보면, 후반 파워가 {abs(drop):.0f}% {trend}."
    if drop < 10:
        return Verdict(area, GOOD, reason)
    return Verdict(area, POOR if drop >= 20 else FAIR, reason, "전반 파워를 조금 낮춰 끝까지 고르게 써보세요.")


def assess_endurance(halves: list[dict] | None, decoupling: float | None) -> Verdict:
    area = "지구력"
    if decoupling is None:
        return Verdict(area, UNKNOWN, "20분 이상 이동한 파워와 심박 기록이 모두 있어야 합니다.")
    if sum(half["moving_time"] for half in halves) < 3600:
        return Verdict(area, UNKNOWN, "이동 시간이 1시간보다 짧아 지구력을 평가하지 않습니다.")
    if decoupling <= 5:
        change = f"{decoupling:.0f}%만 줄었습니다" if decoupling >= 0.5 else "줄지 않았습니다"
        return Verdict(area, GOOD, f"같은 심박으로 내는 파워가 후반에 {change}.")
    return Verdict(
        area, POOR if decoupling > 10 else FAIR,
        f"같은 심박으로 내는 파워가 후반에 {decoupling:.0f}% 줄었습니다. 5% 이하가 기준입니다.",
        "낮은 강도로 오래 타는 라이딩을 늘리고, 물과 보급을 일찍 시작해 보세요.",
    )
