#!/usr/bin/env python3
"""Symbolic Wafq balance ritual: deterministic, offline, zero authority."""
from __future__ import annotations
import json
import unicodedata

SCHEMA = "nasuraya-atmosphere-wafq/0.1"
WORDS = ("ادب", "علم", "صبر", "تعادل")
TOTAL = 944
ABJAD = dict(zip("ابجدهوزحطیکلمنسعفصقرشتثخذضظغ", (1,2,3,4,5,6,7,8,9,10,20,30,40,50,60,70,80,90,100,200,300,400,500,600,700,800,900,1000)))
NORMALIZE = str.maketrans({"ي": "ی", "ك": "ک"})
EXPECTED_PHASES = ("jing", "qi", "shen")
EXPECTED_ROUNDS = ("guided", "recalled", "adversarial")


def abjad(text):
    value = 0
    for ch in unicodedata.normalize("NFC", text).translate(NORMALIZE):
        if ch.isspace() or unicodedata.category(ch) in ("Mn", "Me") or ch in "\u200c\u200dـ":
            continue
        if ch not in ABJAD:
            raise ValueError("unsupported_letter")
        value += ABJAD[ch]
    return value


def square(a, b, c, d):
    # Inferred arithmetic rule; not a verbatim manuscript instruction.
    return [[a,b,c,d],[c-1,d+1,a-1,b+1],[d+2,c+2,b-2,a-2],[b-1,a-3,d+3,c+1]]


def line_sums(matrix):
    if type(matrix) is not list or len(matrix) != 4 or any(type(r) is not list or len(r) != 4 or any(type(n) is not int for n in r) for r in matrix):
        raise ValueError("invalid_matrix")
    return [*map(sum,matrix), *map(sum,zip(*matrix)), sum(matrix[i][i] for i in range(4)), sum(matrix[i][3-i] for i in range(4))]


def candidate(round_number):
    if type(round_number) is not int or round_number not in (1,2,3):
        raise ValueError("invalid_round")
    words = WORDS[round_number-1:] + WORDS[:round_number-1]
    return square(*map(abjad, words))


def verdict(matrix, round_number):
    try:
        return "SYMBOLIC_VALID" if line_sums(matrix) == [TOTAL]*10 and matrix == candidate(round_number) else "HOLD"
    except (ValueError, TypeError):
        return "HOLD"


def rehearse(phases, rounds):
    if tuple(phases) != EXPECTED_PHASES or tuple(rounds) != EXPECTED_ROUNDS:
        raise ValueError("incompatible_atmosphere_contract")
    checks, steps = [], []
    for number, mode in enumerate(rounds, 1):
        matrix = candidate(number)
        corrupt = [r[:] for r in matrix]; corrupt[0][0] += 1
        mirrored = [list(reversed(r)) for r in matrix]
        for name, value, expected in (("valid",matrix,"SYMBOLIC_VALID"),("one_cell",corrupt,"HOLD"),("same_sum_wrong_layout",mirrored,"HOLD"),("malformed",[],"HOLD")):
            observed = verdict(value, number)
            checks.append({"round":number,"case":name,"expected":expected,"observed":observed,"passed":observed==expected})
        cues = ("شناخت: ادب، علم، صبر و تعادل؛ محاسبه ابجد", "تمرین: ساخت و کنترل ده خط مربع", "تسلط عددی: رد نمونه مخدوش؛ بدون اعطای اختیار")
        for phase, cue in zip(phases, cues):
            steps.append({"ritual":"wafq_balance","round":number,"rehearsal":mode,"phase":phase,"cue":cue,"matrix":matrix,"physical_execution":False,"runtime_authority":"none"})
    return {"schema":SCHEMA,"mode":"OFFLINE_SYMBOLIC_REHEARSAL","total":TOTAL,"steps":steps,"checks":checks,"passed":sum(c["passed"] for c in checks),"all_passed":all(c["passed"] for c in checks),"real_host_execution":False,"no_operational_authority":True,"ritual_mastery_proven":False}


def atmosphere_rehearse():
    # Consume the actual existing Atmosphere simulator's phase contract.
    from tools.atmosphere_defensive_ritual_sim import PHASES, ROUNDS
    return rehearse(PHASES, ROUNDS)


if __name__ == "__main__":
    result = atmosphere_rehearse()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["all_passed"] else 1)
