#!/usr/bin/env python3
"""Quick Trial qt-07: the page photos turned into the images the typing-draft models read.

  python3 scripts/qt07_images.py --originals <dir of IMG_*.HEIC> --out <dir> [--which pages|spares|all]

For every row of trials/qt-07/pages.csv (and spares.csv with --which spares or all) this script
  1. reads the original HEIC named in image_file and refuses to go on if its sha256 is not the one in the manifest;
  2. applies the photo's orientation and resizes it, with Lanczos, to the largest size Claude's high-resolution tier
     takes without resizing again (long edge at most 2576 px and at most 4784 visual tokens of 28 x 28 px; the rule
     is the reference implementation in Anthropic's vision docs), so the draft model sees exactly this image;
  3. writes <page_id>.png (RGB, no metadata) and, at the end, draft_inputs.csv with page_id, the HEIC sha256, the
     PNG sha256, width, height and the library versions.
The same PNG goes to every draft model. These images are only for the typing draft; what Waraqa reads is decided
with the harness. Nothing is sent anywhere and nothing is spent. A second run writes the same files.
Requires Pillow and pillow-heif.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import math
import sys
from pathlib import Path

MAX_EDGE, MAX_TOKENS, PATCH = 2576, 4784, 28
TRIAL = Path(__file__).resolve().parent.parent / "trials" / "qt-07"


def visual_tokens(w: int, h: int) -> int:
    return math.ceil(w / PATCH) * math.ceil(h / PATCH)


def fits(w: int, h: int, max_edge: int = MAX_EDGE, max_tokens: int = MAX_TOKENS) -> bool:
    return (math.ceil(w / PATCH) * PATCH <= max_edge and math.ceil(h / PATCH) * PATCH <= max_edge
            and visual_tokens(w, h) <= max_tokens)


def target_size(w: int, h: int, max_edge: int = MAX_EDGE, max_tokens: int = MAX_TOKENS) -> tuple[int, int]:
    """The largest aspect-preserving size that fits both limits; an image that fits is returned unchanged."""
    if fits(w, h, max_edge, max_tokens):
        return w, h
    long_is_h = h >= w
    long_, short_ = (h, w) if long_is_h else (w, h)
    lo, hi = 1, long_
    while lo < hi:                      # largest long edge whose aspect-preserving size fits
        mid = (lo + hi + 1) // 2
        s = max(1, round(short_ * mid / long_))
        ww, hh = (s, mid) if long_is_h else (mid, s)
        if fits(ww, hh, max_edge, max_tokens):
            lo = mid
        else:
            hi = mid - 1
    s = max(1, round(short_ * lo / long_))
    return (s, lo) if long_is_h else (lo, s)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_manifest(which: str) -> list[dict]:
    names = {"pages": ["pages.csv"], "spares": ["spares.csv"], "all": ["pages.csv", "spares.csv"]}[which]
    rows = []
    for n in names:
        with (TRIAL / n).open(encoding="utf-8", newline="") as f:
            rows += list(csv.DictReader(f))
    return rows


def convert(src: Path) -> tuple[bytes, int, int]:
    from PIL import Image, ImageOps
    import pillow_heif
    pillow_heif.register_heif_opener()
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        w, h = target_size(*im.size)
        if (w, h) != im.size:
            im = im.resize((w, h), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG", compress_level=6)     # no optimize flag: same bytes on every run
    return buf.getvalue(), w, h


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--originals", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--which", choices=("pages", "spares", "all"), default="all")
    a = ap.parse_args(argv)
    import PIL
    import pillow_heif
    rows = read_manifest(a.which)
    bad = []
    for r in rows:
        src = a.originals / r["image_file"]
        if not src.is_file():
            bad.append(f"{r['page_id']}: {src} missing")
        elif sha256_file(src) != r["image_sha256"]:
            bad.append(f"{r['page_id']}: {src.name} sha256 is not the one in the manifest")
    if bad:
        print("refused, nothing written:\n" + "\n".join(bad), file=sys.stderr)
        return 2
    a.out.mkdir(parents=True, exist_ok=True)
    out_rows = []
    for r in rows:
        data, w, h = convert(a.originals / r["image_file"])
        (a.out / f"{r['page_id']}.png").write_bytes(data)
        out_rows.append({"page_id": r["page_id"], "image_file": r["image_file"], "heic_sha256": r["image_sha256"],
                         "png_sha256": hashlib.sha256(data).hexdigest(), "png_bytes": len(data), "width": w,
                         "height": h, "visual_tokens": visual_tokens(w, h), "pillow": PIL.__version__,
                         "pillow_heif": pillow_heif.__version__})
        print(f"{r['page_id']}: {w}x{h}, {visual_tokens(w, h)} visual tokens, {len(data):,} bytes")
    with (a.out / "draft_inputs.csv").open("w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(out_rows[0]))
        wr.writeheader()
        wr.writerows(out_rows)
    print(f"{len(out_rows)} images and draft_inputs.csv in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
