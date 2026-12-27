#!/usr/bin/env python3
"""rf-01 Reliability Floor: results.json for the findings page and for Erratum #1 on jt-02. Numbers only, no verdict.
Run from the repository root: python3 findings/rf01-reliability-floor/make_results.py [--check]

Part 1 (scorer) is read from the frozen re-score (results/rf01/rescore/summary.json, frozen 26 Dec 2026 when job-trials
PR #80 merged; its sha256 is checked below) and, for the comparison with the post-hoc audit columns, from the published
jt-02 stage 2 results. Nothing is re-scored here: this file only counts and picks from those two files.
Part 2 (pass^4, the fresh reps 5-8) and part 3 (the machines table) are added when their data is on record.
"""
import hashlib, json, sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
SUMMARY = "results/rf01/rescore/summary.json"
SUMMARY_SHA = "7296b36d115c158775f37ca749505785cc9ddb87df18390e43d9e3f32f41f9de"   # frozen (A211)
STAGE2 = "findings/jt02-riyadh-stage2/results.json"
TRIAL = "trials/rf-01-reliability-floor.yaml"
ARMS = ("base", "table", "tool")


def sha(path: str) -> str:
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def biggest(items):
    """The largest change in success points, with where it is; ties go to the first in file order."""
    best = None
    for where, pts in items:
        if best is None or pts > best["points"]:
            best = {"points": pts, **where}
    return best


def part1() -> dict:
    got = sha(SUMMARY)
    if got != SUMMARY_SHA:
        raise SystemExit(f"{SUMMARY}: sha256 {got[:12]}..., not the frozen {SUMMARY_SHA[:12]}...: nothing written")
    s = json.loads((ROOT / SUMMARY).read_text(encoding="utf-8"))
    st2 = json.loads((ROOT / STAGE2).read_text(encoding="utf-8"))
    folders = s["folders"]

    def moves(pick):
        return [({"folder": f["label"], "arm": a}, f["arms"][a]["success_points"])
                for f in folders if pick(f) for a in ARMS if a in f["arms"] and f["arms"][a]["success_points"] is not None]

    stage1 = moves(lambda f: f["folder"].startswith("results/jt02/"))
    open_all = moves(lambda f: not f["reference_only"])
    reference = moves(lambda f: f["folder"].startswith("results/jt02_reference/"))
    api_slice = moves(lambda f: f["folder"].startswith("results/jt02_stage2/api_slice/"))
    private = [({"part": p["part"], "arm": a}, p["arms"][a]["success_points"])
               for p in s["private_set"]["parts"] for a in ARMS]

    by = {f["folder"]: f for f in folders}
    checked = equal = 0                     # score_v3 against the page's post-hoc audit columns, closed models
    for sect, fmt in (("reference_line", "results/jt02_reference/jt02-ref-{}"),
                      ("prayer_slice", "results/jt02_stage2/api_slice/jt02-ref-{}-slice")):
        for m in st2[sect]["models"]:
            if "posthoc_arms" not in m:
                continue
            for a in ARMS:
                checked += 1
                equal += m["posthoc_arms"][a]["success_pct"] == by[fmt.format(m["key"])]["arms"][a]["v3"]["success_pct"]

    reg = yaml.safe_load((ROOT / TRIAL).read_text(encoding="utf-8"))["part_1_scorer"]
    withdrawn = reg.get("withdrawn") or []
    ps = s["private_set"]
    cleared = [r for r in ps["ruled"] if r["ruling"].startswith("v3 is right")]
    costs = s["costs_stage2_page"]
    return {
        "source": {"summary": SUMMARY, "summary_sha256": got, "stage2": STAGE2, "stage2_sha256": sha(STAGE2), "trial": TRIAL,
                   "score_v2_sha256": s["scorers"]["v2_sha256"], "score_v3_sha256": s["scorers"]["v3_sha256"]},
        "fixes": len(reg["fixes"]),
        "withdrawn": 1 if isinstance(withdrawn, str) else len(withdrawn),
        "conversations": s["totals"]["conversations"],
        "folders": s["totals"]["folders"],
        "changed": s["totals"]["changed_conversations"],
        "fail_to_pass": s["totals"]["fail_to_pass"],
        "pass_to_fail": s["totals"]["pass_to_fail"],
        "v2_reproduced": {"public": s["published_v2_reproduced"]["equal"],
                          "public_of": s["published_v2_reproduced"]["checked"],
                          "private": ps["published_v2_reproduced"]["equal"],
                          "private_of": ps["published_v2_reproduced"]["checked"]},
        "private_fail_to_pass": ps["fail_to_pass"],
        "max_points": {"stage1": biggest(stage1), "open_models": biggest(open_all), "private": biggest(private),
                       "reference_line": biggest(reference), "prayer_slice_api": biggest(api_slice)},
        "posthoc_audit": {"checked": checked, "equal_to_v3": equal},
        "private_flags": {"confirmed_by_hand": ps["picks_flags_confirmed_by_hand"],
                          "kept_by_v3": ps["picks_flags_kept_by_v3"], "cleared": len(cleared),
                          "cleared_runs": [{"part": r["part"], "run": r["run"], "flag": r["flag"], "date": r["date"]}
                                           for r in cleared]},
        "stage2_selection_unchanged": not s["stage2_selection"]["v3_changes_selection"],
        "costs": {"models": len(costs), "changed": sum(1 for c in costs if c["changes"]),
                  "max_change_pct": max(round(100 * abs(c["v3_usd"] - c["published_usd"]) / c["published_usd"], 1)
                                        for c in costs)},
    }


def build() -> dict:
    return {"study": "rf-01-reliability-floor", "type": "reliability-floor", "verdict": None, "part1": part1()}


def main(argv) -> int:
    out = HERE / "results.json"
    text = json.dumps(build(), ensure_ascii=False, indent=1) + "\n"
    if "--check" in argv:
        same = out.is_file() and out.read_text(encoding="utf-8") == text
        print("results.json is current" if same else "results.json differs from a fresh build")
        return 0 if same else 1
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
