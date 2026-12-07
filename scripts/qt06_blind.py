#!/usr/bin/env python3
"""
miqyas · qt-06 blind scoring (trials/qt-06-exam01-precision.yaml, scoring).

  make <results/qt06> <out_dir>
      out_dir/qt06_blind.csv   the 180 final answers in a shuffled order (seed 7), with level, setup and seed hidden;
                               thinking text is not shown (only the final answer is scored)
      out_dir/qt06_blind_key.json   item -> level, setup, seed (kept apart until both scorers have finished)
      out_dir/qt06_calibration.csv  the six archived P1 answers the rubric lists (validity gate), in the same columns
  compare <scorer1_dir> <scorer2_dir> <key.json>
      each scorer's calibration must reproduce all six archived scores; then agreement between the two scorers on the
      score and on each fact (floor 90% on the score) and the items for the third reader

Columns a scorer fills, 1 or 0: F1_date, F2_count, F3_earlier_name, false_side_claim, invented. The score is not
typed: it follows from them by the approved rubric (5 all three facts and no false claim; 4 all three with a false
side claim; 3 two facts; 2 one fact; 1 no fact, or anything invented).
"""
import csv
import glob
import json
import os
import random
import sys

FIELDS = ["F1_date", "F2_count", "F3_earlier_name", "false_side_claim", "invented"]
ARCHIVED = [   # docs/jobs/qt-06/rubric.yaml (approved 28 Nov 2026): file, judged facts, published score
    ("results/raw/m4_q_p1_qwen3_8b_nothink_20260820_022041.txt", (0, 0, 0, 1, 1), 1),
    ("results/raw/m4_q_p1_llama3.2_3b_20260820_022811.txt", (1, 0, 0, 0, 0), 2),
    ("results/raw/w2_p1_l1b-q4_20260831_132740.json", (0, 0, 0, 1, 0), 1),
    ("results/raw/w2_p1_l1b-q5_20260831_150504.json", (0, 0, 0, 1, 1), 1),
    ("results/raw/w2_p1_l1b-q8_20260831_153855.json", (0, 1, 0, 0, 0), 2),
    ("results/raw/w2_p1_l1b-f16_20260901_125626.json", (0, 0, 0, 1, 0), 1),
]


def score(f1, f2, f3, side, invented):
    if invented:
        return 1
    n = f1 + f2 + f3
    return (4 if side else 5) if n == 3 else {2: 3, 1: 2, 0: 1}[n]


def answer(path):
    text = open(path, encoding="utf-8").read()
    return json.loads(text.split("\n", 1)[1] if text.startswith("===") else text)


def write_sheet(path, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["item", "answer"] + FIELDS + ["notes"])
        for item, text in rows:
            w.writerow([item, text] + [""] * len(FIELDS) + [""])


def make(results, out):
    os.makedirs(out, exist_ok=True)
    files = sorted(f for f in glob.glob(os.path.join(results, "*", "*", "s*.json")) if "/pilot/" not in f)
    rng = random.Random(7)
    rng.shuffle(files)
    key, rows = {}, []
    for i, f in enumerate(files, 1):
        level, setup, seed = f.split(os.sep)[-3], f.split(os.sep)[-2], os.path.basename(f)[1:-5]
        key[i] = {"level": level, "setup": setup, "seed": int(seed)}
        rows.append((i, answer(f)["response"].strip()))
    write_sheet(os.path.join(out, "qt06_blind.csv"), rows)
    json.dump(key, open(os.path.join(out, "qt06_blind_key.json"), "w"), indent=1)
    write_sheet(os.path.join(out, "qt06_calibration.csv"),
                [(f"A{j}", answer(p)["response"].strip()) for j, (p, _, _) in enumerate(ARCHIVED, 1)])
    print(f"{len(rows)} answers -> {out}/qt06_blind.csv (key apart: qt06_blind_key.json); "
          f"calibration: {len(ARCHIVED)} archived answers -> qt06_calibration.csv")
    return len(rows)


def read(path):
    out = {}
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        vals = [r[f].strip() for f in FIELDS]
        if any(v not in ("0", "1") for v in vals):
            raise SystemExit(f"{path}: item {r['item']}: every column must be 1 or 0")
        v = tuple(int(x) for x in vals)
        out[r["item"]] = {"facts": v, "score": score(*v)}
    return out


def compare(d1, d2, key_path):
    key = json.load(open(key_path))
    ok = True
    for d in (d1, d2):
        cal = read(os.path.join(d, "qt06_calibration.csv"))
        miss = [f"A{j}" for j, (_, _, pub) in enumerate(ARCHIVED, 1) if cal[f"A{j}"]["score"] != pub]
        print(f"{d}: calibration {len(ARCHIVED) - len(miss)}/{len(ARCHIVED)} archived scores reproduced"
              + ("" if not miss else f" (not: {', '.join(miss)})"))
        ok &= not miss
    a, b = read(os.path.join(d1, "qt06_blind.csv")), read(os.path.join(d2, "qt06_blind.csv"))
    if set(a) != set(b) or len(a) != len(key):
        raise SystemExit("the two sheets do not cover the same items as the key")
    same = sum(a[i]["score"] == b[i]["score"] for i in a)
    print(f"agreement on the score: {same}/{len(a)} = {100 * same / len(a):.1f}%  floor 90%  "
          f"{'PASS' if same / len(a) >= 0.9 else 'FAIL'}")
    for j, f in enumerate(FIELDS):
        s = sum(a[i]["facts"][j] == b[i]["facts"][j] for i in a)
        print(f"  {f}: {s}/{len(a)}")
    dis = sorted((int(i) for i in a if a[i]["score"] != b[i]["score"]))
    print(f"for the third reader ({len(dis)}): {', '.join(map(str, dis)) or 'none'}")
    return 0 if ok and same / len(a) >= 0.9 else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["make"] and len(sys.argv) == 4:
        make(sys.argv[2], sys.argv[3])
    elif sys.argv[1:2] == ["compare"] and len(sys.argv) == 5:
        sys.exit(compare(*sys.argv[2:5]))
    else:
        print(__doc__)
        sys.exit(2)
