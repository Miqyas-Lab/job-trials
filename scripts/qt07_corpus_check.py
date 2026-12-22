#!/usr/bin/env python3
"""qt-07 training-data check, part 1: rebuild Waraqa's text corpus and look for the trial's books in its sources.

  python3 scripts/qt07_corpus_check.py --waraqa <Waraqa checkout at 48142bd> --out <dir>
  python3 scripts/qt07_corpus_check.py --self-test

1. Rebuilds Waraqa's Stage-1 text corpus with its own data/build_corpus.py at 48142bd, seed 42, twice: as released
   (benchmark exclusions on) and with --no-exclude-eval. Waraqa's README says the corpus v1 was trained on was built
   before the exclusion digest existed, so the second build can hold books the first leaves out; the page check uses
   both.
2. Reads the book-title column of every row in the Shamela and Hindawi shards that the script downloads, and looks
   for the eleven books of CSO-ADR-008 (pages.books in trials/qt-07-waraqa-fp16-int8.yaml). Under D5 a book whose
   title appears there is dropped, whatever the edition; a candidate that is only a partial match is listed for a
   person to judge, never decided here. For each candidate it also counts how many of that shard book's word 5-grams
   are in each rebuilt corpus, which shows whether the book was actually sampled.

Writes to --out: corpus_default.txt, corpus_no_exclusion.txt, their .exclusions.json manifests, and check.json
(sha256 of every downloaded shard and corpus, the shard schemas, the title matches). Needs network access to
huggingface.co (about 400 MB) and: pip install pyarrow huggingface_hub pillow pyyaml. Part 2, the 5-gram check of
each page's verified text against both corpora, runs once the pages are transcribed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRIAL = ROOT / "trials" / "qt-07-waraqa-fp16-int8.yaml"
WARAQA_COMMIT = "48142bd"
SHARDS = {   # exactly the files data/build_corpus.py downloads at 48142bd, with the column it reads book names from
    "shamela": ("ReligiousLLMs/shamela_all_diacritized_fully", "data/train-00000-of-00008-c5f0411c0d575a99.parquet",
                ("title", "BookName", "book_id"), "text"),
    "hindawi": ("alielfilali01/Hindawi-Books-dataset", "data/train-00000-of-00003-66985de4ae5a39e3.parquet",
                ("BookName",), "ChapterText"),
}
MARKS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه", "ـ": ""})
PUNCT = re.compile(r"[^\w\s]|_")


def norm(text: str) -> str:
    """Compare titles without tashkeel, tatweel, hamza seats, alef forms, ta marbuta, punctuation or extra spaces."""
    t = MARKS.sub("", unicodedata.normalize("NFC", text)).translate(FOLD)
    return " ".join(PUNCT.sub(" ", t).split())


def core_title(title: str) -> str:
    """The title as printed, without the volume after the Arabic comma or the subtitle after a colon."""
    return re.split(r"[،:]", title)[0].strip()


def match(core: str, shard_title: str) -> str | None:
    """'exact' when the whole shard title is the book's title; 'contains' when the title's words appear in it, in
    order and as whole words (for a person to judge); None otherwise."""
    a, b = norm(core), norm(shard_title)
    if not a or not b:
        return None
    if a == b:
        return "exact"
    return "contains" if re.search(rf"(?:^| ){re.escape(a)}(?: |$)", b) else None


def ngrams(text: str, n: int = 5) -> set[tuple[str, ...]]:
    w = norm(text).split()
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def books() -> list[dict]:
    import yaml
    return yaml.safe_load(TRIAL.read_text(encoding="utf-8"))["pages"]["books"]


def title_check(shard_files: dict[str, Path], corpora: dict[str, Path], trial_books: list[dict]) -> dict:
    import pyarrow.parquet as pq
    corpus_grams = {k: ngrams(p.read_text(encoding="utf-8")) for k, p in corpora.items()}
    out = {"schemas": {}, "rows": {}, "books": []}
    shard_rows = {}
    for name, path in shard_files.items():
        _, _, title_cols, text_col = SHARDS[name]
        names = pq.read_schema(path).names
        col = next((c for c in title_cols if c in names), None)
        out["schemas"][name] = {"columns": names, "title_column": col}
        if col is None:
            raise SystemExit(f"{name}: no title column among {title_cols} in {names}; the title check cannot run")
        t = pq.read_table(path, columns=[col, text_col])
        shard_rows[name] = list(zip(t[col].to_pylist(), t[text_col].to_pylist()))
        out["rows"][name] = {"rows": len(shard_rows[name]), "titles": len({str(x) for x, _ in shard_rows[name]})}
    for b in trial_books:
        core = core_title(b["title"])
        found = []
        for name, rows in shard_rows.items():
            hits: dict[str, list[str]] = {}
            for title, text in rows:
                kind = match(core, str(title or ""))
                if kind:
                    hits.setdefault(f"{kind}\t{title}", []).append(text or "")
            for key, texts in sorted(hits.items()):
                kind, title = key.split("\t", 1)
                grams = set().union(*(ngrams(t) for t in texts))
                found.append({"shard": name, "match": kind, "shard_title": title, "rows": len(texts),
                              "book_5grams": len(grams),
                              "in_corpus": {k: len(grams & g) for k, g in corpus_grams.items()}})
        exact = any(f["match"] == "exact" for f in found)
        out["books"].append({"id": b["id"], "title": b["title"], "searched_as": core, "candidates": found,
                             "verdict": "DROP (exact title in a shard; CSO-ADR-008 D5)" if exact
                             else "REVIEW (partial matches only)" if found else "clear (no title match)"})
    return out


def run(waraqa: Path, out: Path) -> int:
    head = subprocess.run(["git", "-C", str(waraqa), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    if head.stdout.strip()[:7] != WARAQA_COMMIT:
        raise SystemExit(f"{waraqa} is at {head.stdout.strip() or '?'}, not {WARAQA_COMMIT}")
    out.mkdir(parents=True, exist_ok=True)
    corpora = {"default": out / "corpus_default.txt", "no_exclusion": out / "corpus_no_exclusion.txt"}
    for key, extra in (("default", []), ("no_exclusion", ["--no-exclude-eval"])):
        cmd = [sys.executable, "data/build_corpus.py", "--out-corpus", str(corpora[key].resolve()), "--skip-eval",
               "--seed", "42", *extra]
        print("[qt07] " + " ".join(cmd), flush=True)
        env = {**os.environ, "PYTHONPATH": str((waraqa / "src").resolve())}   # the package is in src/, not installed
        subprocess.run(cmd, cwd=waraqa, check=True, env=env)
    from huggingface_hub import hf_hub_download   # cached by the builds above: nothing is downloaded twice
    shard_files = {name: Path(hf_hub_download(repo, file, repo_type="dataset"))
                   for name, (repo, file, _, _) in SHARDS.items()}
    result = {"trial": "qt-07-waraqa-fp16-int8", "waraqa_commit": WARAQA_COMMIT, "seed": 42,
              "sha256": {**{f"shard_{k}": sha256(p) for k, p in shard_files.items()},
                         **{f"corpus_{k}": sha256(p) for k, p in corpora.items()}},
              "corpus_lines": {k: sum(1 for _ in p.open(encoding="utf-8")) for k, p in corpora.items()},
              **title_check(shard_files, corpora, books())}
    (out / "check.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for b in result["books"]:
        print(f"  {b['id']}  {b['verdict']:45}  {b['searched_as']}")
        for c in b["candidates"]:
            print(f"        {c['match']:8} {c['shard']:8} {c['shard_title'][:60]}  in corpus: {c['in_corpus']}")
    print(f"[qt07] wrote {out / 'check.json'}")
    return 0


def self_test() -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq
    assert norm("الأَيّامُ") == norm("الايام") and norm("المنسيّون") == "المنسيون"
    assert core_title("ملوك العرب، ج1") == "ملوك العرب" and core_title("المنسيّون: 70 علمًا") == "المنسيّون"
    assert match("الأيام", "الأيّام") == "exact" and match("الأيام", "الأيام الأخيرة") == "contains"
    assert match("الأيام", "أيام العرب") is None and match("الرائد", "الرائدة") is None
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        pq.write_table(pa.table({"BookName": ["الأيام", "الأيام الأخيرة", "كتاب آخر"],
                                 "ChapterText": ["كان صبينا في الكتاب يحفظ القرآن كل يوم مع الشيخ", "نص", "نص آخر"]}),
                       d / "hind.parquet")
        pq.write_table(pa.table({"title": ["ملوك العرب - ط 2"], "text": ["رحلة في البلاد العربية"]}), d / "sham.parquet")
        (d / "c.txt").write_text("كان صبينا في الكتاب يحفظ القرآن\n", encoding="utf-8")
        r = title_check({"hindawi": d / "hind.parquet", "shamela": d / "sham.parquet"}, {"default": d / "c.txt"},
                        [{"id": "b05", "title": "الأيام، ج1"}, {"id": "b01", "title": "ملوك العرب، ج1"},
                         {"id": "b03", "title": "الرائد"}])
    v = {b["id"]: b for b in r["books"]}
    assert v["b05"]["verdict"].startswith("DROP") and len(v["b05"]["candidates"]) == 2
    exact = next(c for c in v["b05"]["candidates"] if c["match"] == "exact")
    assert exact["in_corpus"] == {"default": 2}           # two of the book's 5-grams were sampled into the corpus
    assert v["b01"]["verdict"].startswith("REVIEW")       # an edition suffix is a partial match: a person decides
    assert v["b03"]["verdict"].startswith("clear")
    print("self-test passed")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--waraqa", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        self_test()
        return 0
    if not (a.waraqa and a.out):
        ap.error("--waraqa and --out are required")
    return run(a.waraqa, a.out)


if __name__ == "__main__":
    sys.exit(main())
