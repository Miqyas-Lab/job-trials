#!/usr/bin/env python3
"""Build the Hugging Face dataset Miqyas-Lab/miqyas-quick-trials from this repository. Only qt-07 so far.

    python3 scripts/build_hf_quick_trials.py            # writes hf/quick-trials/
    python3 scripts/build_hf_quick_trials.py --check    # rebuilds in a temporary folder; fails if hf/quick-trials differs

Needs the datasets library. Every configuration is Parquet, because the Hub picks one loader for a whole dataset
repository from its first configuration: page photographs (embedded) and plain tables can only share a repository as
Parquet. The page tables are split into files of PAGES_PER_FILE rows so each stays under GitHub's 50 MB warning.

Every number and text comes from files already published here: trials/qt-07/*.csv, the trial file, results/qt07/ and
findings/qt07-waraqa-fp16-int8/results.json. The script checks the images and transcriptions against the sha256 values
registered before the runs, and the per-page scores and audit counts against the scorer's totals and results.json.
"""
from __future__ import annotations

import csv
import filecmp
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "hf" / "quick-trials"
SLUG = "qt07-waraqa-fp16-int8"
MACHINES = {"apple": "apple_m4", "older_x86": "epyc_7571"}       # folder name -> column name
CKPTS = {"fp16": "v1", "int8": "v1-int8"}                        # checkpoint -> folder name under texts/page/
PAGES_PER_FILE = 10


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def pct(errors_total: list[int]) -> float | None:
    e, t = errors_total
    return round(100 * e / t, 2) if t else None


def rows_csv(p: Path) -> list[dict]:
    with p.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_parquet(rows: list[dict], path: Path, image: bool = False) -> None:
    from datasets import Dataset, Image
    ds = Dataset.from_list(rows)
    if image:
        ds = ds.cast_column("image", Image())
    path.parent.mkdir(parents=True, exist_ok=True)
    ds.to_parquet(str(path), batch_size=5)


def qt07_pages(out: Path) -> list[dict]:
    trial = yaml.safe_load((ROOT / "trials/qt-07-waraqa-fp16-int8.yaml").read_text(encoding="utf-8"))
    books = {b["id"]: b for b in trial["pages"]["books"]}
    truth_reg = {r["page_id"]: r for r in rows_csv(ROOT / "trials/qt-07/truth_sha256.csv")}
    scores = {m: {p["page_id"]: p for p in json.loads((ROOT / f"results/qt07/scores/score_{m}_page.json")
                                                      .read_text(encoding="utf-8"))["pages"]} for m in MACHINES}
    rows = []
    for page in rows_csv(ROOT / "trials/qt-07/pages.csv"):
        pid, book = page["page_id"], books[page["book_id"]]
        img = ROOT / f"results/qt07/pages/{pid}.jpg"
        assert sha256(img) == page["jpg_sha256"], f"{pid}: image differs from pages.csv"
        truth = ROOT / f"results/qt07/truth/{pid}.txt"
        assert sha256(truth) == truth_reg[pid]["sha256"], f"{pid}: truth differs from the registered sha256"
        row = {
            "image": {"bytes": img.read_bytes(), "path": f"{pid}.jpg"}, "page_id": pid, "book_id": page["book_id"], "book_title": book["title"],
            "author": book["author"], "edition": book["edition"], "publisher": book["publisher"],
            "year": int(page["year"]), "print_set": page["set"], "layout": page["layout"],
            "truth_source": truth_reg[pid]["truth"], "credit_ar": book["credit_ar"], "credit_en": book["credit_en"],
            "image_sha256": page["jpg_sha256"], "truth_text": truth.read_text(encoding="utf-8"),
        }
        for m, col in MACHINES.items():
            for ck, folder in CKPTS.items():
                row[f"waraqa_{ck}_{col}"] = (ROOT / f"results/qt07/{m}/texts/page/{folder}/{pid}.txt").read_text(encoding="utf-8")
        for m, col in MACHINES.items():
            s = scores[m][pid]
            assert (s["book_id"], s["set"]) == (page["book_id"], page["set"]), f"{pid}: score row does not match"
            for ck in CKPTS:
                row[f"letter_error_pct_{ck}_{col}"] = pct(s[ck]["letter_cer"])
                row[f"tashkeel_error_pct_{ck}_{col}"] = pct(s[ck]["der"])
        rows.append(row)
    # the per-page counts add up to the scorer's all-pages totals
    for m in MACHINES:
        meas = json.loads((ROOT / f"results/qt07/scores/score_{m}_page.json").read_text(encoding="utf-8"))["sets"]["all"]["measures"]
        for ck in CKPTS:
            for key in ("letter_cer", "der"):
                e = sum(scores[m][r["page_id"]][ck][key][0] for r in rows)
                t = sum(scores[m][r["page_id"]][ck][key][1] for r in rows)
                assert (e, t) == (meas[key][ck]["errors"], meas[key][ck]["total"]), f"{m} {ck} {key}: pages do not add up"
    n = -(-len(rows) // PAGES_PER_FILE)
    for i in range(n):
        write_parquet(rows[i * PAGES_PER_FILE:(i + 1) * PAGES_PER_FILE],
                      out / f"qt07/pages/test-{i:05d}-of-{n:05d}.parquet", image=True)
    return rows


def qt07_audit(out: Path, results: dict) -> list[dict]:
    items = {x["id"]: x for x in json.loads((ROOT / "results/qt07/audit/items.json").read_text(encoding="utf-8"))}
    check = {r["item"]: r for r in rows_csv(ROOT / "results/qt07/audit/truth_check_reviewer1.csv")}
    rows = []
    for k in rows_csv(ROOT / "results/qt07/audit/audit_key.csv"):
        it, c = items[k["item"]], check[k["item"]]
        fp16, int8 = (it["reading_1"], it["reading_2"]) if k["fp16_shown"] == "1" else (it["reading_2"], it["reading_1"])
        assert (fp16["span"], int8["span"]) == (k["fp16_span"], k["int8_span"]), f"{k['item']}: key and items disagree"
        rows.append({
            "item": k["item"], "page_id": k["page_id"], "line": int(k["line"]), "role": k["role"],
            "machines": k["machines"].replace("apple", "apple_m4").replace("older_x86", "epyc_7571").split("+"),
            "before": fp16["before"], "fp16_span": k["fp16_span"], "int8_span": k["int8_span"], "after": fp16["after"],
            "fp16_shown_first": k["fp16_shown"] == "1", "reviewer_matched": c["reviewer"],
            "truth_check": c["truth_check"], "edits_to_truth_fp16": int(c["d_fp16"]), "edits_to_truth_int8": int(c["d_int8"]),
        })
    counts = {v: sum(r["reviewer_matched"] == v for r in rows) for v in ("fp16", "int8", "both", "neither")}
    want = {v: results["audit"]["all"][v] for v in counts}
    assert counts == want and len(rows) == results["audit"]["places"], f"audit counts {counts} != results.json {want}"
    write_parquet(rows, out / "qt07/audit/test-00000-of-00001.parquet")
    return rows


def signed(x: float) -> str:
    return f"{x:+.2f}".replace("+0.00", "0.00").replace("-0.00", "0.00")


def card(results: dict, pages: list[dict], audit: list[dict]) -> str:
    site = yaml.safe_load((ROOT / "site/pages.yaml").read_text(encoding="utf-8"))
    entry = site["trials"][SLUG]
    acc, mach = results["accuracy"], results["machines"]
    names = {"apple": f"{mach['apple']['name'].split(' (')[0]}", "older_x86": mach["older_x86"]["cpu"]}
    table = ["| Machine | Measure | FP16 (%) | INT8 (%) | INT8 − FP16, points [95% interval] |", "| --- | --- | --- | --- | --- |"]
    for m in MACHINES:
        for key, label in (("letter_cer", "Letter error"), ("der", "Tashkeel error")):
            a = acc[m]["page"]["all"]["measures"][key]
            lo, hi = a["int8_minus_fp16_ci95_points"]
            table.append(f"| {names[m]} | {label} | {a['fp16']['pct']:.2f} | {a['int8']['pct']:.2f} | "
                         f"{signed(a['int8_minus_fp16_points'])} [{signed(lo)}, {signed(hi)}] |")
    au = results["audit"]
    same = results["cross_machine_identical_text"]["page"]
    sources = {s: sum(p["truth_source"] == s for p in pages) for s in ("pilot", "two_proofreaders", "one_proofreader")}
    years = sorted(p["year"] for p in pages)
    sha = results["checkpoint_sha256"]
    sp = {m: {ck: results["speed"][m]["page_path"]["w4"][ck]["s_per_page"] for ck in CKPTS} for m in MACHINES}
    draws = json.loads((ROOT / "results/qt07/scores/score_apple_page.json").read_text(encoding="utf-8"))["bootstrap"]["draws"]
    return f"""---
license: other
license_name: miqyas-quick-trials
license_link: LICENSE.md
language:
- ar
- en
pretty_name: "Miqyas Lab — Miqyas Quick Trials"
task_categories:
- image-to-text
tags:
- arabic
- ocr
- tashkeel
- diacritics
- quantization
- evaluation
size_categories:
- n<1K
configs:
- config_name: qt07_pages
  default: true
  data_files:
  - split: test
    path: qt07/pages/*.parquet
- config_name: qt07_audit
  data_files:
  - split: test
    path: qt07/audit/*.parquet
---

# Miqyas Lab — Miqyas Quick Trials

Quick Trials from [Miqyas Lab](https://miqyaslab.com/en/) (مختبر مقياس), an independent lab that tests AI models on
real work in Arabic and publishes every number. A Quick Trial asks one measured question about one model: numbers
only, no verdict. Each trial has its own configurations here; the page, registration and raw outputs are on GitHub.

## qt-07 · {entry['en']['title']}

Quick Trial · exploratory. {results['model'].split(' (')[0]} (`{results['model'].split('(')[1].split(',')[0]}`, revision
`{results['revision']}`): the FP16 checkpoint (`{results['checkpoints']['fp16']}`, sha256 `{sha['fp16']}`) against the
INT8 checkpoint (`{results['checkpoints']['int8']}`, sha256 `{sha['int8']}`). Both read the same {results['pages']['count']}
photographed pages from {results['pages']['books']} printed Arabic books ({years[0]} to {years[-1]}) on a {names['apple']} and
an {names['older_x86']} ({mach['older_x86']['name'].split(' (')[0]}, {mach['older_x86']['threads']} threads), scored against proofread transcriptions. Full page pipeline, all {results['pages']['count']} pages:

{chr(10).join(table)}

The interval comes from {draws} bootstrap draws over books. Blind audit of all {au['places']} places where the two
readings differ: FP16 matched the print at {au['all']['fp16']}, INT8 at {au['all']['int8']}, both at {au['all']['both']}, neither at
{au['all']['neither']} (sign test p = {au['all']['sign_test_p']}). Text identical on both machines: FP16 on {same['fp16']['identical']} of
{same['fp16']['of']} pages, INT8 on {same['int8']['identical']} of {same['int8']['of']}. Seconds per page with 4 workers: {names['apple']} FP16
{sp['apple']['fp16']}, INT8 {sp['apple']['int8']}; {names['older_x86']} FP16 {sp['older_x86']['fp16']}, INT8 {sp['older_x86']['int8']}.

Page: https://miqyaslab.com/en/findings/{SLUG}/

### Configurations

- **qt07_pages** ({len(pages)} rows): one row per page. The photograph (`image`); the book, its edition, publisher and
  credit (`credit_ar`, `credit_en`); the print set and layout; who proofread it (`truth_source`: pilot
  {sources['pilot']}, two proofreaders {sources['two_proofreaders']}, one proofreader {sources['one_proofreader']}); the proofread text
  (`truth_text`); Waraqa's page-pipeline output for each checkpoint on each machine (`waraqa_fp16_apple_m4`,
  `waraqa_int8_apple_m4`, `waraqa_fp16_epyc_7571`, `waraqa_int8_epyc_7571`); and each output's letter and tashkeel
  error in percent. The line pipeline gave the same text as the page pipeline on every page, so only the page
  pipeline's text is here.
- **qt07_audit** ({len(audit)} rows): every place where the FP16 and INT8 readings differ, with the line, the two spans
  and their context, and which one the blind reviewer found matching the print (`reviewer_matched`: fp16, int8,
  both or neither). `truth_check` is a quality check of the reviewer, not part of the registered audit: `fp16` or
  `int8` when only that span, with two words of context each side, appears in the proofread text, `both_in_truth`
  when both do, and otherwise `fp16_closer`, `int8_closer` or `tie` by edit distance to the proofread text
  (`edits_to_truth_fp16`, `edits_to_truth_int8`; `results/qt07/audit/check_against_truth.py`).

```python
from datasets import load_dataset
pages = load_dataset("Miqyas-Lab/miqyas-quick-trials", "qt07_pages", split="test")
audit = load_dataset("Miqyas-Lab/miqyas-quick-trials", "qt07_audit", split="test")
```

Scores were computed with `scripts/qt07_score.py` in the repository, which also defines the text normalisation;
the error columns can be recomputed from the text columns with it.

### Rights and use

The page photographs and transcriptions, Waraqa's outputs included, come from books whose rights stay with their
rights holders. Each book is shared for testing purposes with its rights holder's written permission, on condition of
its credit. Use them to test and evaluate models, with the credit; do not train models on them. Scores, audit answers
and code are MIT. See LICENSE.md.

## Source

Everything is in [github.com/Miqyas-Lab/job-trials](https://github.com/Miqyas-Lab/job-trials): the registration
(`trials/qt-07-waraqa-fp16-int8.yaml`), the results (`findings/{SLUG}/`) and the raw outputs, scores and audit
(`results/qt07/`), at commit `{results['results_commit'][:7]}` for the results. This dataset is rebuilt from them by
`scripts/build_hf_quick_trials.py`.

## Citation

```bibtex
@misc{{miqyaslab_qt07_2026,
  title        = {{Miqyas Lab — Miqyas Quick Trials (qt-07): {entry['en']['title']}}},
  author       = {{{{Miqyas Lab}}}},
  year         = {{2026}},
  howpublished = {{\\url{{https://miqyaslab.com/en/findings/{SLUG}/}}}},
  note         = {{https://huggingface.co/datasets/Miqyas-Lab/miqyas-quick-trials}}
}}
```

Miqyas Lab is not affiliated with Miqyas Al Dhad (miqyasaldhad.com), Miqyas AI (miqyashq.com) or Miqyas (miqyas.ai).
"""


LICENSE = """# Terms for miqyas-quick-trials

This dataset holds two kinds of material under two sets of terms.

1. **Book pages and their text.** The page photographs, the proofread transcriptions (`truth_text`) and the models'
   readings of the pages (the `waraqa_*` columns, and the spans and context in `qt07_audit`) reproduce printed books.
   Their rights stay with the books' rights holders. Each book is shared for testing purposes with its rights holder's
   written permission, on condition of the credit in the `credit_ar` and `credit_en` columns. You may use them to test
   and evaluate models, giving that credit. You may not train models on them or republish them for any other use.

2. **Everything else** (scores, audit answers, page and book metadata, and code): MIT, as the
   [job-trials repository](https://github.com/Miqyas-Lab/job-trials/blob/main/LICENSE).
"""


def build(out: Path) -> None:
    results = json.loads((ROOT / f"findings/{SLUG}/results.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True)
    pages = qt07_pages(out)
    audit = qt07_audit(out, results)
    (out / "README.md").write_text(card(results, pages, audit), encoding="utf-8")
    (out / "LICENSE.md").write_text(LICENSE, encoding="utf-8")


def same_tree(a: Path, b: Path) -> list[str]:
    fa = sorted(p.relative_to(a).as_posix() for p in a.rglob("*") if p.is_file())
    fb = sorted(p.relative_to(b).as_posix() for p in b.rglob("*") if p.is_file())
    diff = sorted(set(fa) ^ set(fb))
    for f in sorted(set(fa) & set(fb)):
        if f.endswith(".parquet"):
            import pyarrow.parquet as pq
            if pq.read_table(a / f).to_pylist() != pq.read_table(b / f).to_pylist():
                diff.append(f)
        elif not filecmp.cmp(a / f, b / f, shallow=False):
            diff.append(f)
    return diff


def main() -> int:
    if "--check" in sys.argv[1:]:
        with tempfile.TemporaryDirectory() as t:
            build(Path(t) / "out")
            diff = same_tree(Path(t) / "out", OUT) if OUT.exists() else ["hf/quick-trials missing"]
        print("hf/quick-trials up to date" if not diff else "hf/quick-trials differs: " + ", ".join(diff))
        return 1 if diff else 0
    if OUT.exists():
        shutil.rmtree(OUT)
    build(OUT)
    files = [p for p in OUT.rglob("*") if p.is_file()]
    print(f"hf/quick-trials: {len(files)} files, {sum(p.stat().st_size for p in files)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
