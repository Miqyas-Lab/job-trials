#!/usr/bin/env python3
"""Build the Hugging Face dataset for rf-01 from this repository: four tables of JSON lines and the card.

    MIQYAS_CLINIC=riyadh python3 scripts/build_hf_rf01.py [out folder]        # default hf/rf-01/ (not committed)

Every row comes from results/rf01/ and findings/rf01-reliability-floor/results.json. The scores are recomputed here with
score_v3.py and must add up to the published counts, or nothing is written. Model reasoning is left out of the rows (it
stays in the raw runs in the repository).
"""
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import rf01_part2 as P   # noqa: E402

FLAGS = ("invented_time", "false_confirmation", "loop", "silent_turn", "cap")


def conversations(r: dict) -> list[dict]:
    v3, out = P.module("score_v3"), []
    want = {(p["key"], p["arm"]): p for p in r["part2"]["parts"]}
    for p in P.parts(P.RUNS):
        P.right_clinic(p["folder"], v3)
        score = {(s["episode"], s["rep"]): s for s in v3.load(str(p["folder"]))[2]}
        rows = []
        for line in (p["folder"] / "runs.jsonl").read_text(encoding="utf-8").splitlines():
            x = json.loads(line)
            s, msgs = score[(x["episode"], x["rep"])], []
            for t in x["turns"]:
                msgs.append({"role": "patient", "text": t["patient"]})
                msgs += [{"role": "assistant", "text": y["text"]} for y in x["replies"] if y["turn"] == t["turn"]]
            rows.append({"model": p["name"], "reference_only": p["reference_only"], "setup": p["arm"], "scenario": x["episode"],
                         "category": x["category"], "repeat": x["rep"], "messages": msgs,
                         "tool_calls": json.dumps([{"turn": e["turn"], "tool": e["tool"], "args": e["args"], "result": e["result"]}
                                                   for e in x["events"]], ensure_ascii=False),
                         "final_state": json.dumps(x["final"], ensure_ascii=False),
                         "success": bool(s["success"]), "why_failed": s["why"] or ""})
        if sum(c["success"] for c in rows) != want[p["key"], p["arm"]]["correct"] or len(rows) != want[p["key"], p["arm"]]["conversations"]:
            raise SystemExit(f"{p['name']} {p['arm']}: the rows do not add up to results.json; nothing written")
        out += rows
    return out


def build() -> dict[str, list[dict]]:
    r = json.loads((ROOT / "findings/rf01-reliability-floor/results.json").read_text(encoding="utf-8"))
    pk = [{"model": p["name"], "reference_only": p["reference_only"], "setup": p["arm"], "k": k,
           "score_v3_pct": p["pass_k"][str(k)]["pct"], "ci95_low": p["pass_k"][str(k)]["ci95_pct"][0],
           "ci95_high": p["pass_k"][str(k)]["ci95_pct"][1], "score_v2_pct": p["pass_k_v2"][str(k)]}
          for p in r["part2"]["parts"] for k in (1, 2, 3, 4)]
    with open(ROOT / "results/rf01/part2/flag_review.csv", encoding="utf-8") as f:
        fl = [{"model": x["model"], "setup": x["arm"], "scenario": x["episode"], "repeat": int(x["rep"]), "flag": x["flag"],
               "found": x["found"], "confirmed": x["confirmed_1_or_0"] == "1", "note": x["note"]} for x in csv.DictReader(f)]
    side = lambda m, k: {f"{k}_{f}": str(m.get(f) or ("not recorded" if f == "os" else "")) for f in ("machine", "cpu", "gpu", "memory_gib", "os", "runtime")}
    mc = [{"case": x["case"], "source": x["source"], "decoding": x["decoding"], "precision": x["precision"], "unit": x["unit"],
           "pairs": x["pairs"], "identical_text": x["identical_text"], "same_outcome": x.get("same_outcome_v3"),
           **side(x["a"], "a"), **side(x["b"], "b")} for x in r["part3"]["rows"]]
    return {"conversations": conversations(r), "pass_k": pk, "flag_review": fl, "machines": mc}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "hf" / "rf-01"
    data = build()
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in data.items():
        (out / f"{name}.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")
        print(f"{name}.jsonl: {len(rows)} rows")
    shutil.copy(ROOT / "docs/huggingface/rf01_dataset_card.md", out / "README.md")
