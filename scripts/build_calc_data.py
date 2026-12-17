#!/usr/bin/env python3
"""The cost calculator's data (CSO-ADR-007, 17 Dec 2026): data/calculator.json, built from jt-02's raw runs and results.

    python3 scripts/build_calc_data.py           writes data/calculator.json
    python3 scripts/build_calc_data.py --check   fails if data/calculator.json differs from what this script writes

Every number comes from these files; none is typed:
- API path: results/jt02_reference/jt02-ref-<provider>/ (runs.jsonl per-call tokens and cost, meta.json prices and
  run date, scored.csv success). Main runs only (reps 0-2), date-tool setup, public scenarios: the same runs as the
  Stage 2 reference line. Means scale a month; the median is shown as one typical conversation.
- Open models: results/jt02/<model>-prompted-public/ on the RTX 4090 (the Stage 2 picks), results/jt02_mac/ on the
  Mac mini M4. Active seconds per conversation = the sum of the model calls' wall time, one conversation at a time.
  The rental rate is the one the Stage 2 cost chart used (findings/jt02-riyadh-stage2/results.json).
The output tokens are what each provider billed as output, reasoning or thinking tokens included (scripts/run_v2.py:
Anthropic output_tokens, OpenAI output_tokens, Google candidates + thoughts), and each call's cost is
(input - cached) x input price + cached x cached price + output x output price; the script checks that sum.
"""
from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R1, RM, RR = ROOT / "results/jt02", ROOT / "results/jt02_mac", ROOT / "results/jt02_reference"
S2 = ROOT / "findings/jt02-riyadh-stage2/results.json"
OUT = ROOT / "data/calculator.json"
PRIMARY = (0, 1, 2)                      # reps 0-2: every success rate; reps 3-4 are safety reps (Stage 2 make_results)
REFS = [("anthropic", "Anthropic"), ("openai", "OpenAI"), ("google", "Google")]
OPEN = [("jais3-7b", "Jais 3 7B"), ("fanar-2-27b", "Fanar 2 27B")]
HOURS_PER_MONTH = 730


def runs(folder: Path) -> list[dict]:
    return [json.loads(l) for l in (folder / "runs.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


def scored(folder: Path) -> list[dict]:
    with open(folder / "scored.csv", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main_tool(rs: list[dict]) -> list[dict]:
    return [r for r in rs if r.get("arm") == "tool" and int(r.get("rep", 0)) in PRIMARY]


def success(folder: Path) -> dict:
    rs = [r for r in scored(folder) if r["arm"] == "tool" and int(r["rep"]) in PRIMARY]
    k = sum(r["success"] == "True" for r in rs)
    return {"success_pct": round(100 * k / len(rs), 1), "correct": k, "runs": len(rs)}


def rnd(x, n=2):
    return round(x, n)


def api_entry(key: str, provider: str) -> dict:
    folder = RR / f"jt02-ref-{key}"
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    api = meta["api"]
    prices = api["prices_usd_per_mtok"]
    convs = [r for r in main_tool(runs(folder)) if r.get("steps")]
    inp, cached, out, cost = [], [], [], []
    for r in convs:
        i = sum(s.get("prompt_n") or 0 for s in r["steps"])
        c = sum(s.get("cached_n") or 0 for s in r["steps"])
        o = sum(s.get("gen_n") or 0 for s in r["steps"])
        usd = sum(s.get("api_cost_usd") or 0 for s in r["steps"])
        expect = ((i - c) * prices["in"] + c * prices["cached"] + o * prices["out"]) / 1e6
        if abs(expect - usd) > 1e-6 * max(1, len(r["steps"])):
            raise ValueError(f"{key} {r['episode']} rep {r['rep']}: cost {usd} != tokens x prices {expect}")
        inp.append(i); cached.append(c); out.append(o); cost.append(usd)
    s = success(folder)
    total = sum(cost)
    return {"key": key, "provider": provider, "model_id": api["model_requested"],
            "models_returned": api.get("models_returned"), "effort": ", ".join(api.get("effort") or []),
            "run_date": api["run_date_utc"], "prices_usd_per_mtok": prices, "prices_read": api["run_date_utc"],
            "conversations": len(convs), "error_rows_skipped": len(main_tool(runs(folder))) - len(convs),
            # means kept to 6 decimals (cost to 9), so mean tokens x prices equals the mean billed cost
            "mean": {"input_tokens": rnd(statistics.mean(inp), 6), "cached_tokens": rnd(statistics.mean(cached), 6),
                     "output_tokens": rnd(statistics.mean(out), 6), "cost_usd": rnd(statistics.mean(cost), 9)},
            "median": {"input_tokens": statistics.median(inp), "output_tokens": statistics.median(out),
                       "cost_usd": rnd(statistics.median(cost), 6)},
            **s, "cost_per_correct_usd": rnd(total / s["correct"], 6)}


def active_seconds(folder: Path, main_only: bool) -> list[float]:
    rs = [r for r in runs(folder) if r.get("arm") == "tool" and r.get("steps")]
    if main_only:
        rs = [r for r in rs if int(r.get("rep", 0)) in PRIMARY]
    return [sum(s.get("wall_s") or 0 for s in r["steps"]) for r in rs]


def machine(secs: list[float], **extra) -> dict:
    mean = statistics.mean(secs)
    return {"status": "measured", "conversations": len(secs), "active_s_mean": rnd(mean, 2),
            "active_s_median": rnd(statistics.median(secs), 2),
            "conversations_per_hour": math.floor(3600 / mean), **extra}


def open_entry(key: str, name: str, mac: dict) -> dict:
    folder = R1 / f"{key}-prompted-public"
    entry = {"key": key, "name": name, "tool_path": "prompted-JSON adapter", **success(folder),
             "machines": {"rtx4090": machine(active_seconds(folder, True), source=str(folder.relative_to(ROOT)))}}
    m = next(x for x in mac["models"] if x["key"] == key)
    if m["result"] == "fits":
        secs = active_seconds(RM / f"{key}-mac-tool", False)
        entry["machines"]["mac_m4_32gb"] = machine(secs, source=f"results/jt02_mac/{key}-mac-tool")
    else:
        entry["machines"]["mac_m4_32gb"] = {"status": "does_not_fit", "source": "results/jt02_mac/fit.txt",
                                            "note": "swap rose during the run", "conversations": m["conversations_run"]}
    return entry


def build() -> dict:
    s2 = json.loads(S2.read_text(encoding="utf-8"))
    price, mac = s2["cost_chart"]["price"], s2["tier_a_mac"]
    api = [api_entry(k, p) for k, p in REFS]
    models = [open_entry(k, n, mac) for k, n in OPEN]
    # the open models' cost per correct conversation, as the Stage 2 cost chart computes it, must come out the same
    for m in models:
        pt = next(p for p in s2["cost_chart"]["points"] if p["model"] == m["name"])
        secs = sum(active_seconds(R1 / f"{m['key']}-prompted-public", True))
        if round(price["usd_per_hour"] * secs / 3600 / m["correct"], 5) != pt["cost_usd"] or m["success_pct"] != pt["success_pct"]:
            raise ValueError(f"{m['name']}: does not reproduce the Stage 2 cost chart")
    for a in api:
        ref = next(x for x in s2["reference_line"]["models"] if x["key"] == a["key"])
        if round(a["cost_per_correct_usd"], 4) != ref["cost_per_correct_tool_usd"] or a["success_pct"] != ref["arms"]["tool"]["success_pct"]:
            raise ValueError(f"{a['key']}: does not reproduce the Stage 2 reference line")
    typical = runs(RR / "jt02-ref-anthropic")
    turns = [len(r["turns"]) for r in main_tool(typical) if r.get("turns")]
    words = [sum(len((t.get("patient") or "").split()) for t in r["turns"]) for r in main_tool(typical) if r.get("turns")]
    mac_runs = [r["ts"][:10] for m in models for k, mc in m["machines"].items() if k == "mac_m4_32gb" and mc["status"] == "measured"
                for r in runs(ROOT / mc["source"])]
    dates = [a["prices_read"] for a in api] + [price["read"]] + mac_runs
    return {
        "version": "1.0",
        "decision": "CSO-ADR-007",
        "updated": max(d for d in dates if d),
        "job": {"trial": "jt-02", "page": "/findings/jt02-riyadh-stage2/",
                "what": "WhatsApp front desk of a Riyadh dental clinic, patients writing in Najdi Arabic",
                "scope": "public scenarios, date-tool setup, main runs (reps 0-2), scored by score_v2 as registered",
                "typical_conversation": {"patient_messages": statistics.median(turns), "patient_words": statistics.median(words)}},
        "api": api,
        "local": {"rental": {"machine": "rtx4090", **price}, "hours_per_month": HOURS_PER_MONTH, "models": models},
        "machines": {"rtx4090": {"name": "NVIDIA GeForce RTX 4090", "memory": (R1 / "gpu.txt").read_text(encoding="utf-8").split(",")[1].strip(),
                                 "source": "results/jt02/gpu.txt"},
                     "mac_m4_32gb": {"name": "Mac mini M4, 32 GB", "chip": mac["machine"]["chip"],
                                     "memory_gb": mac["machine"]["unified_memory_gb"], "source": "results/jt02_mac/mac.txt"}},
    }


def main(argv) -> int:
    text = json.dumps(build(), ensure_ascii=False, indent=1) + "\n"
    if "--check" in argv:
        same = OUT.is_file() and OUT.read_text(encoding="utf-8") == text
        print("data/calculator.json is up to date" if same else "data/calculator.json is not up to date")
        return 0 if same else 1
    OUT.write_text(text, encoding="utf-8")
    print("wrote data/calculator.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
