"""Cross-check the blind audit's answers against the registered truth (not part of the registered audit; a quality
check of the reviewer; python3 results/qt07/audit/check_against_truth.py <answers.csv> <out.csv>). For each place: does each reading's span occur in the page's truth as a word sequence, and
which reading's span plus two words each side lies closer to the truth (infix edit distance)."""
import csv, collections, importlib.util, json, sys
from pathlib import Path
JT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("s", JT / "scripts/qt07_score.py"); s = importlib.util.module_from_spec(spec); spec.loader.exec_module(s)
TRUTH = JT / "results/qt07/truth"
HERE = Path(__file__).resolve().parent
items = {it["id"]: {"r1": it["reading_1"], "r2": it["reading_2"]} for it in json.load(open(HERE / "items.json", encoding="utf-8"))}
key = {r["item"]: r for r in csv.DictReader(open(HERE / "audit_key.csv", encoding="utf-8"))}
ans = {r["item"]: r["answer"] for r in csv.DictReader(open(sys.argv[1], encoding="utf-8"))}

def infix(p, t):
    prev = [0] * (len(t) + 1)
    for i, pc in enumerate(p, 1):
        cur = [i] + [0] * len(t)
        for j, tc in enumerate(t, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (pc != tc))
        prev = cur
    return min(prev)

def contains(tokens, span):
    n = len(span)
    return n > 0 and any(tokens[i:i + n] == span for i in range(len(tokens) - n + 1))

rows = []
for iid, it in items.items():
    k = key[iid]; t = s.common((TRUTH / f"{k['page_id']}.txt").read_text(encoding="utf-8")); tok = t.split()
    def ctx(r):
        b = r["before"].split()[-2:]; a = r["after"].split()[:2]
        return " ".join(b + r["span"].split() + a)
    r1, r2 = it["r1"], it["r2"]
    fp, i8 = (r1, r2) if k["fp16_shown"] == "1" else (r2, r1)
    d_fp, d_i8 = infix(ctx(fp), t), infix(ctx(i8), t)
    in_fp, in_i8 = contains(tok, fp["span"].split()), contains(tok, i8["span"].split())
    if in_fp and not in_i8: v = "fp16"
    elif in_i8 and not in_fp: v = "int8"
    elif in_fp and in_i8: v = "both_in_truth"
    else: v = "fp16_closer" if d_fp < d_i8 else "int8_closer" if d_i8 < d_fp else "tie"
    a = ans[iid]; rv = {"1": "fp16" if k["fp16_shown"] == "1" else "int8", "2": "int8" if k["fp16_shown"] == "1" else "fp16"}.get(a, a)
    rows.append({"item": iid, "reviewer": rv, "truth_check": v, "d_fp16": d_fp, "d_int8": d_i8})
m = collections.Counter((r["reviewer"], r["truth_check"]) for r in rows)
for (rv, tv), n in sorted(m.items()): print(f"reviewer {rv:8} truth {tv:14} {n}")
with open(sys.argv[2], "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
