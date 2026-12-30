"""The Every Eval Ever export is a faithful copy of the published rf-01 part 2: counts, scores, transcripts, checksums, nothing private."""
import hashlib, json, math, os, subprocess, sys
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PUB = json.loads((ROOT / "findings/rf01-reliability-floor/results.json").read_text(encoding="utf-8"))["part2"]


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    d = tmp_path_factory.mktemp("eee")
    r = subprocess.run([sys.executable, "scripts/export_every_eval_ever.py", str(d), "1798600000"], cwd=ROOT, capture_output=True, text=True,
                       env={**os.environ, "MIQYAS_CLINIC": "riyadh"})
    assert r.returncode == 0, r.stderr
    return d


def pairs(out):
    for f in sorted(out.rglob("*.json")):
        log = json.loads(f.read_text(encoding="utf-8"))
        raw = (out / log["detailed_evaluation_results"]["file_path"]).read_bytes()
        yield log, raw, [json.loads(x) for x in raw.decode("utf-8").splitlines()]


def test_counts_checksums_and_scores_recomputed_from_the_lines(out):
    got, total = {}, 0
    for log, raw, rows in pairs(out):
        d = log["detailed_evaluation_results"]
        assert hashlib.sha256(raw).hexdigest() == d["checksum"] and len(rows) == d["total_rows"] == 168
        by = defaultdict(list)
        for r in rows:
            assert r["evaluation_id"] == log["evaluation_id"] and r["model_id"] == log["model_info"]["id"]
            by[r["metadata"]["scenario"]].append(r["evaluation"]["is_correct"])
        assert len(by) == 42 and all(len(v) == 4 for v in by.values())
        curve = [round(100 * sum(math.comb(sum(v), k) / math.comb(4, k) for v in by.values()) / 42, 1) for k in range(1, 5)]
        assert curve == [round(100 * x["score_details"]["score"], 1) for x in log["evaluation_results"]]
        got[log["source_metadata"]["additional_details"]["runs_sha256"]] = curve
        total += len(rows)
    assert total == PUB["conversations"] == 1512
    assert got == {p["runs_sha256"]: [p["pass_k"][str(k)]["pct"] for k in range(1, 5)] for p in PUB["parts"]}


def test_transcripts_are_the_published_ones(out):
    runs = {}
    for f in (ROOT / "results/rf01").rglob("runs.jsonl"):
        runs[hashlib.sha256(f.read_bytes()).hexdigest()] = {f"{x['episode']}-rep{x['rep']}": x for x in map(json.loads, open(f, encoding="utf-8"))}
    for log, _, rows in pairs(out):
        src = runs[log["source_metadata"]["additional_details"]["runs_sha256"]]
        for r in rows:
            m = src[r["sample_id"]]["messages"]
            assert [(x["role"], x["content"]) for x in r["messages"]] == [(x["role"], x["content"]) for x in m]
            assert sum(len(x.get("tool_calls", [])) for x in r["messages"]) == sum(len(x.get("tool_calls", [])) for x in m)


def test_reference_line_is_labelled_and_nothing_private_goes_out(out):
    public = {json.loads(x)["id"] for x in open(ROOT / "corpus/frontdesk_riyadh.jsonl", encoding="utf-8")}
    closed = 0
    for log, raw, rows in pairs(out):
        assert {r["metadata"]["scenario"] for r in rows} <= public
        assert log["source_metadata"]["evaluator_relationship"] == "third_party"
        ref = log["model_info"]["additional_details"]["model_availability"] == "closed_weights"
        assert ref == ("reference_line" in log["source_metadata"]["additional_details"])
        closed += len(rows) if ref else 0
        everything = (json.dumps(log, ensure_ascii=False) + raw.decode("utf-8")).lower()
        for word in ("usd", "api_cost", "price", "founder", "approved_by"):
            assert word not in everything, word
    assert closed == PUB["conversations"] - PUB["open_conversations"] == 504


def test_metrics_use_the_shared_registry_ids(out):
    for log, _, _ in pairs(out):
        assert [x["metric_config"]["metric_id"] for x in log["evaluation_results"]] == ["pass-at-1", "pass-hat-2", "pass-hat-3", "pass-hat-4"]
