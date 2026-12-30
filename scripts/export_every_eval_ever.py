"""Export rf-01 part 2 (public) to the Every Eval Ever format, version 0.3.0. A mechanical copy of published files: no figure is judged or
re-interpreted here.

  pip install every-eval-ever
  MIQYAS_CLINIC=riyadh python3 scripts/export_every_eval_ever.py OUT CREATED_EPOCH   # writes OUT/data/miqyas-reliability-floor/...

One record per setup (9), each with pass^1 to pass^4 and its 95% interval, and one line per conversation (168 a setup, 1,512 in all) with the full
transcript and tool calls. Scores are recomputed with score_v3 from the published runs and compared with findings/rf01-reliability-floor/results.json;
any difference stops the script. Lines are linked to pass^1 only: pass^2 to pass^4 are computed from the same conversations, by scenario.
Not exported: API prices, and anything outside results/rf01, the public scenarios and the published results.
"""
import csv
import hashlib
import json
import sys
import uuid
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rf01_part2 import ARMS, DRAWS, REPS, RUNS, SCENARIOS, SEED, by_scenario, complete, right_clinic, share   # noqa: E402
from rf01_rescore import V3_SHA, module, sha   # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
NAME = "miqyas-reliability-floor"
SITE = "https://miqyaslab.com"
HF = "Miqyas-Lab/miqyas-reliability-floor"
CORPUS = ROOT / "corpus/frontdesk_riyadh.jsonl"
METRIC_ID = {1: "pass-at-1", 2: "pass-hat-2", 3: "pass-hat-3", 4: "pass-hat-4"}   # shared ids, github.com/evaleval/eval-card-registry (0fab8d3)
SETUP = {"base": "clinic rules in the prompt, no help with dates",
         "table": "clinic rules and a table of dates in the prompt",
         "tool": "clinic rules in the prompt, and a find_date tool"}
OPEN = {   # as registered in trials/rf-01-reliability-floor.yaml
    "jais3-7b": {"id": "inception42/Jais-3-7B", "name": "Jais 3 7B", "build": "7df8b87", "sampling": "jais",
                 "file": "Jais-3-7B-Q4_K_M.gguf from IFM/Jais-3-7B-GGUF, whose card names inception42/Jais-3-7B as the base model", "file_sha256": "a8caa7fecf38d064f216f66d3d59641c1fbefdca9756af0703f4a872ab852eeb",
                 "path": "adapter (run_v2.py --mode prompted), effort low"},
    "fanar-2-27b": {"id": "QCRI/Fanar-2-27B-Instruct", "name": "Fanar 2 27B", "build": "9c9074e", "sampling": "fanar-2",
                    "file": "Fanar-2-27B-Instruct-Q4_K_M.gguf, converted by Miqyas Lab from revision 074005040e9c3511b1c43b4298bef09908285534",
                    "file_sha256": "582453644729b1e1d69cdbc7b37722a06f6ed87b09b135c23468df0591520c00",
                    "path": "adapter (run_v2.py --mode prompted), thinking off"}}


def text(x) -> str:
    return x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)


def fixed_uuid(name: str) -> str:
    """The same setup always gets the same version-4 id, so a second export replaces a file instead of adding one."""
    return str(uuid.UUID(bytes=hashlib.sha256(name.encode()).digest()[:16], version=4))


def tokens(run: dict, api: bool) -> dict:
    """llama.cpp counts cached prompt tokens apart from new ones; the providers count them inside the prompt."""
    s = run["steps"]
    cached = sum(x.get("cached_n") or 0 for x in s)
    inp = sum(x.get("prompt_n") or 0 for x in s) + (0 if api else cached)
    out = sum(x.get("gen_n") or 0 for x in s)
    return {"input_tokens": inp, "output_tokens": out, "total_tokens": inp + out, "input_tokens_cache_read": cached}


def messages(run: dict) -> list[dict]:
    out = []
    for i, m in enumerate(run["messages"]):
        x = {"turn_idx": i, "role": m["role"], "content": m["content"]}
        if m.get("tool_calls"):
            x["tool_calls"] = [{"id": c["id"], "name": c["function"]["name"],
                                "arguments": {k: text(v) for k, v in json.loads(c["function"]["arguments"]).items()}}
                               for c in m["tool_calls"]]
        if m.get("tool_call_id"):
            x["tool_call_id"] = [m["tool_call_id"]]
        out.append(x)
    return out


def sample(run, row, ep, head, api, reviewed) -> dict:
    raw, ref = "\n".join(ep["turns"]), [json.dumps(ep["accept"], ensure_ascii=False, sort_keys=True)]
    msgs = messages(run)
    ok = bool(row["success"])
    meta = {"scenario": run["episode"], "repeat": str(run["rep"]), "setup": run["arm"], "category": run["category"],
            "language": "ar", "variety": "Najdi Arabic, written", "final_state": text(run["final"])}
    if not api:
        meta["seed_rule"] = f"1000 + 100 x {run['rep']} + step"
    marks = reviewed.get((run["arm"], run["episode"], str(run["rep"])))
    if marks:
        meta["critical_errors_after_hand_review"] = "; ".join(marks)
    return {**head, "sample_id": f"{run['episode']}-rep{run['rep']}",
            "sample_hash": hashlib.sha256(json.dumps({"raw": raw, "reference": ref}, sort_keys=True,
                                                     separators=(",", ":")).encode()).hexdigest(),
            "interaction_type": "agentic", "input": {"raw": raw, "reference": ref}, "messages": msgs,
            "answer_attribution": [{"turn_idx": len(msgs) - 1, "source": "messages and metadata.final_state",
                                    "extracted_value": "success" if ok else "failure",
                                    "extraction_method": "score_v3.py (deterministic code, no model as judge)", "is_terminal": True}],
            "evaluation": {"score": float(ok), "is_correct": ok, "num_turns": len(run["turns"]),
                           "tool_calls_count": sum(len(m.get("tool_calls", [])) for m in msgs)},
            "token_usage": tokens(run, api),
            "performance": {"latency_ms": round(1000 * sum(t["wall_s"] for t in run["turns"]), 1)}, "metadata": meta}


def main(out: Path, created: str) -> None:
    if sha(ROOT / "scripts/score_v3.py") != V3_SHA:
        raise SystemExit("score_v3.py is not the registered file")
    v3 = module("score_v3")
    published = json.loads((ROOT / "findings/rf01-reliability-floor/results.json").read_text(encoding="utf-8"))["part2"]["parts"]
    trial = yaml.safe_load((ROOT / "trials/rf-01-reliability-floor.yaml").read_text(encoding="utf-8"))
    corpus = {e["id"]: e for e in map(json.loads, open(CORPUS, encoding="utf-8")) if e["split"] == "test"}
    reviewed = {}
    with open(ROOT / "results/rf01/part2/flag_review.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["confirmed_1_or_0"] == "1":
                reviewed.setdefault(r["model"], {}).setdefault((r["arm"], r["episode"], r["rep"]), []).append(r["flag"])
    total = 0
    for p in published:
        api = p["reference_only"]
        folder = RUNS / (f"reference/rf01-ref-{p['key']}" if api else f"{p['key']}-rf01-{p['arm']}")
        if sha(folder / "runs.jsonl") != p["runs_sha256"]:
            raise SystemExit(f"{folder.name}: the runs are not the published ones")
        right_clinic(folder, v3)
        meta, _, rows = v3.load(str(folder))
        rows = [r for r in rows if r["arm"] == p["arm"]]
        if complete(rows):
            raise SystemExit(f"{folder.name}: {complete(rows)}")
        runs = {(x["episode"], x["rep"]): x for x in map(json.loads, open(folder / "runs.jsonl", encoding="utf-8"))}
        by = by_scenario(rows)
        if api:
            a = meta["api"]
            returned = a["models_returned"]
            if len(returned) != 1:
                raise SystemExit(f"{folder.name}: more than one returned model id")
            model = f"{a['provider']}/{returned[0]}"
            info = {"name": returned[0], "id": model, "developer": a["provider"], "inference_platform": a["provider"],
                    "additional_details": {"deployment_type": "externally_managed", "model_availability": "closed_weights",
                                           "model_requested": a["model_requested"], "model_returned": returned[0],
                                           "role_in_study": "reference line, not ranked"}}
            args = {"max_tokens": meta["n_predict"]}
            how = {"sampling": a["sampling"], "effort": ", ".join(a["effort"]), "endpoint": a["endpoint"]}
        else:
            o = OPEN[p["key"]]
            model = o["id"]
            info = {"name": o["name"], "id": model, "developer": model.split("/")[0],
                    "inference_engine": {"name": "llama.cpp", "version": o["build"]},
                    "additional_details": {"deployment_type": "self_deployed", "model_availability": "open_weights",
                                           "file": o["file"], "file_sha256": o["file_sha256"], "quantization": "Q4_K_M",
                                           "role_in_study": "open model under test"}}
            s = meta["sampling"][o["sampling"]]
            args = {"temperature": s["temperature"], "top_p": s["top_p"], "top_k": s["top_k"], "max_tokens": meta["n_predict"]}
            how = {"path": o["path"], "sampling": text(s), "hardware": "one NVIDIA GeForce RTX 4090",
                   "seed_rule": "each step's seed is 1000 + 100 x repeat + step; repeats are numbered 5 to 8"}
        tools = [t for t in trial["job"]["tools"] if not t.startswith("find_date")] + (["find_date"] if p["arm"] == "tool" else [])
        gen = {"generation_args": {**args, "prompt_template": meta["system_prompts"][p["arm"]],
                                   "agentic_eval_config": {"available_tools": [{"name": t} for t in tools]}},
               "additional_details": {**how, "max_steps_per_patient_message": str(meta["max_steps"])}}
        day = min(x["ts"] for x in runs.values())[:10]
        eid, uid = f"{NAME}/{model}/{p['arm']}/rf-01", fixed_uuid(f"{NAME}/{model}/{p['arm']}/rf-01")
        ename = f"{NAME}.{p['arm']}"
        results = []
        for k in range(1, 5):
            score = sum(share(sum(v), len(v), k) for v in by.values()) / len(by)
            pub = p["pass_k"][str(k)]
            if round(100 * score, 1) != pub["pct"]:
                raise SystemExit(f"{folder.name} pass^{k}: {100 * score:.1f} here, {pub['pct']} published")
            results.append({
                "evaluation_result_id": f"{ename}.pass_hat_{k}", "evaluation_name": ename, "evaluation_timestamp": day,
                "source_data": {"dataset_name": NAME, "source_type": "hf_dataset", "hf_repo": HF, "samples_number": SCENARIOS},
                "metric_config": {
                    "evaluation_description": f"pass^{k}: the chance that {k} of {k} repeats of the same scenario all succeed. Dental clinic front "
                                              f"desk in Riyadh, multi-turn, with tools; patients write Najdi Arabic. Setup: {SETUP[p['arm']]}.",
                    "metric_id": METRIC_ID[k], "metric_name": f"pass^{k}", "metric_kind": "pass_rate", "metric_unit": "proportion",
                    "metric_parameters": {"k": k, "repeats": len(REPS)}, "lower_is_better": False, "score_type": "continuous",
                    "min_score": 0.0, "max_score": 1.0,
                    "additional_details": {"estimator": "for each scenario with c successes in 4 runs, C(c,k)/C(4,k), averaged over the 42 scenarios"}},
                "score_details": {"score": score, "details": {"published_percent": str(pub["pct"]), "conversations": str(len(rows)),
                                                              "conversations_correct": str(sum(bool(r["success"]) for r in rows))},
                                  "uncertainty": {"confidence_interval": {
                                      "lower": round(pub["ci95_pct"][0] / 100, 3), "upper": round(pub["ci95_pct"][1] / 100, 3), "confidence_level": 0.95,
                                      "method": f"cluster bootstrap over scenarios, percentile, seed {SEED}; as published, rounded to 0.1 point"},
                                      "num_samples": SCENARIOS, "num_bootstrap_samples": DRAWS}},
                "generation_config": gen})
        head = {"schema_version": "0.3.0", "evaluation_id": eid, "model_id": model, "evaluation_name": ename,
                "evaluation_result_id": f"{ename}.pass_hat_1"}
        rel = f"data/{NAME}/{model}/{uid}"
        lines = [json.dumps(sample(runs[k], r, corpus[k[0]], head, api, reviewed.get(p["name"], {})), ensure_ascii=False)
                 for k, r in sorted(((r["episode"], r["rep"]), r) for r in rows)]
        blob = ("\n".join(lines) + "\n").encode("utf-8")
        log = {"schema_version": "0.3.0", "evaluation_id": eid, "evaluation_timestamp": day, "retrieved_timestamp": created,
               "source_metadata": {
                   "source_name": "Miqyas Lab, Reliability Floor (rf-01)", "source_type": "evaluation_run", "source_organization_name": "Miqyas Lab",
                   "source_organization_url": SITE, "evaluator_relationship": "third_party",
                   "additional_details": {
                       "study_page": f"{SITE}/en/findings/rf01-reliability-floor/", "corrections": f"{SITE}/errata/",
                       "dataset": f"https://huggingface.co/datasets/{HF}", "repository": "https://github.com/Miqyas-Lab/job-trials",
                       "registration": "trials/rf-01-reliability-floor.yaml, registered 2026-12-26 before any run",
                       "earlier_release": "Job Trial #2, same scenarios, https://doi.org/10.5281/zenodo.25299282",
                       "scorer": f"score_v3.py, sha256 {V3_SHA}", "scorer_history": "score_v3 corrects six faults of score_v2, see the study page (Erratum #1)",
                       "runs_sha256": p["runs_sha256"], "licence": "MIT",
                       "scope": "numbers only, no verdict; one job, one city, one written variety; scripted patients",
                       **({"reference_line": "closed models run in one setup for context; not ranked"} if api else {})}},
               "eval_library": {"name": "miqyas-job-trials", "version": meta["harness"]["commit"],
                                "additional_details": {"repository": "https://github.com/Miqyas-Lab/job-trials"}},
               "model_info": info, "evaluation_results": results,
               "detailed_evaluation_results": {"format": "jsonl", "file_path": rel + "_samples.jsonl", "hash_algorithm": "sha256",
                                               "checksum": hashlib.sha256(blob).hexdigest(), "total_rows": len(lines)}}
        f = out / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.with_name(f.name + "_samples.jsonl").write_bytes(blob)
        f.with_name(f.name + ".json").write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        total += len(lines)
        print(f"{model} {p['arm']}: {len(lines)} conversations, pass^1 {p['pass_k']['1']['pct']}, pass^4 {p['pass_k']['4']['pct']}: equal to the published figures")
    if total != 1512:
        raise SystemExit(f"{total} conversations, not 1,512")
    print("total", total)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: export_every_eval_ever.py OUT CREATED_EPOCH")
    main(Path(sys.argv[1]), sys.argv[2])
