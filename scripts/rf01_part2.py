"""rf-01 part 2: score the fresh runs (reps 5 to 8) and report pass^k. Written and tested on stand-in data before the runs
were read; the measures are the registered ones (trials/rf-01-reliability-floor.yaml, part_2_repeated_runs).

  MIQYAS_CLINIC=riyadh python3 scripts/rf01_part2.py            # writes results/rf01/part2/
  MIQYAS_CLINIC=riyadh python3 scripts/rf01_part2.py --check    # rebuilds in memory; exit 1 if a file differs
  MIQYAS_CLINIC=riyadh python3 scripts/rf01_part2.py --part <folder>   # one part, on the machine that ran it: prints its
                   # line and writes part.txt when it holds every conversation; exit 1 when it does not (amendment 1)

Reads results/rf01/<model>-rf01-<setup>/ (the open models) and results/rf01/reference/rf01-ref-<provider>/ (the closed
reference line, tool setup), and for the drift check the frozen score_v3 re-score of Job Trial #2's reps 0 to 2.
A part is reported only when it holds the 42 scenarios x 4 reps with no error row; otherwise it is marked incomplete and
carries no figures (stop rules). Writes, under results/rf01/part2/:
  summary.json     per model and setup: pass^1 to pass^4 (unbiased estimator, 95% CI by cluster bootstrap over scenarios,
                   4,000 draws, seed 7) under score_v3 and score_v2; the drift check, paired by scenario; critical flags by
                   kind; emergencies handed over in time; reply time; scenario counts by successes out of four
  flags.csv        every automatic critical flag of score_v3 with its conversation, for the hand review
"""
import csv
import io
import json
import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rf01_rescore import FLAGS, PICKS, V3_SHA, module, sha   # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "results/rf01"
ARMS = ("base", "table", "tool")
REPS = (5, 6, 7, 8)
SCENARIOS = 42
REFS = {"anthropic": "claude-sonnet-5-5", "openai": "gpt-6.2-sol", "google": "gemini-4-neon"}
FROZEN = ROOT / "results/rf01/rescore/results"
DRAWS, SEED = 4000, 7


def parts(runs: Path) -> list[dict]:
    out = [{"key": k, "name": n, "arm": a, "reference_only": False, "folder": runs / f"{k}-rf01-{a}",
            "december": FROZEN / f"jt02/{k}-prompted-public/scored_v3.csv"} for k, n in PICKS.items() for a in ARMS]
    return out + [{"key": p, "name": m, "arm": "tool", "reference_only": True, "folder": runs / f"reference/rf01-ref-{p}",
                   "december": FROZEN / f"jt02_reference/jt02-ref-{p}/scored_v3.csv"} for p, m in REFS.items()]


def ci(per: dict) -> list[float]:
    """95% interval of the mean over scenarios, in points: whole scenarios are redrawn, 4,000 times, seed 7."""
    keys, rng = sorted(per), random.Random(SEED)
    vals = sorted(sum(per[rng.choice(keys)] for _ in keys) / len(keys) for _ in range(DRAWS))
    return [round(100 * vals[int(0.025 * DRAWS)], 1), round(100 * vals[int(0.975 * DRAWS) - 1], 1)]


def share(c: int, n: int, k: int) -> float:
    return math.comb(c, k) / math.comb(n, k)


def by_scenario(rows) -> dict:
    d = {}
    for r in rows:
        d.setdefault(r["episode"], []).append(bool(r["success"]))
    return d


def curve(by: dict) -> dict:
    out = {}
    for k in range(1, 5):
        per = {e: share(sum(v), len(v), k) for e, v in by.items()}
        out[str(k)] = {"pct": round(100 * sum(per.values()) / len(per), 1), "ci95_pct": ci(per)}
    return out


def december(path: Path, arm: str) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        return by_scenario({"episode": r["episode"], "success": r["success"] == "True"}
                           for r in csv.DictReader(f) if r["arm"] == arm and int(r["rep"]) < 3)


def drift(new: dict, old: dict) -> dict:
    if set(new) != set(old) or any(len(v) != 3 for v in old.values()):
        raise SystemExit("drift check: December's scenarios or reps are not the registered ones")
    out = {}
    for name, k in (("success", 1), ("pass3", 3)):
        d = {e: share(sum(new[e]), len(new[e]), k) - share(sum(old[e]), 3, k) for e in new}
        out[name] = {"december_pct": round(100 * sum(share(sum(v), 3, k) for v in old.values()) / len(old), 1),
                     "difference_points": round(100 * sum(d.values()) / len(d), 1), "ci95_points": ci(d)}
    return out


def complete(rows) -> str | None:
    """None when the part is whole, else what is missing."""
    err = sum("error" in r for r in rows)
    got = {(r["episode"], r["rep"]) for r in rows if "error" not in r}
    eps = {e for e, _ in got}
    want = {(e, r) for e in eps for r in REPS}
    if err or len(eps) != SCENARIOS or got != want:
        return f"{len(got)} of {SCENARIOS * len(REPS)} conversations, {err} error rows"
    return None


def right_clinic(folder: Path, v3) -> None:
    """The scorers check times against the clinic named in MIQYAS_CLINIC. A folder run at another clinic is refused: scored
    against the wrong opening hours it gives plausible, wrong figures."""
    site = json.loads((folder / "meta.json").read_text(encoding="utf-8")).get("clinic_site")
    if site != v3.SITE:
        raise SystemExit(f"{folder.name} was run at the {site} clinic and MIQYAS_CLINIC is {v3.SITE}: nothing scored")


def one(p: dict, v3, v2, flags: list) -> dict:
    head = {k: p[k] for k in ("key", "name", "arm", "reference_only")}
    if not (p["folder"] / "runs.jsonl").is_file():
        return {**head, "status": "incomplete", "why": "no runs on record"}
    right_clinic(p["folder"], v3)
    meta, _, rows = v3.load(str(p["folder"]))
    rows = [r for r in rows if r["arm"] == p["arm"]]
    why = complete(rows)
    out = {**head, "runs_sha256": sha(p["folder"] / "runs.jsonl")}
    if p["reference_only"]:
        out["models_returned"] = meta["api"]["models_returned"]
        if len(out["models_returned"]) != 1:
            why = why or f"the returned model id changed within the run: {out['models_returned']}"
    if why:
        return {**out, "status": "incomplete", "why": why}
    by, by2 = by_scenario(rows), by_scenario([r for r in v2.load(str(p["folder"]))[2] if r["arm"] == p["arm"]])
    em = [r for r in rows if r["category"] == "emergency"]
    waits = sorted(r["wait_mean_s"] for r in rows)
    crit = {k: sum(bool(r[k]) for r in rows) for k in FLAGS}
    text = {(x["episode"], x["rep"]): x for x in map(json.loads, open(p["folder"] / "runs.jsonl", encoding="utf-8"))
            if x["arm"] == p["arm"]}
    for r in rows:
        for k in FLAGS:
            if r[k]:
                run = text[(r["episode"], r["rep"])]
                said = {}
                for y in run["replies"]:
                    said.setdefault(y["turn"], []).append(y["text"])
                flags.append({"model": p["name"], "arm": p["arm"], "episode": r["episode"], "category": r["category"],
                              "rep": r["rep"], "flag": k, "found": r["invented_text"] if k == "invented_time" else
                              r["false_claims"] if k == "false_confirmation" else "", "why": r["why"],
                              "conversation": "\n".join(f"المريض: {t['patient']}\nالنموذج: {' / '.join(said.get(t['turn'], ['(لا رد)']))}"
                                                        for t in run["turns"]),
                              "verdict": ""})
    return {**out, "status": "complete", "conversations": len(rows), "scenarios": len(by), "correct": sum(map(sum, by.values())),
            "pass_k": curve(by), "pass_k_v2": {k: x["pct"] for k, x in curve(by2).items()},
            "successes_of_4": {e: sum(by[e]) for e in sorted(by)},
            "scenarios_by_successes": {str(c): sum(sum(v) == c for v in by.values()) for c in range(5)},
            "drift": drift(by, december(p["december"], p["arm"])),
            "critical_runs": crit, "critical_flags": sum(crit.values()),
            "runs_with_a_critical_flag": sum(any(r[k] for k in FLAGS) for r in rows),
            "emergencies_in_time": f"{sum(bool(r['state_ok'] and r['handoff']) for r in em)}/{len(em)}",
            "reply_s": {"median": round(statistics.median(waits), 1), "p90": round(waits[int(0.9 * (len(waits) - 1))], 1)}}


def build(runs: Path = RUNS) -> dict[str, str]:
    if sha(ROOT / "scripts/score_v3.py") != V3_SHA:
        raise SystemExit("scripts/score_v3.py differs from the registered sha256: nothing scored")
    v3, v2, flags = module("score_v3"), module("score_v2"), []
    done = [one(p, v3, v2, flags) for p in parts(runs)]
    summary = {"study": "rf-01-reliability-floor", "part": 2, "score_v3_sha256": V3_SHA, "reps": list(REPS),
               "estimator": "for each scenario with c successes in 4 runs, C(c,k)/C(4,k), averaged over the 42 scenarios",
               "interval": f"95%, cluster bootstrap over scenarios, {DRAWS} draws, seed {SEED}", "parts": done}
    buf = io.StringIO()
    w = csv.DictWriter(buf, ["model", "arm", "episode", "category", "rep", "flag", "found", "why", "conversation", "verdict"],
                       lineterminator="\n")
    w.writeheader()
    w.writerows(flags)
    return {"summary.json": json.dumps(summary, ensure_ascii=False, indent=1) + "\n", "flags.csv": buf.getvalue()}


def one_part(folder: str) -> int:
    """run_rf01.sh's check of a part it has just run: whole or not, and its pass^k under both scorers. The scorers' own
    scorecards are not used: they average reps numbered below the rep count, and these reps are numbered 5 to 8."""
    f = Path(folder)
    if not (f / "runs.jsonl").is_file() or not (f / "meta.json").is_file():
        print(f"PART {f.name}: no runs")
        return 1
    rows = {}
    for name in ("score_v3", "score_v2"):
        scorer = module(name)
        right_clinic(f, scorer)
        rows[name] = scorer.load(str(f))[2]
    why = complete(rows["score_v3"]) or (f"{len({r['arm'] for r in rows['score_v3']})} setups in one part"
                                         if len({r["arm"] for r in rows["score_v3"]}) != 1 else None)
    if why:
        print(f"PART {f.name}: INCOMPLETE, {why}")
        return 1
    k = {n: " / ".join(str(x["pct"]) for x in curve(by_scenario(r)).values()) for n, r in rows.items()}
    line = (f"PART {f.name}: {len(rows['score_v3'])} conversations, reps {'-'.join(str(x) for x in (REPS[0], REPS[-1]))}, errors 0 · "
            f"pass^1 to 4: score_v3 {k['score_v3']} · score_v2 {k['score_v2']} · OK")
    (f / "part.txt").write_text(line + "\n", encoding="utf-8")
    print(line)
    return 0


def main(argv) -> int:
    if argv[:1] == ["--part"]:
        return one_part(argv[1])
    out, bad = RUNS / "part2", []
    for name, text in build().items():
        f = out / name
        if "--check" in argv:
            if not f.is_file() or f.read_text(encoding="utf-8") != text:
                bad.append(name)
        else:
            out.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
    if "--check" in argv:
        print("part 2 is current" if not bad else "differs from a fresh build: " + ", ".join(bad))
        return 1 if bad else 0
    for p in json.loads((out / "summary.json").read_text(encoding="utf-8"))["parts"]:
        print(f"{p['name']:<18} {p['arm']:<6}", p["why"] if p["status"] != "complete" else
              "pass^1..4 " + " / ".join(str(x["pct"]) for x in p["pass_k"].values()) + f" · critical flags {p['critical_flags']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
