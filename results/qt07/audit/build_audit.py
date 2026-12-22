"""qt-07 blind audit packet (python3 results/qt07/audit/build_audit.py <out dir>, from the repository root): every place where FP16 and INT8 differ (both machines; the page and line paths give the
same text), one item per place, the line crop from the published JPEG, the two readings in random order, unlabelled.
Readings differ only at the place: the second reading is the FP16 line with that one span replaced by INT8's.
Lines with role header or pagenum are left out (not scored). Texts compared after the scorer's common()."""
import base64, csv, difflib, hashlib, importlib.util, io, json, random, sys
from pathlib import Path
from PIL import Image

JT = Path(__file__).resolve().parents[3]; RES = JT / "results/qt07"; IMG = RES / "pages"
spec = importlib.util.spec_from_file_location("s", JT / "scripts/qt07_score.py"); s = importlib.util.module_from_spec(spec); spec.loader.exec_module(s)
SKIP = {"header", "pagenum"}
SEED = 20261222

order = [r["page_id"] for r in csv.DictReader(open(JT / "trials/qt-07/pages.csv", encoding="utf-8", newline=""))]
places = {}   # key -> item
rot = set()
for m in ("apple", "older_x86"):
    base = RES / m / "page/w4"
    for f16 in sorted(base.glob("v1/rep1/*/pages/*.json")):
        a = json.load(open(f16)); b = json.load(open(str(f16).replace("/v1/", "/v1-int8/")))
        rot.add(a["rotation"]); pid = a["source_name"]
        assert [l["box"] for l in a["lines"]] == [l["box"] for l in b["lines"]]
        for li, (la, lb) in enumerate(zip(a["lines"], b["lines"])):
            if la["role"] in SKIP: continue
            wa, wb = s.common(la["text"]).split(), s.common(lb["text"]).split()
            if wa == wb: continue
            for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, wa, wb, autojunk=False).get_opcodes():
                if op == "equal": continue
                key = (pid, li, " ".join(wa), i1, i2, " ".join(wb[j1:j2]))
                it = places.setdefault(key, {"page_id": pid, "line": li, "role": la["role"], "box": la["box"],
                                             "fp16": wa, "i1": i1, "i2": i2, "int8_span": wb[j1:j2], "machines": []})
                it["machines"].append(m)
assert rot == {0}, rot
items = sorted(places.values(), key=lambda x: (order.index(x["page_id"]), x["line"], x["i1"]))
rng = random.Random(SEED)
out, key_rows = [], []
for n, it in enumerate(items, 1):
    wa = it["fp16"]; wint = wa[:it["i1"]] + it["int8_span"] + wa[it["i2"]:]
    r16 = {"before": " ".join(wa[:it["i1"]]), "span": " ".join(wa[it["i1"]:it["i2"]]), "after": " ".join(wa[it["i2"]:])}
    r8 = {"before": r16["before"], "span": " ".join(it["int8_span"]), "after": r16["after"]}
    fp16_first = rng.random() < 0.5
    first, second = (r16, r8) if fp16_first else (r8, r16)
    im = Image.open(IMG / f"{it['page_id']}.jpg"); W, H = im.size
    x0, y0, x1, y1 = it["box"]; h = y1 - y0
    cx0, cy0, cx1, cy1 = max(0, x0 - 30), max(0, int(y0 - 0.45 * h)), min(W, x1 + 30), min(H, int(y1 + 0.45 * h))
    crop = im.crop((cx0, cy0, cx1, cy1)).convert("RGB")
    # the line in question stays clear; the neighbouring lines that the padding brings in are dimmed, and a bar
    # at the right edge marks the line
    veil = Image.new("RGB", crop.size, (255, 255, 255)); mask = Image.new("L", crop.size, 120)
    from PIL import ImageDraw
    ImageDraw.Draw(mask).rectangle((0, y0 - cy0, crop.width, y1 - cy0), fill=0)
    crop = Image.composite(veil, crop, mask)
    ImageDraw.Draw(crop).rectangle((crop.width - 10, y0 - cy0, crop.width - 1, y1 - cy0), fill=(196, 30, 58))
    if crop.height > 180: crop = crop.resize((int(crop.width * 180 / crop.height), 180), Image.LANCZOS)
    buf = io.BytesIO(); crop.convert("RGB").save(buf, "JPEG", quality=85)
    iid = f"Q{n:03d}"
    out.append({"id": iid, "img": base64.b64encode(buf.getvalue()).decode(), "r1": first, "r2": second})
    key_rows.append({"item": iid, "page_id": it["page_id"], "line": it["line"], "role": it["role"],
                     "fp16_shown": 1 if fp16_first else 2, "fp16_span": r16["span"], "int8_span": r8["span"],
                     "machines": "+".join(it["machines"])})
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
with open(OUT / "audit_key.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(key_rows[0])); w.writeheader(); w.writerows(key_rows)
json.dump(out, open(OUT / "items_with_images.json", "w", encoding="utf-8"), ensure_ascii=False)
print(len(out), "items;", sum(1 for r in key_rows if r["machines"] == "apple+older_x86"), "on both machines;",
      sum(r["fp16_shown"] == 1 for r in key_rows), "with FP16 shown first")
