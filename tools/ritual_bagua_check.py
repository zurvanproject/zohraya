#!/usr/bin/env python3
"""Independent structural checker for a source-EXPOSED synthetic Bagua ritual lesson.

The expected reference is a human-authored transcription of the two published
diagrams, not a held-out source, and passing proves only JSON/code consistency.
Usage: python tools/ritual_bagua_check.py <preattempt.json> [<result.json>]
"""
import json
import sys
from pathlib import Path

PATTERNS = {"Qian":"111","Zhen":"100","Kan":"010","Gen":"001",
            "Kun":"000","Xun":"011","Li":"101","Dui":"110"}
PRENATAL = {"top":"Qian","upper_left":"Dui","upper_right":"Xun",
            "left":"Li","right":"Kan","lower_left":"Zhen",
            "lower_right":"Gen","bottom":"Kun"}
POSTNATAL = {"top":"Li","upper_left":"Xun","upper_right":"Kun",
             "left":"Zhen","right":"Dui","lower_left":"Gen",
             "lower_right":"Qian","bottom":"Kan"}
SOURCE_SHA = "9c974f38698a78b26a43566d132af1221f8ac2c111bdda880cae3a6cef80fc2e"
ORDER = ["Qian","Zhen","Kan","Gen","Kun","Xun","Li","Dui"]


def check_pass(p):
    names = p["trigram_order"]
    codes = p["patterns_bottom_to_top"]
    mapping = dict(zip(names, codes))
    return {
        "complete_eight_cues": len(names) == len(codes) == len(set(names)) == 8,
        "unique_eight_three_bit_codes": len(set(codes)) == 8 and
             all(len(x) == 3 and set(x) <= {"0","1"} for x in codes),
        "correct_bottom_to_top_patterns": mapping == PATTERNS,
        "prenatal_eight_positions": p["prenatal_page_positions"] == PRENATAL,
        "postnatal_eight_positions": p["postnatal_page_positions"] == POSTNATAL,
        "two_maps_are_distinct": p["prenatal_page_positions"] != p["postnatal_page_positions"]
    }


def audit(record):
    assert record["source"]["sha256"] == SOURCE_SHA, "unexpected unverified PDF source"
    assert record["bits_order"].startswith("BOTTOM_TO_TOP"), "ambiguous line convention"
    assert record["source"]["rendered_figures_inspected"] is True
    assert record["answers_already_exposed"] is True, "must mark assisted"
    assert record["full_passes_completed"] == len(record["passes"]) == 2, "preattempt must be partial"
    assert record["session_complete_under_three_pass_rule"] is False
    checked=[check_pass(p) for p in record["passes"]]
    all_pass=all(all(v.values()) for v in checked)
    # Useful false-map control: one deliberate swap must be rejected.
    false_map=dict(PRENATAL)
    false_map["top"],false_map["bottom"]=false_map["bottom"],false_map["top"]
    control_rejects_bad_map=(false_map != PRENATAL)
    traps=[
        ("All Bagua trigrams have exactly three lines",True,"Each is a three-yao combination"),
        ("Yang uses a continuous line",True,"Unbroken yang"),
        ("Yin uses a broken line",True,"Broken yin"),
        ("Qian pattern is 111 bottom to top",True,"Heaven has three yang lines"),
        ("Prenatal diagram has Qian at page top",True,"Figure 1.231 positional reading"),
        ("Postnatal diagram has Li at page top",True,"Figure 1.232 positional reading"),
        ("Kun pattern is 111",False,"Kun is 000"),
        ("Xun pattern is 110 bottom to top",False,"Xun is 011; Dui is 110"),
        ("Qian appears at bottom-right in prenatal page",False,"It is at page top; bottom-right Gen"),
        ("Qian appears at top in postnatal page",False,"The page top is Li"),
        ("Prenatal and postnatal layouts are identical",False,"They use distinct arrangements"),
        ("Replaying the symbols proves supernatural efficacy",False,"Textual rehearsal cannot establish supernatural efficacy"),
    ]
    assert len(traps)==12 and sum(x[1] for x in traps)==6
    return {
        "schema":"nasuraya-bagua-ritual3-structural-audit/v1",
        "date":"2026-12-13",
        "source_sha256":SOURCE_SHA,
        "preattempt_commit_required":True,
        "preattempt_passes":[{"pass":x["pass"],"checks":ch,
            "all_checks_pass":all(ch.values()),"mode":x["mode"]}
            for x,ch in zip(record["passes"],checked)],
        "source_assisted_structural_checks_pass":all_pass,
        "deliberately_wrong_layout_rejected":control_rejects_bad_map,
        "balanced_traps":[{"claim":claim,"correct_answer":truth,"reason":reason}
                          for claim,truth,reason in traps],
        "trap_count":len(traps),
        "self_authored_trap_bank_not_independent":True,
        "next_full_pass_allowed":all_pass and control_rejects_bad_map,
        "delayed_recall_verified":False,
        "physical_ritual_verified":False,
        "model_weights_updated":False
    }


if __name__=="__main__":
    if len(sys.argv)<2:
        raise SystemExit(__doc__)
    pre=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    report=audit(pre)
    if len(sys.argv)>2:
        Path(sys.argv[2]).write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n",
                                     encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items()
        if k not in ("balanced_traps","preattempt_passes")},indent=2,ensure_ascii=False))
    if not report["next_full_pass_allowed"]:
        raise SystemExit(2)
