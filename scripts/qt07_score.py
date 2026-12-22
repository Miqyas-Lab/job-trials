#!/usr/bin/env python3
"""Quick Trial qt-07 (Waraqa OCR, FP16 against INT8): the page scorer, registered before any run.

The trial file trials/qt-07-waraqa-fp16-int8.yaml defines the measures; this script computes them.

  python3 scripts/qt07_score.py --truth <dir> --fp16 <dir> --int8 <dir> --manifest <csv> --path <line|page> --out <json>

  --truth     <page_id>.txt for each page: the verified transcription (UTF-8)
  --fp16/int8 <page_id>.txt for each page: the text the harness kept from that checkpoint
  --manifest  CSV with columns page_id, book_id, set (print_1960_1975 or print_1988_2016) and, optionally, layout
              (prose, dictionary or verse); each set and each layout is also summarised on its own (CSO-ADR-008)
  --path      which reading path the texts came from: "line" (identical line crops) or "page" (the book pipeline)

Measures, each summed over pages (errors over truth characters) and given as a percentage:
  base_cer_theirs    edit distance on Waraqa's own base_text (diacritics removed; ي/ى/ئ, ة/ه, hamza forms of alef and
                     ؤ folded; digits folded; punctuation removed), whitespace collapsed, as in its eval/benchmark.py
  letter_cer         diacritics removed, nothing folded: every letter, hamza form, ي/ى, ة/ه, digit and punctuation mark
                     stays distinct; a space before closing or after opening punctuation, and a group made only of
                     ornament symbols, are dropped in both texts, and every quote shape reads as " or '
  strict_cer_theirs  edit distance on Waraqa's normalize_label (NFC, diacritics and punctuation kept), whitespace collapsed
  der                over letters aligned to the same letter in the truth: the share whose set of diacritics differs,
                     counted where the truth or the output carries at least one diacritic
  der_marked         the same, counted only where the truth carries at least one diacritic
Output difference (no truth needed): letter and strict edit distance between the FP16 and INT8 texts, and the aligned
letters whose diacritics differ between them.
Interval: 95% bootstrap over books (all pages of a drawn book come with it), 4,000 draws, seed 7, for each checkpoint
and for the difference INT8 minus FP16, in percentage points.

Requires rapidfuzz (Levenshtein distance and alignment, compiled). The text functions below copy Waraqa 0.1.2
(src/waraqa/alphabet.py, Apache-2.0) so this file runs without installing Waraqa; the tests check the copy.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
import unicodedata
from pathlib import Path

from rapidfuzz.distance import Levenshtein

DRAWS, SEED = 4000, 7
MEASURES = ("base_cer_theirs", "letter_cer", "strict_cer_theirs", "der", "der_marked")

# --- copied from Waraqa 0.1.2, src/waraqa/alphabet.py (Apache-2.0) -------------------------------------------------
ARABIC_DIACRITICS_RE = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۜ۟-۪ۨ-ۭ]")
ARABIC_LETTER_RE = re.compile(r"[ء-غف-يٱپچژکگی]")
BASE_FOLD = str.maketrans({
    "ي": "ى", "ی": "ى", "ئ": "ى", "ک": "ك", "ة": "ه", "ۀ": "ه", "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و",
    "ـ": "", "۰": "0", "۱": "1", "۲": "2", "۳": "3", "۴": "4", "۵": "5", "۶": "6", "۷": "7", "۸": "8", "۹": "9",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4", "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
})


def normalize_label(text: str) -> str:
    text = unicodedata.normalize("NFC", text.strip())
    return re.sub(r"[ \t ]+", " ", text)


def strip_diacritics(text: str) -> str:
    return ARABIC_DIACRITICS_RE.sub("", text)


def base_text(text: str) -> str:
    s = strip_diacritics(unicodedata.normalize("NFC", text or ""))
    s = s.translate(BASE_FOLD)
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()
# --- end of the copy -------------------------------------------------------------------------------------------------


def their_base(text: str) -> str:
    """The page text as Waraqa's `pages` benchmark scores it with --base-only."""
    return " ".join(base_text(text).split())


def their_strict(text: str) -> str:
    """The page text as Waraqa's `pages` benchmark scores it by default."""
    return " ".join(normalize_label(text).split())


CLOSING_PUNCT = ".,:;!?،؛؟»)]"
OPENING_PUNCT = "«(["
SPACE_BEFORE_CLOSING = re.compile(r" ([" + re.escape(CLOSING_PUNCT) + r"])")
SPACE_AFTER_OPENING = re.compile(r"([" + re.escape(OPENING_PUNCT) + r"]) ")


ORNAMENT = re.compile(r"^[*\u2022\u2023\u2043\u204E\u2055\u2217\u25A0-\u25FF\u2600-\u26FF\u2700-\u27BF]+$")


# Every double-quote shape reads as ", every single-quote shape as ' (A198); « » are a different mark and stay.
QUOTES = str.maketrans({c: '"' for c in "\u201C\u201D\u201E\u201F\u2033\uFF02"} | {c: "'" for c in "\u2018\u2019\u201A\u201B\u2032\uFF07"})


def common(text: str) -> str:
    """NFC, tatweel removed, every run of whitespace (line breaks included) made one space, and no space before closing
    punctuation or after opening punctuation: print does not show those spaces reliably, so they are not scored (A194).
    A space between two words still counts. A group made only of ornament symbols (* * *, ❖, •) is dropped: ornaments
    are not text (A196); a symbol on a word, such as a footnote asterisk, stays. Quote shapes are one mark (A198)."""
    s = unicodedata.normalize("NFC", text).replace("ـ", "").translate(QUOTES)
    s = " ".join(w for w in s.split() if not ORNAMENT.match(w))
    s = SPACE_BEFORE_CLOSING.sub(r"\1", s)
    return SPACE_AFTER_OPENING.sub(r"\1", s)


def letters(text: str) -> str:
    return " ".join(strip_diacritics(common(text)).split())


def clusters(text: str) -> list[tuple[str, str]]:
    """Each base character with the diacritics written after it (sorted, so their order does not count). A diacritic
    with no base before it (the very start of the text) is dropped."""
    out: list[list] = []
    for ch in common(text):
        if ARABIC_DIACRITICS_RE.match(ch):
            if out:
                out[-1][1].append(ch)
        else:
            out.append([ch, []])
    return [(b, "".join(sorted(m))) for b, m in out]


def cer(pred: str, truth: str) -> tuple[int, int]:
    return Levenshtein.distance(pred, truth), len(truth)


def marks_compared(a: str, b: str) -> dict[str, int]:
    """Align the base characters of a and b; on each aligned pair that is the same Arabic letter, compare the diacritics.
    differ/either: pairs whose diacritics differ, out of pairs where a or b has one; differ_marked/marked_b: the same,
    out of pairs where b has one. missing/extra/wrong split differ: b has some and a none; a has some and b none; both
    have some but not the same."""
    ca, cb = clusters(a), clusters(b)
    sa, sb = "".join(x[0] for x in ca), "".join(x[0] for x in cb)
    n = {"either": 0, "differ": 0, "marked_b": 0, "differ_marked": 0, "missing": 0, "extra": 0, "wrong": 0}
    for op in Levenshtein.opcodes(sa, sb):
        if op.tag not in ("equal", "replace"):
            continue
        for k in range(min(op.src_end - op.src_start, op.dest_end - op.dest_start)):
            i, j = op.src_start + k, op.dest_start + k
            if sa[i] != sb[j] or not ARABIC_LETTER_RE.match(sb[j]):
                continue
            ma, mb = ca[i][1], cb[j][1]
            if mb:
                n["marked_b"] += 1
            if not (ma or mb):
                continue
            n["either"] += 1
            if ma != mb:
                n["differ"] += 1
                n["differ_marked"] += bool(mb)
                n["missing" if not ma else "extra" if not mb else "wrong"] += 1
    return n


def page_counts(pred: str, truth: str) -> dict[str, list[int]]:
    """[errors, total] per measure for one page and one checkpoint."""
    m = marks_compared(pred, truth)
    return {
        "base_cer_theirs": list(cer(their_base(pred), their_base(truth))),
        "letter_cer": list(cer(letters(pred), letters(truth))),
        "strict_cer_theirs": list(cer(their_strict(pred), their_strict(truth))),
        "der": [m["differ"], m["either"]],
        "der_marked": [m["differ_marked"], m["marked_b"]],
    }


def output_difference(fp16: str, int8: str) -> dict[str, int]:
    m = marks_compared(int8, fp16)
    return {"letter_edits": Levenshtein.distance(letters(int8), letters(fp16)),
            "strict_edits": Levenshtein.distance(their_strict(int8), their_strict(fp16)),
            "letters_with_diacritics_either": m["either"], "letters_with_diacritics_differing": m["differ"],
            "fp16_letters": len(letters(fp16).replace(" ", ""))}


def pct(e: int, t: int) -> float | None:
    return round(100.0 * e / t, 2) if t else None


def summarise(rows: list[dict], draws: int = DRAWS, seed: int = SEED) -> dict:
    """Totals, rates and the book bootstrap for one set of pages."""
    books: dict[str, list[dict]] = {}
    for r in rows:
        books.setdefault(r["book_id"], []).append(r)
    keys = sorted(books)

    def rates(sample: list[dict]) -> dict[str, tuple[float | None, float | None]]:
        out = {}
        for m in MEASURES:
            e16 = sum(r["fp16"][m][0] for r in sample); t16 = sum(r["fp16"][m][1] for r in sample)
            e8 = sum(r["int8"][m][0] for r in sample); t8 = sum(r["int8"][m][1] for r in sample)
            out[m] = (100.0 * e16 / t16 if t16 else None, 100.0 * e8 / t8 if t8 else None)
        return out

    rng = random.Random(seed)
    boot = {m: ([], [], []) for m in MEASURES}
    for _ in range(draws):
        sample = [r for b in (rng.choice(keys) for _ in keys) for r in books[b]]
        for m, (a, b) in rates(sample).items():
            if a is not None and b is not None:
                boot[m][0].append(a); boot[m][1].append(b); boot[m][2].append(b - a)

    def ci(xs: list[float]) -> list[float] | None:
        if not xs:
            return None
        s = sorted(xs)
        return [round(s[int(0.025 * (len(s) - 1))], 2), round(s[int(0.975 * (len(s) - 1))], 2)]

    out = {"pages": len(rows), "books": len(keys), "measures": {}}
    for m in MEASURES:
        e16 = sum(r["fp16"][m][0] for r in rows); t16 = sum(r["fp16"][m][1] for r in rows)
        e8 = sum(r["int8"][m][0] for r in rows); t8 = sum(r["int8"][m][1] for r in rows)
        r16, r8 = pct(e16, t16), pct(e8, t8)
        out["measures"][m] = {
            "fp16": {"errors": e16, "total": t16, "pct": r16, "ci95_pct": ci(boot[m][0])},
            "int8": {"errors": e8, "total": t8, "pct": r8, "ci95_pct": ci(boot[m][1])},
            "int8_minus_fp16_points": round(100.0 * e8 / t8 - 100.0 * e16 / t16, 2) if t16 and t8 else None,
            "int8_minus_fp16_ci95_points": ci(boot[m][2]),
        }
    d = {k: sum(r["output_difference"][k] for r in rows) for k in rows[0]["output_difference"]} if rows else {}
    d["pages_identical"] = sum(1 for r in rows if r["identical"])
    out["output_difference"] = d
    return out


def score(truth: Path, fp16: Path, int8: Path, manifest: Path, path: str, draws: int = DRAWS) -> dict:
    with manifest.open(encoding="utf-8", newline="") as f:
        pages = list(csv.DictReader(f))
    if not pages or {"page_id", "book_id", "set"} - set(pages[0]):
        raise SystemExit("manifest needs the columns page_id, book_id, set")
    rows, missing = [], []
    for p in pages:
        files = [truth / f"{p['page_id']}.txt", fp16 / f"{p['page_id']}.txt", int8 / f"{p['page_id']}.txt"]
        gone = [str(x) for x in files if not x.is_file()]
        if gone:
            missing += gone
            continue
        t, a, b = (x.read_text(encoding="utf-8") for x in files)
        rows.append({"page_id": p["page_id"], "book_id": p["book_id"], "set": p["set"], "layout": p.get("layout") or "",
                     "fp16": page_counts(a, t), "int8": page_counts(b, t),
                     "output_difference": output_difference(a, b), "identical": their_strict(a) == their_strict(b)})
    if missing:
        raise SystemExit("missing files (every registered page is scored, none skipped):\n" + "\n".join(missing))
    sets = {"all": rows, **{s: [r for r in rows if r["set"] == s] for s in sorted({r["set"] for r in rows})}}
    layouts = {k: [r for r in rows if r["layout"] == k] for k in sorted({r["layout"] for r in rows} - {""})}
    return {"trial": "qt-07-waraqa-fp16-int8", "scorer": "scripts/qt07_score.py", "path": path,
            "bootstrap": {"draws": draws, "seed": SEED, "cluster": "book", "interval": "95% percentile"},
            "sets": {k: summarise(v, draws) for k, v in sets.items() if v},
            "layouts": {k: summarise(v, draws) for k, v in layouts.items()},
            "pages": [{k: r[k] for k in ("page_id", "book_id", "set", "layout", "fp16", "int8", "output_difference", "identical")}
                      for r in rows]}


def self_test() -> None:
    t = "قَالَ الشَّيْخُ: إِنَّ العِلْمَ نُورٌ."
    assert page_counts(t, t)["der"] == [0, 12] and page_counts(t, t)["letter_cer"][0] == 0   # 12 marked letters
    no_shadda = t.replace("الشَّيْخُ", "الشَيْخُ")
    assert page_counts(no_shadda, t)["der"] == [1, 12] and marks_compared(no_shadda, t)["wrong"] == 1
    assert page_counts("على", "علي")["letter_cer"] == [1, 3] and page_counts("على", "علي")["base_cer_theirs"][0] == 0
    shadda_first, fatha_first = "بَّ", "بَّ"                    # the same mark, typed two ways
    assert clusters(shadda_first) == clusters(fatha_first) and their_strict(shadda_first) == their_strict(fatha_first)
    print("self-test passed")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--truth", type=Path); ap.add_argument("--fp16", type=Path); ap.add_argument("--int8", type=Path)
    ap.add_argument("--manifest", type=Path); ap.add_argument("--path", choices=("line", "page"))
    ap.add_argument("--out", type=Path); ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        self_test()
        return 0
    if not all((a.truth, a.fp16, a.int8, a.manifest, a.path, a.out)):
        ap.error("--truth, --fp16, --int8, --manifest, --path and --out are all required")
    res = score(a.truth, a.fp16, a.int8, a.manifest, a.path)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    al = res["sets"]["all"]
    print(f"{al['pages']} pages, {al['books']} books, path {a.path}")
    for m, v in al["measures"].items():
        print(f"  {m:18} FP16 {v['fp16']['pct']}%  INT8 {v['int8']['pct']}%  INT8-FP16 {v['int8_minus_fp16_points']} "
              f"points {v['int8_minus_fp16_ci95_points']}")
    print(f"  identical pages: {al['output_difference']['pages_identical']}/{al['pages']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
