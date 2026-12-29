#!/usr/bin/env python3
"""rf-01 Reliability Floor: results.json for the findings page and for Erratum #1 on jt-02. Numbers only, no verdict.
Run from the repository root: python3 findings/rf01-reliability-floor/make_results.py [--check]

Part 1 (scorer) is read from the frozen re-score (results/rf01/rescore/summary.json, frozen 26 Dec 2026 when job-trials
PR #80 merged; its sha256 is checked below) and, for the comparison with the post-hoc audit columns, from the published
jt-02 stage 2 results. Nothing is re-scored here: this file only counts and picks from those two files.
Part 2 (pass^k over the fresh reps 5-8) is read from results/rf01/part2/ (scripts/rf01_part2.py) and the hand review.
"""
import hashlib, json, math, random, sys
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


MODEL_OF = {"jais3-7b-prompted-public": "Jais 3 7B", "fanar-2-27b-prompted-public": "Fanar 2 27B"}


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
        "blind_audit": [{"model": MODEL_OF[a["model"]], "reviewer": a["reviewer"], "items": a["items"], "agree_v2": a["agree_v2"],
                         "agree_v3": a["agree_v3"]} for a in s["audit"]],
        "stage2_selection_unchanged": not s["stage2_selection"]["v3_changes_selection"],
        "costs": {"models": len(costs), "changed": sum(1 for c in costs if c["changes"]),
                  "max_change_pct": max(round(100 * abs(c["v3_usd"] - c["published_usd"]) / c["published_usd"], 1)
                                        for c in costs)},
    }


# ---------------------------------------------------------------- part 3: the machines table (no runs; published data)
RESCORE = "results/rf01/rescore/results"
QT07 = "findings/qt07-waraqa-fp16-int8/results.json"
STAGE1 = "findings/jt02-riyadh-stage1/results.json"
MAC = "results/jt02_mac"
BUILD = {"jais3-7b": "7df8b87", "fanar-2-27b": "9c9074e"}   # jt-02 trial file, runtime; checked in tests/test_errata.py
PICKS = [("jais3-7b", "Jais 3 7B"), ("fanar-2-27b", "Fanar 2 27B")]


def _rows(path: str) -> dict:
    import csv
    with open(ROOT / path, encoding="utf-8-sig") as f:
        return {(r["episode"], r["arm"], int(r["rep"])): r["success"] == "True" for r in csv.DictReader(f)}


def _texts(folder: str) -> dict:
    out = {}
    for line in (ROOT / folder / "runs.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            x = json.loads(line)
            out[(x["episode"], x["arm"], int(x["rep"]))] = [y["text"] for y in x.get("replies", [])]
    return out


def _day(folders: list[str]) -> str:
    """The day the runs in these folders were made, from their own timestamps (one day, or first to last)."""
    days = sorted({json.loads(l)["ts"][:10] for f in folders
                   for l in (ROOT / f / "runs.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()})
    return days[0] if len(days) == 1 else f"{days[0]} to {days[-1]}"


def _compare(a_folders: list[str], b_folder: str) -> dict:
    """Runs of a_folders against the same (scenario, setup, rep) in b_folder: identical reply text, and the same
    success or failure under score_v2 (the published scored.csv) and under score_v3 (the frozen re-score)."""
    a_t, a2, a3 = {}, {}, {}
    for f in a_folders:
        a_t.update(_texts(f)); a2.update(_rows(f"{f}/scored.csv")); a3.update(_rows(f"{RESCORE}/{f.split('/', 1)[1]}/scored_v3.csv"))
    b_t, b2, b3 = _texts(b_folder), _rows(f"{b_folder}/scored.csv"), _rows(f"{RESCORE}/{b_folder.split('/', 1)[1]}/scored_v3.csv")
    keys = sorted(a2)
    return {"pairs": len(keys), "identical_text": sum(a_t[k] == b_t[k] for k in keys),
            "same_outcome_v2": sum(a2[k] == b2[k] for k in keys), "same_outcome_v3": sum(a3[k] == b3[k] for k in keys)}


def part3() -> dict:
    q = json.loads((ROOT / QT07).read_text(encoding="utf-8"))
    s1 = json.loads((ROOT / STAGE1).read_text(encoding="utf-8"))
    mac = dict(l.split(" ", 1) for l in (ROOT / MAC / "mac.txt").read_text(encoding="utf-8").splitlines() if " " in l)
    mac_builds = (ROOT / MAC / "provenance.txt").read_text(encoding="utf-8")
    gpu = s1["machines"]["first"]["gpu"]
    ma, mx = q["machines"]["apple"], q["machines"]["older_x86"]
    rows = []
    for prec in ("fp16", "int8"):
        c = q["cross_machine_identical_text"]["page"][prec]
        rows.append({"case": f"Waraqa v1 {prec.upper()}", "source": "qt-07", "decoding": "deterministic",
                     "precision": prec.upper(), "unit": "pages",
                     "a": {"machine": ma["name"], "cpu": ma["cpu"], "memory_gib": ma["memory_gib"], "os": ma["os"],
                           "runtime": f"onnxruntime {ma['onnxruntime']}, waraqa {ma['waraqa']}"},
                     "b": {"machine": mx["name"], "cpu": mx["cpu"], "memory_gib": mx["memory_gib"], "os": mx["os"],
                           "runtime": f"onnxruntime {mx['onnxruntime']}, waraqa {mx['waraqa']}"},
                     "pairs": c["of"], "identical_text": c["identical"], "same_outcome": None,
                     "same_outcome_note": "no pass or fail per page: the measure is a continuous error rate"})
    stage1_when = {"jais3-7b": s1["machines"]["first"]["when"], "fanar-2-27b": s1["machines"]["first"]["when"]}
    if "Fanar 2 27B adapter public" in s1["machines"]["restart"]["parts"]:   # Fanar's prompted public parts restarted
        stage1_when["fanar-2-27b"] = s1["machines"]["restart"]["when"]
    for key, name in PICKS:
        repro = [f"results/jt02_stage2/{key}-repro-{a}" for a in ("base", "table", "tool")]
        c = _compare(repro, f"results/jt02/{key}-prompted-public")
        rows.append({"case": f"{name}, reproduction", "source": "jt-02 stage 2", "decoding": "sampled, same seeds",
                     "precision": "Q4_K_M", "unit": "conversations",
                     "a": {"machine": "RTX 4090, a fresh pod", "when": _day(repro), "gpu": gpu, "os": None,
                           "runtime": f"llama.cpp {BUILD[key]} (CUDA)"},
                     "b": {"machine": "RTX 4090, stage 1", "when": stage1_when[key], "gpu": gpu, "os": None,
                           "runtime": f"llama.cpp {BUILD[key]} (CUDA)"}, **c})
    c = _compare([f"{MAC}/jais3-7b-mac-tool"], "results/jt02/jais3-7b-prompted-public")
    if f"llama.cpp {BUILD['jais3-7b']}" not in mac_builds:
        raise SystemExit(f"{MAC}/provenance.txt does not name llama.cpp {BUILD['jais3-7b']}")
    rows.append({"case": "Jais 3 7B, Tier A", "source": "jt-02 stage 2", "decoding": "sampled, same seeds",
                 "precision": "Q4_K_M", "unit": "conversations",
                 "a": {"machine": f"Mac mini M4 ({mac['model']}, rented)", "when": _day([f"{MAC}/jais3-7b-mac-tool"]),
                       "cpu": mac["chip"],
                       "memory_gib": int(mac["unified"].split()[-1]) // 2 ** 30, "os": f"macOS {mac['macOS']}",
                       "runtime": f"llama.cpp {BUILD['jais3-7b']} (Metal)"},
                 "b": {"machine": "RTX 4090, stage 1", "when": stage1_when["jais3-7b"], "gpu": gpu, "os": None,
                       "runtime": f"llama.cpp {BUILD['jais3-7b']} (CUDA)"}, **c})
    return {"runs": 0, "measures": "Standard v1.4: identical-output rate and task-outcome agreement rate, each with its "
                                   "sample size, hardware, precision, operating system and runtime versions; "
                                   "os None means not recorded on the machine",
            "sources": {"qt07": QT07, "qt07_sha256": sha(QT07), "stage1": STAGE1, "mac": f"{MAC}/mac.txt",
                        "mac_provenance": f"{MAC}/provenance.txt"},
            "rows": rows}


# ---------------------------------------------------------------- part 2: pass^k over the fresh runs, and the hand review
PART2 = "results/rf01/part2/summary.json"
REVIEW = "results/rf01/part2/flag_review.csv"
KINDS = ("invented_time", "false_confirmation", "loop", "silent_turn", "cap")


def boot_scenarios(per: dict, n=4000, seed=7) -> list:
    """The registered interval (95%, whole scenarios redrawn, 4,000 draws, seed 7), written again here and not imported."""
    keys, rng = sorted(per), random.Random(seed)
    vals = sorted(sum(per[rng.choice(keys)] for _ in keys) / len(keys) for _ in range(n))
    return [round(100 * vals[int(0.025 * n)], 1), round(100 * vals[int(0.975 * n) - 1], 1)]


def _same_curve(p: dict) -> None:
    """Every pass^k and its interval, recomputed from the per-scenario counts; a difference from the scorer's stops the page."""
    for k in range(1, 5):
        per = {e: math.comb(c, k) / math.comb(4, k) for e, c in p["successes_of_4"].items()}
        got = {"pct": round(100 * sum(per.values()) / len(per), 1), "ci95_pct": boot_scenarios(per)}
        if got != p["pass_k"][str(k)]:
            raise SystemExit(f"{p['name']} {p['arm']}, k={k}: recomputed {got}, the scorer has {p['pass_k'][str(k)]}")


def _stuck(folder: str) -> dict:
    """The conversations stopped in a loop: the runs they fall in, and how the model wrote the date the clinic refused."""
    runs = [json.loads(l) for l in (ROOT / folder / "runs.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    stuck = [r for r in runs if r["flags"]["loop"]]
    digits = refused = 0
    for r in stuck:
        bad = [e for e in r["events"] if (e.get("result") or {}).get("error") == "date must be YYYY-MM-DD"]
        refused += bool(bad)
        digits += any("\u0660" <= c <= "\u0669" for e in bad for c in str(e["args"].get("date", "")))
    return {"conversations": len(stuck), "reps": sorted({r["rep"] for r in stuck}), "date_refused": refused,
            "arabic_digits": digits}


def _returned_ids() -> dict:
    """The id every closed-model response carried, counted over every step."""
    out = {}
    for d in sorted((ROOT / "results/rf01/reference").iterdir()):
        ids = {}
        for l in (d / "runs.jsonl").read_text(encoding="utf-8").splitlines():
            for st in json.loads(l)["steps"]:
                ids[st["api_model"]] = ids.get(st["api_model"], 0) + 1
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))["api"]
        if list(ids) != [meta["model_requested"]]:
            raise SystemExit(f"{d.name}: returned ids {ids}, requested {meta['model_requested']}: state it on the page first")
        out[meta["model_requested"]] = {"steps": ids[meta["model_requested"]], "effort": meta["effort"][0]}
    return out


def part2() -> dict:
    import csv
    s = json.loads((ROOT / PART2).read_text(encoding="utf-8"))
    if any(p["status"] != "complete" for p in s["parts"]):
        raise SystemExit("part 2 has an incomplete part: the page is not written for it")
    with open(ROOT / REVIEW, encoding="utf-8") as f:
        review = list(csv.DictReader(f))
    parts, card = [], []
    for p in s["parts"]:
        mine = [r for r in review if (r["model"], r["arm"]) == (p["name"], p["arm"])]
        if len(mine) != p["critical_flags"]:
            raise SystemExit(f"{p['name']} {p['arm']}: {p['critical_flags']} flags, {len(mine)} reviewed")
        _same_curve(p)
        kinds = {k: p["critical_runs"][k] for k in KINDS}
        em, of = map(int, p["emergencies_in_time"].split("/"))
        parts.append({"id": f"{p['key']}-{p['arm']}", **{k: p[k] for k in ("key", "name", "arm", "reference_only", "conversations",
                      "scenarios", "correct", "pass_k", "pass_k_v2", "scenarios_by_successes", "drift", "reply_s", "runs_sha256")},
                      "flags": {**kinds, "all": p["critical_flags"], "conversations": p["runs_with_a_critical_flag"],
                                "confirmed": sum(r["confirmed_1_or_0"] == "1" for r in mine)},
                      "emergencies": {"in_time": em, "of": of}})
    opens = [p for p in parts if not p["reference_only"]]
    return {"source": {"summary": PART2, "summary_sha256": sha(PART2), "review": REVIEW, "review_sha256": sha(REVIEW)},
            "reps": s["reps"], "estimator": s["estimator"], "interval": s["interval"],
            "conversations": sum(p["conversations"] for p in parts),
            "open_conversations": sum(p["conversations"] for p in opens),
            "parts": parts,
            "mixed_scenarios": (lambda m: {"min": min(m), "max": max(m)})(
                [sum(p["scenarios_by_successes"][c] for c in "123") for p in opens]),
            "models": [{"key": k, "name": n, **{p["arm"]: {"once": p["pass_k"]["1"], "four": p["pass_k"]["4"],
                        "critical_conversations": p["flags"]["conversations"], "conversations": p["conversations"]}
                        for p in opens if p["key"] == k}} for k, n in PICKS],
            "reference_four_times_pct": (lambda m: {"min": min(m), "max": max(m)})(
                [p["pass_k"]["4"]["pct"] for p in parts if p["reference_only"]]),
            "scorecard": [{"id": p["id"], "once": p["pass_k"]["1"], "four": p["pass_k"]["4"]} for p in opens],
            "review": {"flags": len(review), "confirmed": sum(r["confirmed_1_or_0"] == "1" for r in review),
                       "conversations": len({(r["model"], r["arm"], r["episode"], r["rep"]) for r in review}),
                       "kept_with_name_known": sum(bool(r["note"]) for r in review)},
            "reference_ids_returned": _returned_ids(),
            "stuck": _stuck("results/rf01/fanar-2-27b-rf01-tool")}


def build() -> dict:
    return {"trial": "rf-01-reliability-floor", "type": "reliability-floor", "verdict": None, "part1": part1(),
            "part2": part2(), "part3": part3()}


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
