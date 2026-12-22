#!/usr/bin/env python3
"""qt-07 run harness: Waraqa v1 (FP16) and v1-int8 on the trial's page images, on one machine.

Run from the repository root, with waraqa 0.1.2 installed (the wheel pinned in the trial file) and the model files of
ieasybooks-org/waraqa at the pinned revision in one folder (models/ and book/, as `waraqa --model-dir` expects):

  python3 scripts/qt07_run.py fetch  --model-dir M --revision REV
  python3 scripts/qt07_run.py machine --out R
  python3 scripts/qt07_run.py pins   --model-dir M --out R [--expect R0/pins.json]
  python3 scripts/qt07_run.py page   --model-dir M --images I --pages-csv P --out R [--workers 4] [--repeats 3]
                                     [--also-all-cores] [--pages ids]
  python3 scripts/qt07_run.py lines  --model-dir M --images I --pages-csv P --out R [--repeats 3] [--pages ids]
  python3 scripts/qt07_run.py cold   --model-dir M --out R [--repeats 3]
  python3 scripts/qt07_run.py theirs --waraqa-src W --truth T --pages-csv P --out R [--workers 4]

R is this machine's results folder (results/qt07/<machine>). Every subcommand writes JSON into R and prints one line per
step. Nothing is sent anywhere and nothing is spent: the runs are local and the model files are read from M.

page   The page path: the command line, as a user runs it, once per book with that book's pages in page order
       (`waraqa <pages> --page --workers 4 --version v1|v1-int8 --model-dir M -o ...`), so the book-level rules
       (running headers, verse books) see all of a book's pages. Each page's text is its record in book.jsonl.
       Seconds and peak resident memory per book run; repeated --repeats times; every repeat must give the same text.
lines  The line path: each page's lines are found once by the line finder (book/lines.onnx) and cropped with
       Waraqa's own line_crop; both checkpoints read the same crops (recognize(crop=False, split=False), as the page
       pipeline calls it), in one process each, and the crops' hashes are compared between the two processes. Each
       page's line-path text puts the read lines in the order, roles and verse pairs of the FP16 page run (page path,
       repeat 1), so only the reader differs. Latency: one thread, milliseconds per line, median and 90th percentile,
       after a 20-line warm-up.
cold   Loading all the book models for each checkpoint, timed (files already on disk).
theirs Waraqa's own eval/benchmark.py (a checkout at 48142bd) on the page path, strict and --base-only, once per book
       run with that book's truth files, for comparison; the same counts are also summed over all pages with the
       benchmark's own functions, and each book's printed percentage must equal them.
pins   The model files' sha256, the Hugging Face revision recorded in M/REVISION, and the versions of Python, waraqa,
       onnxruntime, numpy, opencv, pillow and psutil. With --expect (the first machine's pins.json), any model file
       whose sha256 differs, or any of those versions, stops the run.
fetch  Downloads the model files of ieasybooks-org/waraqa at revision REV into M (models/v1.onnx, models/v1-int8.onnx,
       book/*.onnx, config.json) and writes M/REVISION. The only step that uses the network.
machine  This machine as found: platform, Python, CPU (lscpu verbatim on Linux; sysctl on macOS), memory, and on
       macOS the power settings (pmset -g). Written to R/machine.txt.

Install with the same versions on every machine: python3.13 -m pip install -r scripts/qt07_requirements.txt.
Memory is the peak of the summed resident memory of the waraqa process and all its workers, sampled every 50 ms
(psutil).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

VERSIONS = ("v1", "v1-int8")
WARM_UP = 20
MEASURE = r"""
import json, subprocess, sys, tempfile, time
import psutil
err = tempfile.TemporaryFile(mode="w+")
t = time.perf_counter()
proc = subprocess.Popen(sys.argv[1:], stdout=subprocess.DEVNULL, stderr=err)
root, peak = psutil.Process(proc.pid), 0
while proc.poll() is None:
    try:
        total = root.memory_info().rss + sum(c.memory_info().rss for c in root.children(recursive=True))
        peak = max(peak, total)
    except psutil.Error:
        pass
    time.sleep(0.05)
wall = time.perf_counter() - t
err.seek(0)
print(json.dumps({"code": proc.returncode, "wall_s": wall, "peak_tree_rss_bytes": peak, "stderr_tail": err.read()[-2000:]}))
"""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def load_pages(pages_csv: Path, images: Path, only: str | None) -> list[dict]:
    with pages_csv.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if only:
        want = [s.strip() for s in only.split(",") if s.strip()]
        known = {r["page_id"] for r in rows}
        if set(want) - known:
            raise SystemExit(f"not in {pages_csv}: {sorted(set(want) - known)}")
        rows = [r for r in rows if r["page_id"] in set(want)]
    for r in rows:
        img = images / f"{r['page_id']}.jpg"
        if not img.is_file():
            raise SystemExit(f"missing image {img}")
        want_sha = r.get("jpg_sha256") or ""
        if want_sha and sha256(img) != want_sha:
            raise SystemExit(f"{img} is not the image recorded in {pages_csv}")
        r["image"] = img
    return rows


def by_book(rows: list[dict]) -> dict[str, list[dict]]:
    books: dict[str, list[dict]] = {}
    for r in sorted(rows, key=lambda r: (r["book_id"], int(r["page"]))):
        books.setdefault(r["book_id"], []).append(r)
    return books


def page_texts(jsonl: Path) -> dict[str, str]:
    """One text per page from waraqa's book.jsonl, keyed by the input file's stem (the page id)."""
    out = {}
    for line in jsonl.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            out[rec["source_name"]] = rec["text"]
    return out


def measured(cmd: list[str]) -> dict:
    r = subprocess.run([sys.executable, "-c", MEASURE, *cmd], capture_output=True, text=True, check=True)
    m = json.loads(r.stdout.strip().splitlines()[-1])
    m["maxrss_bytes"] = m.pop("peak_tree_rss_bytes")
    return m


# ---------------------------------------------------------------------------------------------------------- pins

def cmd_pins(a) -> int:
    m = Path(a.model_dir)
    files = sorted(p for p in m.rglob("*.onnx") if ".cache" not in p.parts)
    if not files:
        raise SystemExit(f"no .onnx files under {m}")
    import importlib.metadata as md

    def ver(name: str) -> str:
        try:
            return md.version(name)
        except md.PackageNotFoundError:
            return "not installed"

    pins = {
        "hf_repo": "ieasybooks-org/waraqa",
        "hf_revision": (m / "REVISION").read_text().strip() if (m / "REVISION").exists() else "unrecorded",
        "files": {str(p.relative_to(m)): sha256(p) for p in files},
        "python": platform.python_version(),
        "packages": {n: ver(n) for n in ("waraqa", "onnxruntime", "numpy", "opencv-python-headless", "pillow",
                                         "psutil")},
        "platform": platform.platform(), "machine": platform.machine(), "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
    }
    out = Path(a.out)
    write_json(out / "pins.json", pins)
    (out / "pins.txt").write_text("".join(f"{k}\t{v}\n" for k, v in pins["files"].items())
                                  + f"hf_revision\t{pins['hf_revision']}\npython\t{pins['python']}\n"
                                  + "".join(f"{k}\t{v}\n" for k, v in pins["packages"].items()), encoding="utf-8")
    print(f"pins: {len(files)} model files, revision {pins['hf_revision']}, onnxruntime {pins['packages']['onnxruntime']}")
    if a.expect:
        exp = json.loads(Path(a.expect).read_text(encoding="utf-8"))
        diff = sorted(k for k in set(exp["files"]) | set(pins["files"]) if exp["files"].get(k) != pins["files"].get(k))
        diff += sorted(f"{k} {exp['packages'].get(k)} here {pins['packages'].get(k)}" for k in exp["packages"]
                       if exp["packages"].get(k) != pins["packages"].get(k))
        if exp.get("hf_revision") != pins["hf_revision"]:
            diff.append(f"hf_revision {exp.get('hf_revision')} here {pins['hf_revision']}")
        if diff:
            print(f"STOP: differs from {a.expect}: {diff}")
            return 2
        print(f"pins match {a.expect}")
    return 0


def cmd_fetch(a) -> int:
    from huggingface_hub import snapshot_download
    m = Path(a.model_dir)
    snapshot_download("ieasybooks-org/waraqa", revision=a.revision, local_dir=str(m),
                      allow_patterns=["models/v1.onnx", "models/v1-int8.onnx", "book/*.onnx", "config.json"])
    (m / "REVISION").write_text(a.revision + "\n")
    print(f"fetch: ieasybooks-org/waraqa at {a.revision} into {m}")
    return 0


def cmd_machine(a) -> int:
    def run(cmd: list[str]) -> str:
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
        except (OSError, subprocess.TimeoutExpired) as e:
            return f"({' '.join(cmd)}: {e})\n"
    parts = [f"platform\t{platform.platform()}", f"python\t{sys.version.split()[0]}", f"cpu_count\t{os.cpu_count()}"]
    if sys.platform == "darwin":
        parts += ["== sysctl", run(["sysctl", "machdep.cpu.brand_string", "hw.model", "hw.memsize", "hw.ncpu",
                                     "hw.perflevel0.physicalcpu", "hw.perflevel1.physicalcpu"]),
                  "== sw_vers", run(["sw_vers"]), "== pmset -g", run(["pmset", "-g"])]
    else:
        parts += ["== lscpu", run(["lscpu"]), "== /proc/meminfo", Path("/proc/meminfo").read_text()[:400],
                  "== os-release", Path("/etc/os-release").read_text() if Path("/etc/os-release").exists() else ""]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "machine.txt").write_text("\n".join(parts) + "\n", encoding="utf-8")
    print(f"machine: {platform.platform()}, {os.cpu_count()} cpus, written to {out / 'machine.txt'}")
    return 0


# ---------------------------------------------------------------------------------------------------------- page

def run_book(waraqa: str, pages: list[dict], version: str, workers: int, model_dir: str, out: Path) -> tuple[dict, dict]:
    cmd = [waraqa, *[str(p["image"]) for p in pages], "--page", "--workers", str(workers),
           "--version", version, "--model-dir", model_dir, "-o", str(out)]
    m = measured(cmd)
    if m["code"] != 0:
        raise SystemExit(f"waraqa failed ({m['code']}) on {out}:\n{m['stderr_tail']}")
    texts = page_texts(out / "book.jsonl")
    missing = [p["page_id"] for p in pages if p["page_id"] not in texts]
    if missing:
        raise SystemExit(f"{out}/book.jsonl has no record for {missing}")
    return m, texts


def cmd_page(a) -> int:
    rows = load_pages(Path(a.pages_csv), Path(a.images), a.pages)
    books = by_book(rows)
    out = Path(a.out)
    waraqa = str(Path(sys.executable).with_name("waraqa"))
    settings = [a.workers] + ([os.cpu_count()] if a.also_all_cores and os.cpu_count() != a.workers else [])
    timing = []
    for workers in settings:
        for version in VERSIONS:
            first: dict[str, str] = {}
            for rep in range(1, a.repeats + 1):
                for book, pages in books.items():
                    run_dir = out / "page" / f"w{workers}" / version / f"rep{rep}" / book
                    m, texts = run_book(waraqa, pages, version, workers, a.model_dir, run_dir)
                    timing.append({"workers": workers, "version": version, "repeat": rep, "book": book,
                                   "pages": len(pages), "wall_s": round(m["wall_s"], 3),
                                   "s_per_page": round(m["wall_s"] / len(pages), 3), "maxrss_bytes": m["maxrss_bytes"]})
                    for pid, text in texts.items():
                        if rep == 1:
                            first[pid] = text
                            if workers == a.workers:
                                dst = out / "texts" / "page" / version / f"{pid}.txt"
                                dst.parent.mkdir(parents=True, exist_ok=True)
                                dst.write_text(text, encoding="utf-8")
                        elif text != first[pid]:
                            raise SystemExit(f"STOP: {version} workers {workers} repeat {rep} changed the text of {pid}")
                    print(f"page {version} w{workers} rep{rep} {book}: {len(pages)} pages, {m['wall_s']:.1f} s, "
                          f"{m['maxrss_bytes'] / 2**20:.0f} MiB")
    write_json(out / "page_timing.json", timing)
    print(f"page: {len(rows)} pages, {len(books)} books, {len(VERSIONS)} versions, {a.repeats} repeats; texts identical "
          f"across repeats")
    return 0


# ---------------------------------------------------------------------------------------------------------- lines

def page_gray(image: Path):
    from PIL import Image
    from waraqa.book.source import colour_or_gray
    from waraqa.ocr import flatten_alpha, to_luma_image
    import numpy as np
    with Image.open(image) as opened:
        img = colour_or_gray(opened)
    return np.asarray(to_luma_image(flatten_alpha(img)))


def crops_for(image: Path, finder):
    from waraqa.book.analyze import line_crop
    gray = page_gray(image)
    boxes = finder.detect(gray)
    return boxes, [line_crop(gray, b, neighbors=boxes) for b in boxes]


def crop_hash(crop) -> str:
    import numpy as np
    arr = np.ascontiguousarray(crop)
    return hashlib.sha256(f"{arr.shape}{arr.dtype}".encode() + arr.tobytes()).hexdigest()


def read_version(a, version: str, rows: list[dict]) -> dict:
    """One checkpoint in its own process: find and crop every page's lines, read them, time one-thread latency."""
    from waraqa.book.text_lines import TextLineDetector
    from waraqa.ocr import Waraqa
    m = Path(a.model_dir)
    finder = TextLineDetector(str(m / "book" / "lines.onnx"), threads=1)
    reader = Waraqa(str(m / "models" / f"{version}.onnx"), threads=1)
    pages, all_crops = {}, []
    for r in rows:
        boxes, crops = crops_for(r["image"], finder)
        reads = reader.recognize(crops, crop=False, split=False) if crops else []
        pages[r["page_id"]] = {"boxes": [[round(v, 3) for v in b] for b in boxes],
                               "crop_sha256": [crop_hash(c) for c in crops], "texts": [x.text for x in reads]}
        all_crops.extend(crops)
    latency = []
    for rep in range(1, a.repeats + 1):
        ms = []
        for i, c in enumerate(all_crops):
            t = time.perf_counter()
            reader.recognize([c], crop=False, split=False)
            if i >= WARM_UP:
                ms.append((time.perf_counter() - t) * 1000)
        ms.sort()
        latency.append({"repeat": rep, "lines": len(ms), "median_ms": round(statistics.median(ms), 3),
                        "p90_ms": round(ms[min(len(ms) - 1, int(0.9 * len(ms)))], 3)})
    return {"version": version, "pages": pages, "latency": latency}


def line_path_text(page_json: Path, texts: list[str]) -> str:
    """The FP16 page run's page with every line's text replaced by this checkpoint's read of the same line."""
    from waraqa.book.page import Page
    d = json.loads(page_json.read_text(encoding="utf-8"))
    if len(d["lines"]) != len(texts):
        raise SystemExit(f"{page_json}: {len(d['lines'])} lines in the page run, {len(texts)} found by the line finder")
    for line, text in zip(d["lines"], texts):
        line["text"] = text
    return Page.from_dict(d).text


def fp16_page_json(out: Path, workers: int, book: str, pid: str) -> Path:
    run = out / "page" / f"w{workers}" / "v1" / "rep1" / book
    for p in sorted((run / "pages").glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("source_name") == pid:
            return p
    raise SystemExit(f"no FP16 page record for {pid} under {run}: run `page` first")


def cmd_lines(a) -> int:
    rows = load_pages(Path(a.pages_csv), Path(a.images), a.pages)
    out = Path(a.out)
    results = {}
    for version in VERSIONS:            # a fresh process per checkpoint, so the crops are made twice, independently
        r = subprocess.run([sys.executable, __file__, "_read", "--model-dir", a.model_dir, "--images", a.images,
                            "--pages-csv", a.pages_csv, "--repeats", str(a.repeats), "--version", version]
                           + (["--pages", a.pages] if a.pages else []), capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit(f"line read {version} failed:\n{r.stderr[-2000:]}")
        results[version] = json.loads(r.stdout)
    fp, q = results["v1"]["pages"], results["v1-int8"]["pages"]
    unequal = [pid for pid in fp if fp[pid]["crop_sha256"] != q[pid]["crop_sha256"]]
    if unequal:
        raise SystemExit(f"STOP: line crops differ between the two checkpoints on {unequal}")
    book_of = {r["page_id"]: r["book_id"] for r in rows}
    for version in VERSIONS:
        for pid, page in results[version]["pages"].items():
            text = line_path_text(fp16_page_json(out, a.workers, book_of[pid], pid), page["texts"])
            dst = out / "texts" / "line" / version / f"{pid}.txt"
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(text, encoding="utf-8")
    write_json(out / "lines.json", {v: {"latency": results[v]["latency"],
                                       "pages": {pid: {"lines": len(p["texts"]), "crop_sha256": p["crop_sha256"]}
                                                 for pid, p in results[v]["pages"].items()}} for v in VERSIONS})
    n = sum(len(p["texts"]) for p in fp.values())
    print(f"lines: {len(fp)} pages, {n} lines, crops byte-identical across checkpoints; latency "
          + "; ".join(f"{v} median {results[v]['latency'][0]['median_ms']} ms, p90 {results[v]['latency'][0]['p90_ms']} ms"
                      for v in VERSIONS))
    return 0


def cmd_read(a) -> int:
    rows = load_pages(Path(a.pages_csv), Path(a.images), a.pages)
    print(json.dumps(read_version(a, a.version, rows), ensure_ascii=False))
    return 0


# ---------------------------------------------------------------------------------------------------------- cold

def cmd_cold(a) -> int:
    rows = []
    for rep in range(1, a.repeats + 1):
        for version in VERSIONS:
            code = ("import time; t=time.perf_counter(); from waraqa.book.convert import resolve_model_paths, "
                    "load_models_from_paths; p=resolve_model_paths(version=%r, model_dir=__import__('pathlib').Path(%r)); "
                    "load_models_from_paths(p); print(time.perf_counter()-t)") % (version, a.model_dir)
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
            rows.append({"repeat": rep, "version": version, "load_s": round(float(r.stdout.strip()), 3)})
            print(f"cold {version} rep{rep}: {rows[-1]['load_s']} s")
    write_json(Path(a.out) / "cold_start.json", rows)
    return 0


# ---------------------------------------------------------------------------------------------------------- theirs

THEIR_COMMIT = "48142bd4504f3757ba0b0de2dbbaec4bed76565a"
EXCLUDED_ROLES = ("header", "pagenum", "other", "figure_text")      # eval/benchmark.py cmd_pages at 48142bd


def benchmark_command(src: Path, run: Path, truth_dir: Path, flag: list[str]) -> list[str]:
    """eval/benchmark.py pages runs with cwd = the Waraqa checkout, so every folder it is given is absolute."""
    return [sys.executable, str(src / "eval" / "benchmark.py"), "pages", "--pred-dir", str(run.resolve()),
            "--truth-dir", str(truth_dir.resolve()), *flag]


def cmd_theirs(a) -> int:
    import importlib.util
    import re
    import shutil
    import tempfile
    from waraqa.alphabet import base_text, normalize_label
    src = Path(a.waraqa_src)
    head = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != THEIR_COMMIT:
        raise SystemExit(f"{src} is at {head or 'no commit'}, not {THEIR_COMMIT}")
    spec = importlib.util.spec_from_file_location("waraqa_benchmark", src / "eval" / "benchmark.py")
    bench = importlib.util.module_from_spec(spec)
    sys.modules["waraqa_benchmark"] = bench
    spec.loader.exec_module(bench)
    with Path(a.pages_csv).open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    books = by_book([dict(r) for r in rows])
    out, truth = Path(a.out), Path(a.truth)
    result = {}
    for version in VERSIONS:
        for mode, flag, norm in (("strict", [], normalize_label), ("base", ["--base-only"], base_text)):
            err = tot = 0
            printed = {}
            for book, pages in books.items():
                run = out / "page" / f"w{a.workers}" / version / "rep1" / book
                tmp = Path(tempfile.mkdtemp())
                try:
                    for p in pages:
                        shutil.copy(truth / f"{p['page_id']}.txt", tmp / f"{p['page_id']}.txt")
                    r = subprocess.run(benchmark_command(src, run, tmp, flag), capture_output=True, text=True,
                                       cwd=str(src))
                finally:
                    shutil.rmtree(tmp)
                m = re.search(r"Pages scored: (\d+)/(\d+).*Page error: ([0-9.]+)%", r.stdout)
                if r.returncode != 0 or not m or m.group(1) != m.group(2):
                    raise SystemExit(f"eval/benchmark.py failed on {run}:\n{r.stdout}\n{r.stderr[-1500:]}")
                b_err = b_tot = 0
                for p in pages:
                    rec = next(json.loads(f.read_text(encoding="utf-8")) for f in sorted((run / "pages").glob("*.json"))
                               if json.loads(f.read_text(encoding="utf-8")).get("source_name") == p["page_id"])
                    pred = " ".join(rec["lines"][i]["text"] for i in rec["order"]
                                    if rec["lines"][i]["role"] not in EXCLUDED_ROLES)
                    pn = " ".join(norm(pred).split())
                    tn = " ".join(norm((truth / f"{p['page_id']}.txt").read_text(encoding="utf-8")).split())
                    b_err += bench.edit_distance(pn, tn)
                    b_tot += len(tn)
                if f"{100 * b_err / max(1, b_tot):.2f}" != m.group(3):
                    raise SystemExit(f"{run} {mode}: benchmark printed {m.group(3)}%, the same functions give "
                                     f"{100 * b_err / max(1, b_tot):.2f}%")
                printed[book] = float(m.group(3))
                err, tot = err + b_err, tot + b_tot
            result.setdefault(version, {})[mode] = {"errors": err, "total": tot, "pct": round(100 * err / max(1, tot), 2),
                                                    "printed_per_book": printed}
            print(f"theirs {version} {mode}: page error {100 * err / max(1, tot):.2f}% ({err}/{tot}), "
                  f"{len(printed)} books agree with the script's own output")
    write_json(out / "theirs.json", {"benchmark": f"eval/benchmark.py pages at {THEIR_COMMIT}", "path": "page",
                                     "workers": a.workers, "results": result})
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("fetch", "machine", "pins", "page", "lines", "cold", "theirs", "_read"):
        s = sub.add_parser(name)
        if name not in ("machine", "theirs"):
            s.add_argument("--model-dir", required=True)
        if name == "theirs":
            s.add_argument("--waraqa-src", required=True)
            s.add_argument("--truth", required=True)
            s.add_argument("--pages-csv", required=True)
            s.add_argument("--workers", type=int, default=4)
        if name not in ("_read", "fetch"):
            s.add_argument("--out", required=True)
        if name == "fetch":
            s.add_argument("--revision", required=True)
        if name in ("page", "lines", "_read"):
            s.add_argument("--images", required=True)
            s.add_argument("--pages-csv", required=True)
            s.add_argument("--pages", default=None, help="comma-separated page ids (default: all in --pages-csv)")
        if name in ("page", "lines", "cold", "_read"):
            s.add_argument("--repeats", type=int, default=3)
        if name in ("page", "lines"):
            s.add_argument("--workers", type=int, default=4)
        if name == "page":
            s.add_argument("--also-all-cores", action="store_true")
        if name == "pins":
            s.add_argument("--expect", default=None)
        if name == "_read":
            s.add_argument("--version", choices=VERSIONS, required=True)
    a = ap.parse_args(argv)
    return {"fetch": cmd_fetch, "machine": cmd_machine, "pins": cmd_pins, "page": cmd_page, "lines": cmd_lines,
            "cold": cmd_cold, "theirs": cmd_theirs, "_read": cmd_read}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
