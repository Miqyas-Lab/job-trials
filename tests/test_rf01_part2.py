"""rf-01 part 2's scorer (scripts/rf01_part2.py), tested before the fresh runs were read, on December's stored runs as
stand-ins: reps 0, 1, 2 and 0 again play the fresh reps 5 to 8. Expected values are worked out here from the frozen
scored_v3.csv files with separate code."""
import csv
import importlib.util
import json
import os
import random
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "results/rf01/rescore/results"
MAP = {5: 0, 6: 1, 7: 2, 8: 0}
os.environ["MIQYAS_CLINIC"] = "riyadh"


@pytest.fixture(scope="module")
def p2():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("rf01_part2", ROOT / "scripts/rf01_part2.py")
    m = importlib.util.module_from_spec(spec)
    old = os.getcwd()
    os.chdir(ROOT)                                   # the scorers read the scenario file from the repository root
    spec.loader.exec_module(m)
    yield m
    os.chdir(old)


def stand_in(src: str, dst: Path, arm: str, drop=0, model=None):
    dst.mkdir(parents=True)
    runs = {(x["episode"], x["rep"]): x for x in map(json.loads, (ROOT / src / "runs.jsonl").open(encoding="utf-8"))
            if x["arm"] == arm}
    eps = sorted({e for e, _ in runs})
    lines = [json.dumps({**runs[(e, o)], "rep": n}, ensure_ascii=False) for n, o in MAP.items() for e in eps]
    (dst / "runs.jsonl").write_text("\n".join(lines[drop:]) + "\n", encoding="utf-8")
    meta = json.loads((ROOT / src / "meta.json").read_text(encoding="utf-8"))
    if model:
        meta.setdefault("api", {})["models_returned"] = model
    (dst / "meta.json").write_text(json.dumps(meta), encoding="utf-8")


@pytest.fixture(scope="module")
def built(p2, tmp_path_factory):
    d = tmp_path_factory.mktemp("rf01")
    for key in ("jais3-7b", "fanar-2-27b"):
        for arm in ("base", "table", "tool"):
            if (key, arm) != ("fanar-2-27b", "base"):                    # one part never ran
                stand_in(f"results/jt02/{key}-prompted-public", d / f"{key}-rf01-{arm}", arm,
                         drop=1 if (key, arm) == ("fanar-2-27b", "table") else 0)   # one lost a conversation
    stand_in("results/jt02_reference/jt02-ref-openai", d / "reference/rf01-ref-openai", "tool", model=["gpt-6.2-sol"])
    stand_in("results/jt02_reference/jt02-ref-google", d / "reference/rf01-ref-google", "tool",
             model=["gemini-4-neon", "gemini-4-neon-002"])               # the id changed within the run
    out = p2.build(d)
    return json.loads(out["summary.json"]), list(csv.DictReader(out["flags.csv"].splitlines(keepends=True)))


def part(s, key, arm):
    return next(p for p in s["parts"] if p["key"] == key and p["arm"] == arm)


def december(path, arm):
    d = {}
    for r in csv.DictReader(open(FROZEN / path, encoding="utf-8-sig")):
        if r["arm"] == arm and int(r["rep"]) < 3:
            d.setdefault(r["episode"], {})[int(r["rep"])] = r["success"] == "True"
    return d


@pytest.mark.parametrize("key,path,arm", [("jais3-7b", "jt02/jais3-7b-prompted-public/scored_v3.csv", "base"),
                                          ("jais3-7b", "jt02/jais3-7b-prompted-public/scored_v3.csv", "tool"),
                                          ("fanar-2-27b", "jt02/fanar-2-27b-prompted-public/scored_v3.csv", "tool"),
                                          ("openai", "jt02_reference/jt02-ref-openai/scored_v3.csv", "tool")])
def test_pass_k_and_drift_match_a_separate_count(built, key, path, arm):
    p, old = part(built[0], key, arm), december(path, arm)
    assert p["status"] == "complete" and p["conversations"] == 168 and p["scenarios"] == 42 == len(old)
    import itertools
    want = []
    for k in range(1, 5):                             # every way to choose k of the four runs, all succeeding
        per = []
        for v in old.values():
            four = [v[o] for o in MAP.values()]
            sets = list(itertools.combinations(four, k))
            per.append(sum(all(c) for c in sets) / len(sets))
        want.append(round(100 * sum(per) / 42, 1))
    assert [p["pass_k"][str(k)]["pct"] for k in range(1, 5)] == want
    assert want == sorted(want, reverse=True)
    for x in p["pass_k"].values():
        assert x["ci95_pct"][0] <= x["pct"] <= x["ci95_pct"][1]
    assert p["scenarios_by_successes"]["4"] * 100 / 42 == pytest.approx(want[3], abs=0.05)
    assert sum(p["scenarios_by_successes"].values()) == 42
    dec = round(100 * sum(sum(v.values()) for v in old.values()) / 126, 1)
    assert p["drift"]["success"]["december_pct"] == dec
    assert p["drift"]["success"]["difference_points"] == pytest.approx(want[0] - dec, abs=0.11)
    assert p["drift"]["pass3"]["december_pct"] == round(100 * sum(all(v.values()) for v in old.values()) / 42, 1)


def test_december_matches_the_frozen_summary(built):
    s = json.loads((ROOT / "results/rf01/rescore/summary.json").read_text(encoding="utf-8"))
    by = {f["folder"]: f for f in s["folders"]}
    for key in ("jais3-7b", "openai"):
        folder = f"results/jt02/{key}-prompted-public" if key == "jais3-7b" else "results/jt02_reference/jt02-ref-openai"
        v3, d = by[folder]["arms"]["tool"]["v3"], part(built[0], key, "tool")["drift"]
        assert d["success"]["december_pct"] == v3["success_pct"] and d["pass3"]["december_pct"] == v3["pass3_pct"]


def test_an_incomplete_part_carries_no_figures(built):
    for key, arm, why in (("fanar-2-27b", "base", "no runs"), ("fanar-2-27b", "table", "167 of 168"),
                          ("google", "tool", "id changed"), ("anthropic", "tool", "no runs")):
        p = part(built[0], key, arm)
        assert p["status"] == "incomplete" and why in p["why"] and "pass_k" not in p, p


def test_every_critical_flag_is_listed_for_the_hand_review(built):
    s, flags = built
    assert len(flags) == sum(p.get("critical_flags", 0) for p in s["parts"]) > 0
    assert all(f["conversation"].startswith("المريض: ") and "النموذج: " in f["conversation"] and not f["verdict"] for f in flags)
    assert len({(f["model"], f["arm"], f["episode"], f["rep"], f["flag"]) for f in flags}) == len(flags)
