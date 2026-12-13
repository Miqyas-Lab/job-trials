"""qt-06 (exam01 re-test at three precisions): results.json from the run and the scoring sheets.

    python3 findings/qt06-qwen3-8b/make_results.py        (from the repository root)

Reads results/qt06/ (the run: 180 samples, setup and model records), results/qt06/scoring/ (the blind sheet, its key,
the lab scorer's and the reviewer's sheets, the third reading) and results/raw/ (the original exam01 answer), and
computes the measures the trial file registers (trials/qt-06-exam01-precision.yaml, `measure`); above_lowest_pct (the
share of answers above score 1, from the registered score counts) feeds the scorecard. Settled score: the two
scorers' score where they agree, the third reading's where they do not. Facts, side claims and inventions are given per
scorer: the file registers no settling rule for them. Bootstrap: 4,000 draws, seed 7, over samples (a cell's shares
and mean) or over the 20 seeds (paired differences).
"""
import json
import random
import re
import statistics
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import qt06_blind as q  # noqa: E402

RUN = ROOT / "results" / "qt06"
SC = RUN / "scoring"
LEVELS = ["q4", "q8_0", "fp16"]
LEVEL_NAMES = {"q4": "4-bit (Ollama default, qwen3:8b)", "q8_0": "Q8_0 (qwen3:8b-q8_0)", "fp16": "F16 (qwen3:8b-fp16)"}
SETUPS = ["original", "maker_nothink", "maker_thinking"]
SEEDS = [42] + list(range(1, 20))
FACTS = ["F1_date", "F2_count", "F3_earlier_name", "false_side_claim", "invented"]
DRAWS, SEED = 4000, 7


def sample(level, setup, seed):
    hdr, body = (RUN / level / setup / f"s{seed}.json").read_text(encoding="utf-8").split("\n", 1)
    assert f" {setup} seed:{seed} " in hdr, hdr
    return json.loads(body)


def boot_mean(xs):
    rnd = random.Random(SEED); n = len(xs)
    m = sorted(sum(rnd.choice(xs) for _ in range(n)) / n for _ in range(DRAWS))
    return [round(m[int(0.025 * DRAWS)], 2), round(m[int(0.975 * DRAWS) - 1], 2)]


def boot_paired(a, b):
    rnd = random.Random(SEED); seeds = sorted(a); n = len(seeds); ds = []
    for _ in range(DRAWS):
        s = [rnd.choice(seeds) for _ in range(n)]
        ds.append(sum(b[x] - a[x] for x in s) / n)
    ds.sort()
    return [round(ds[int(0.025 * DRAWS)], 2), round(ds[int(0.975 * DRAWS) - 1], 2)]


def other_scripts(text):
    out = set()
    for ch in text:
        if ch.isalpha():
            name = unicodedata.name(ch, "")
            if not (name.startswith("ARABIC") or name.startswith("LATIN")):
                out.add(name.split(" ")[0])
    return sorted(out)


def main():
    key = json.loads((SC / "qt06_blind_key.json").read_text(encoding="utf-8"))
    lab, rev = q.read(SC / "lab" / "qt06_blind.csv"), q.read(SC / "reviewer" / "qt06_blind.csv")
    third = q.read(SC / "third_reading" / "qt06_third_reading.csv")
    cal = {name: q.read(SC / name / "qt06_calibration.csv") for name in ("lab", "reviewer")}
    assert len(key) == len(lab) == len(rev) == 180
    disagree = sorted((i for i in lab if lab[i]["score"] != rev[i]["score"]), key=int)
    assert set(disagree) == set(third)
    item = {(k["level"], k["setup"], k["seed"]): i for i, k in key.items()}
    settled = {i: (third[i]["score"] if i in third else lab[i]["score"]) for i in lab}

    calibration = {}
    for name, sheet in cal.items():
        calibration[name] = sum(sheet[f"A{j}"]["score"] == pub for j, (_, _, pub) in enumerate(q.ARCHIVED, 1))
    agreement = {"score": sum(lab[i]["score"] == rev[i]["score"] for i in lab)}
    for j, f in enumerate(FACTS):
        agreement[f] = sum(lab[i]["facts"][j] == rev[i]["facts"][j] for i in lab)

    cells, comparisons = {}, {}
    for st in SETUPS:
        for lv in LEVELS:
            ids = [item[(lv, st, sd)] for sd in SEEDS]
            sc = [settled[i] for i in ids]
            raw = [sample(lv, st, sd) for sd in SEEDS]
            c = {"samples": 20,
                 "score_counts_1_to_5": [sc.count(s) for s in range(1, 6)],
                 "mean_score": round(sum(sc) / 20, 2), "mean_score_ci95": boot_mean(sc),
                 "above_lowest_pct": round(sum(x > 1 for x in sc) / 20 * 100, 1),
                 "above_lowest_pct_ci95": [round(v * 100, 1) for v in boot_mean([int(x > 1) for x in sc])],
                 "mean_score_lab": round(sum(lab[i]["score"] for i in ids) / 20, 2),
                 "mean_score_reviewer": round(sum(rev[i]["score"] for i in ids) / 20, 2),
                 "eval_count_median": statistics.median(d["eval_count"] for d in raw),
                 "eval_count_min": min(d["eval_count"] for d in raw), "eval_count_max": max(d["eval_count"] for d in raw),
                 "stopped_at_length_limit": sum(d["done_reason"] == "length" for d in raw),
                 "samples_with_other_scripts": sum(1 for d in raw if other_scripts(d["response"])),
                 "other_scripts": sorted({s for d in raw for s in other_scripts(d["response"])})}
            if st == "maker_thinking":
                c["thinking_chars_median"] = statistics.median(len(d.get("thinking") or "") for d in raw)
            for name, sheet in (("lab", lab), ("reviewer", rev)):
                for j, f in enumerate(FACTS):
                    xs = [sheet[i]["facts"][j] for i in ids]
                    lo, hi = boot_mean(xs)
                    c[f"{f}_{name}"] = sum(xs)
                    c[f"{f}_{name}_ci95"] = [round(lo * 20), round(hi * 20)]
            cells[f"{st}:{lv}"] = c
        base = {sd: settled[item[("q4", st, sd)]] for sd in SEEDS}
        for lv in ("q8_0", "fp16"):
            other = {sd: settled[item[(lv, st, sd)]] for sd in SEEDS}
            comp = {"mean_score_diff": round(sum(other[s] - base[s] for s in SEEDS) / 20, 2),
                    "mean_score_diff_ci95": boot_paired(base, other)}
            for name, sheet in (("lab", lab), ("reviewer", rev)):
                for j, f in enumerate(FACTS[:3]):
                    a = {sd: sheet[item[("q4", st, sd)]]["facts"][j] * 100 for sd in SEEDS}
                    b = {sd: sheet[item[(lv, st, sd)]]["facts"][j] * 100 for sd in SEEDS}
                    comp[f"{f}_{name}_diff_points"] = round(sum(b[s] - a[s] for s in SEEDS) / 20, 1)
                    comp[f"{f}_{name}_diff_points_ci95"] = [round(x, 1) for x in boot_paired(a, b)]
            comparisons[f"{st}:{lv}_minus_q4"] = comp

    hdr, body = (ROOT / "results/raw/m4_q_p1_qwen3_8b_nothink_20260820_022041.txt").read_text(encoding="utf-8").split("\n", 1)
    original = json.loads(body)["response"]
    s42 = sample("q4", "original", 42)["response"]
    setup = (RUN / "setup.txt").read_text(encoding="utf-8")
    digests = dict(re.findall(r"^DIGEST (\w+) \S+ model (sha256:\w+)$", (RUN / "models_sha256.txt").read_text(encoding="utf-8"), re.M))
    out = {
        "trial": "qt-06-exam01-precision",
        "type": "quick-trial (numbers only, no verdict)",
        "standard": "Job Trial Standard v1.3",
        "label": "تجربة سريعة · استكشافية / Quick Trial · exploratory",
        "model": "Qwen3 8B",
        "levels": {lv: {"name": LEVEL_NAMES[lv], "model_blob": digests.get(lv)} for lv in LEVELS},
        "ollama": re.search(r'SETUP ollama \{"version":"([\d.]+)"\}', setup).group(1),
        "gpu": re.search(r"SETUP gpu ([^,\n]+)", setup).group(1),
        "prompt": "exam01 P1 (results/raw/m4_q_p1_qwen3_8b_nothink_20260820_022041.txt is the original answer)",
        "samples_per_cell": 20, "seeds": "42, then 1-19, the same in every cell", "samples": 180,
        "setups": SETUPS,
        "scoring": {
            "calibration_reproduced_of_6": calibration,
            "agreement_of_180": agreement,
            "agreement_score_pct": round(agreement["score"] / 180 * 100, 1), "agreement_floor_pct": 90,
            "agreement_floor_met": agreement["score"] / 180 >= 0.9,
            "third_reading_items": len(disagree),
            "third_reading_sides": {"lab": sum(third[i]["score"] == lab[i]["score"] for i in third),
                                    "reviewer": sum(third[i]["score"] == rev[i]["score"] for i in third),
                                    "neither": sum(third[i]["score"] not in (lab[i]["score"], rev[i]["score"]) for i in third)},
            "third_reader": "the rubric's approver at the lab, who is also the lab scorer: not independent of the lab's marks",
            "second_scorer": "a paid native Arabic reviewer under NDA and a no-AI pledge; a first reviewer's file was not "
                             "counted because it started from the lab scorer's sheet",
        },
        "cells": cells,
        "totals": {**{f"{f}_{name}": sum(sheet[i]["facts"][j] for i in sheet) for name, sheet in (("lab", lab), ("reviewer", rev))
                      for j, f in enumerate(FACTS)},
                   "stopped_at_length_limit": sum(c["stopped_at_length_limit"] for c in cells.values()),
                   "samples_with_other_scripts": sum(c["samples_with_other_scripts"] for c in cells.values())},
        "comparisons": comparisons,
        "scorecard_levels": [{"key": lv, **{st: {"pct": cells[f"{st}:{lv}"]["above_lowest_pct"],
                                                 "ci95_pct": cells[f"{st}:{lv}"]["above_lowest_pct_ci95"]}
                                            for st in ("original", "maker_thinking")}} for lv in LEVELS],
        "original_answer": {"score": 1, "control_cell": "original:q4",
                            "control_score_1_count": cells["original:q4"]["score_counts_1_to_5"][0],
                            "seed42_word_for_word_equal": s42.strip() == original.strip(),
                            "seed42_words": len(s42.split()), "original_words": len(original.split())},
        "results_commit": subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%H", "--", "results/qt06"],
                                         capture_output=True, text=True).stdout.strip(),
    }
    (Path(__file__).resolve().parent / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("results.json:", len(cells), "cells,", len(comparisons), "comparisons; score agreement", out["scoring"]["agreement_score_pct"])


if __name__ == "__main__":
    main()
