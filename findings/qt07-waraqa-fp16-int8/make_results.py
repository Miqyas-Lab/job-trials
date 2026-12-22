"""qt-07 (Waraqa v1 FP16 against v1-int8): results.json from the runs, the scores, the audit and the records.

    python3 findings/qt07-waraqa-fp16-int8/make_results.py        (from the repository root)

Reads results/qt07/ (both machines' runs, scripts/qt07_score.py's outputs per machine and path, Waraqa's
eval/benchmark.py outputs, the blind audit, the proofreaders' agreement, the training-data checks) and the trial file
(trials/qt-07-waraqa-fp16-int8.yaml). Every number is copied or summed from those files; the intervals are the
scorer's (4,000 draws, seed 7, over books), recomputed here by boot_books() and checked equal. Speed: per repeat, seconds per page = the summed wall time of the ten book
runs over 30 pages; the median of the 3 repeats is reported with their range. Memory: the largest peak of any book
run. Line latency and cold start: the median of the 3 repeats, with their range.
"""
import collections
import csv
import json
import random
import statistics
from math import comb
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results" / "qt07"
TRIAL = yaml.safe_load((ROOT / "trials" / "qt-07-waraqa-fp16-int8.yaml").read_text(encoding="utf-8"))
PINS = json.loads((ROOT / "trials" / "qt-07" / "pins_expected.json").read_text(encoding="utf-8"))
MACHINES = ["apple", "older_x86"]
VERSIONS = {"v1": "fp16", "v1-int8": "int8"}
MEASURES = ["letter_cer", "der", "der_marked", "base_cer_theirs", "strict_cer_theirs"]


def jload(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def score(m, path):
    return jload(RES / "scores" / f"score_{m}_{path}.json")


def machine_record(m):
    txt = (RES / m / "machine.txt").read_text(encoding="utf-8")
    pins = jload(RES / m / "pins.json")
    rec = {"commit": (RES / m / "commit.txt").read_text().strip()[:12], "python": pins.get("python"),
           "onnxruntime": pins["packages"]["onnxruntime"], "waraqa": pins["packages"]["waraqa"]}
    if m == "apple":
        rec.update(name="Mac mini M4 (rented, MacRent)", cpu="Apple M4", cores=10, memory_gib=16,
                   os="macOS " + txt.split("ProductVersion:")[1].split()[0])
        assert "Apple M4" in txt and "hw.memsize: 17179869184" in txt
    else:
        model = [l.split(":", 1)[1].strip() for l in txt.splitlines() if l.startswith("Model name:")][0]
        rec.update(name="AWS EC2 m5a.xlarge (eu-central-1)", cpu=model, threads=4, memory_gib=16,
                   limit="taskset -c 0-3", os="Ubuntu 24.04")
        assert model == "AMD EPYC 7571"
    return rec


def boot_books(pages, n=4000, seed=7):
    """The registered interval (95%, bootstrap over books, 4,000 draws, seed 7), recomputed here from the per-page
    counts the scorer wrote, the same way scripts/qt07_score.py draws them; main() checks the two agree."""
    books = {}
    for r in pages:
        books.setdefault(r["book_id"], []).append(r)
    keys = sorted(books); rnd = random.Random(seed)
    draws = {k: ([], [], []) for k in MEASURES}
    for _ in range(n):
        sample = [r for b in (rnd.choice(keys) for _ in keys) for r in books[b]]
        for k in MEASURES:
            e16 = sum(r["fp16"][k][0] for r in sample); t16 = sum(r["fp16"][k][1] for r in sample)
            e8 = sum(r["int8"][k][0] for r in sample); t8 = sum(r["int8"][k][1] for r in sample)
            if t16 and t8:
                a, b = 100.0 * e16 / t16, 100.0 * e8 / t8
                draws[k][0].append(a); draws[k][1].append(b); draws[k][2].append(b - a)
    def ci(xs):
        s = sorted(xs)
        return [round(s[int(0.025 * (len(s) - 1))], 2), round(s[int(0.975 * (len(s) - 1))], 2)]
    return {k: {"fp16": ci(v[0]), "int8": ci(v[1]), "diff": ci(v[2])} for k, v in draws.items()}


def accuracy(m, path):
    d = score(m, path)
    mine = boot_books(d["pages"])
    for k in MEASURES:
        x = d["sets"]["all"]["measures"][k]
        assert [x["fp16"]["ci95_pct"], x["int8"]["ci95_pct"], x["int8_minus_fp16_ci95_points"]] == \
            [mine[k]["fp16"], mine[k]["int8"], mine[k]["diff"]], (m, path, k)
    out = {"all": d["sets"]["all"], "sets": {k: v for k, v in d["sets"].items() if k != "all"},
           "layouts": d["layouts"], "identical_pages": sum(p["identical"] for p in d["pages"])}
    diff = collections.Counter()
    for p in d["pages"]:
        diff.update(p["output_difference"])
    out["output_difference"] = dict(diff)
    books = collections.defaultdict(lambda: {v: collections.Counter() for v in ("fp16", "int8")})
    for p in d["pages"]:
        for v in ("fp16", "int8"):
            for k in MEASURES:
                e, n = p[v][k]
                books[p["book_id"]][v][k + "_e"] += e; books[p["book_id"]][v][k + "_n"] += n
    out["books"] = {b: {v: {k: round(100 * c[k + "_e"] / c[k + "_n"], 2) if c[k + "_n"] else None for k in MEASURES}
                        for v, c in vs.items()} for b, vs in sorted(books.items())}
    out["pages"] = [{"page_id": p["page_id"], "book_id": p["book_id"], "set": p["set"], "layout": p["layout"],
                     "fp16": {k: p["fp16"][k] for k in MEASURES}, "int8": {k: p["int8"][k] for k in MEASURES},
                     "identical": p["identical"]} for p in d["pages"]]
    return out


def same_text(path, v):
    a, b = RES / "apple" / "texts" / path / v, RES / "older_x86" / "texts" / path / v
    names = sorted(x.name for x in a.glob("*.txt"))
    return {"identical": sum((a / n).read_bytes() == (b / n).read_bytes() for n in names), "of": len(names)}


def line_equals_page(m, v):
    a, b = RES / m / "texts" / "page" / v, RES / m / "texts" / "line" / v
    names = sorted(x.name for x in a.glob("*.txt"))
    return {"identical": sum((a / n).read_bytes() == (b / n).read_bytes() for n in names), "of": len(names)}


def rng(xs):
    return [round(min(xs), 3), round(max(xs), 3)]


def speed(m):
    rows = jload(RES / m / "page_timing.json")
    page = {}
    for w in sorted({r["workers"] for r in rows}):
        for v, name in VERSIONS.items():
            per_rep = []
            for rep in (1, 2, 3):
                rs = [r for r in rows if r["workers"] == w and r["version"] == v and r["repeat"] == rep]
                per_rep.append(sum(r["wall_s"] for r in rs) / sum(r["pages"] for r in rs))
            mem = max(r["maxrss_bytes"] for r in rows if r["workers"] == w and r["version"] == v)
            page.setdefault(f"w{w}", {})[name] = {"s_per_page": round(statistics.median(per_rep), 3),
                                                  "range": rng(per_rep), "peak_memory_gib": round(mem / 2**30, 2)}
    lines = jload(RES / m / "lines.json"); cold = jload(RES / m / "cold_start.json")
    lat, cs = {}, {}
    for v, name in VERSIONS.items():
        L = lines[v]["latency"]
        lat[name] = {"median_ms": round(statistics.median(x["median_ms"] for x in L), 1),
                     "p90_ms": round(statistics.median(x["p90_ms"] for x in L), 1),
                     "median_range_ms": rng([x["median_ms"] for x in L]), "lines_timed": L[0]["lines"]}
        c = [x["load_s"] for x in cold if x["version"] == v]
        cs[name] = {"seconds": round(statistics.median(c), 3), "range": rng(c)}
    return {"page_path": page, "line_latency_1_thread": lat, "cold_start": cs}


def theirs(m):
    t = jload(RES / "scores" / f"{m}_theirs.json")["results"]
    return {VERSIONS[v]: {k: {"errors": t[v][k]["errors"], "total": t[v][k]["total"], "pct": t[v][k]["pct"]}
                          for k in ("strict", "base")} for v in VERSIONS}


def sign_p(k, n):
    lo = min(k, n - k)
    return round(min(1.0, 2 * sum(comb(n, i) for i in range(lo + 1)) / 2 ** n), 3)


def audit():
    key = {r["item"]: r for r in csv.DictReader(open(RES / "audit" / "audit_key.csv", encoding="utf-8"))}
    ans = {r["item"]: r["answer"] for r in csv.DictReader(open(RES / "audit" / "answers_reviewer1.csv", encoding="utf-8"))}
    assert set(ans) == set(key) and all(ans.values())
    def verdict(i):
        a, k = ans[i], key[i]
        if a in ("neither", "both"):
            return a
        return "fp16" if (a == "1") == (k["fp16_shown"] == "1") else "int8"
    tally = {"all": collections.Counter()}
    for i in key:
        v = verdict(i); tally["all"][v] += 1
        for m in key[i]["machines"].split("+"):
            tally.setdefault(m, collections.Counter())[v] += 1
    out = {"places": len(key), "on_both_machines": sum(k["machines"] == "apple+older_x86" for k in key.values()),
           "reviewers": 1, "fp16_shown_first": sum(k["fp16_shown"] == "1" for k in key.values())}
    for g, c in tally.items():
        out[g] = {"places": sum(c.values()), "fp16": c["fp16"], "int8": c["int8"], "both": c["both"],
                  "neither": c["neither"], "sign_test_p": sign_p(c["int8"], c["fp16"] + c["int8"])}
    tc = list(csv.DictReader(open(RES / "audit" / "truth_check_reviewer1.csv", encoding="utf-8")))
    dec = [r for r in tc if r["truth_check"] in ("fp16", "int8")]
    nd = [r for r in tc if r["truth_check"] in ("fp16_closer", "int8_closer", "tie")]
    out["check_against_truth"] = {
        "note": "a quality check of the reviewer, not part of the registered audit",
        "one_span_in_truth": len(dec), "reviewer_agreed": sum(r["reviewer"] == r["truth_check"] for r in dec),
        "reviewer_picked_other": sum(r["reviewer"] in ("fp16", "int8") and r["reviewer"] != r["truth_check"] for r in dec),
        "neither_span_in_truth": len(nd), "reviewer_said_neither_there": sum(r["reviewer"] == "neither" for r in nd)}
    return out


def main():
    acc = {m: {p: accuracy(m, p) for p in ("page", "line")} for m in MACHINES}
    head = acc["apple"]["page"]["all"]["measures"]
    r = {
        "trial": TRIAL["id"], "type": "quick-trial (numbers only, no verdict)", "standard": TRIAL["standard"],
        "label": TRIAL["label"], "registered": str(TRIAL["date_registered"]),
        "model": "Waraqa v1 (ieasybooks-org/waraqa, Apache-2.0)",
        "revision": "e4832897906b6de6fdbe4245653031ddc70ede33",
        "checkpoints": {"fp16": "models/v1.onnx", "int8": "models/v1-int8.onnx"},
        "checkpoint_sha256": {"fp16": PINS["files"]["models/v1.onnx"], "int8": PINS["files"]["models/v1-int8.onnx"]},
        "model_provenance": "findings/qt07-waraqa-fp16-int8/model_provenance.txt",
        "pages": {"count": 30, "books": 10,
                  "sets": {k: v["pages"] for k, v in acc["apple"]["page"]["sets"].items()},
                  "layouts": {k: v["pages"] for k, v in acc["apple"]["page"]["layouts"].items()}},
        "machines": {m: machine_record(m) for m in MACHINES},
        "headline": {"machine": "apple", "path": "page",
                     "letter_cer": {"fp16_pct": head["letter_cer"]["fp16"]["pct"], "int8_pct": head["letter_cer"]["int8"]["pct"],
                                    "int8_minus_fp16_points": head["letter_cer"]["int8_minus_fp16_points"],
                                    "ci95_points": head["letter_cer"]["int8_minus_fp16_ci95_points"]},
                     "der": {"fp16_pct": head["der"]["fp16"]["pct"], "int8_pct": head["der"]["int8"]["pct"],
                             "int8_minus_fp16_points": head["der"]["int8_minus_fp16_points"],
                             "ci95_points": head["der"]["int8_minus_fp16_ci95_points"]}},
        "accuracy": acc,
        "line_path_equals_page_path": {m: {VERSIONS[v]: line_equals_page(m, v) for v in VERSIONS} for m in MACHINES},
        "cross_machine_identical_text": {p: {VERSIONS[v]: same_text(p, v) for v in VERSIONS} for p in ("page", "line")},
        "speed": {m: speed(m) for m in MACHINES},
        "waraqa_benchmark": {m: theirs(m) for m in MACHINES},
        "audit": audit(),
        "proofreading": jload(RES / "proofreading" / "settlement_stats.json"),
        "training_data_check": {
            "rebuilt_corpus_matches": len(jload(RES / "training_data_check" / "ngram_check_final.json")["matches"]),
            "label_source_matches": jload(RES / "training_data_check" / "ngram_check_seemorg.json")["matches"],
            "freococo_matches": len(jload(RES / "training_data_check" / "ngram_check_freococo.json")["matches"])},
        "amendments_after_registration": [a for a in TRIAL["amendments"] if not a.get("before_registration")],
        "disclosure": TRIAL["disclosure"].strip(),
    }
    import subprocess
    r["results_commit"] = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%H", "--", "results/qt07"],
                                         capture_output=True, text=True, check=True).stdout.strip()
    r["scorecard_checkpoints"] = [
        {"key": v, "letter_cer": head["letter_cer"][v], "der": head["der"][v]} for v in ("fp16", "int8")]
    for m in MACHINES:   # every machine ran the registered files
        assert jload(RES / m / "pins.json")["files"] == PINS["files"], m
    prov = ["qt-07 model provenance: the files both machines ran (scripts/qt07_run.py pins; checked equal to",
            "trials/qt-07/pins_expected.json on each machine before any page).", "",
            f"repository: {PINS['hf_repo']} (Hugging Face)", f"revision:   {PINS['hf_revision']}", ""]
    prov += [f"{h}  {f}" for f, h in sorted(PINS["files"].items())]
    prov += ["", "packages: " + ", ".join(f"{k} {v}" for k, v in PINS["packages"].items()) + f"; Python {PINS['python']}"]
    (Path(__file__).parent / "model_provenance.txt").write_text("\n".join(prov) + "\n", encoding="utf-8")
    (Path(__file__).parent / "results.json").write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n",
                                                         encoding="utf-8")
    print("headline (Apple, page path): letter_cer", r["headline"]["letter_cer"], "der", r["headline"]["der"])


if __name__ == "__main__":
    main()
