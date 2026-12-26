"""rf-01: the exact jt-02 runs the score_v3 re-score covers (trials/rf-01/rescore_runs.csv).

One row per results folder of jt-02 on the public test split: the folder, its conversations as the scorer counts them
(one per episode, setup and rep; the latest attempt is kept), the lines in runs.jsonl (a line more than conversations
is a superseded attempt), and the sha256 of runs.jsonl and meta.json. Dev pilot folders are not results and are left
out. The private set is not in this repository; it is re-scored on the lab's own machine (A43).

  python3 scripts/rf01_manifest.py            # write trials/rf-01/rescore_runs.csv
  python3 scripts/rf01_manifest.py --check    # exit 1 if the file differs from the results on disk
"""
import csv
import hashlib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "trials/rf-01/rescore_runs.csv"
BASES = ("results/jt02", "results/jt02_stage2", "results/jt02_reference", "results/jt02_mac")
FIELDS = ["folder", "split", "conversations", "file_lines", "runs_sha256", "meta_sha256"]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rows():
    out = []
    for base in BASES:
        for runs in sorted((ROOT / base).rglob("runs.jsonl")):
            folder = runs.parent
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
            if meta.get("split") != "test":
                continue
            keys, lines = set(), 0
            for line in runs.open(encoding="utf-8"):
                if line.strip():
                    r = json.loads(line)
                    keys.add((r["episode"], r["arm"], r.get("effort"), r["rep"]))
                    lines += 1
            out.append({"folder": str(folder.relative_to(ROOT)), "split": "test", "conversations": len(keys),
                        "file_lines": lines, "runs_sha256": sha(runs), "meta_sha256": sha(folder / "meta.json")})
    return out


def render(rs) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, FIELDS, lineterminator="\n")
    w.writeheader()
    w.writerows(rs)
    return buf.getvalue()


def main(argv):
    text = render(rows())
    if argv[:1] == ["--check"]:
        same = OUT.exists() and OUT.read_text(encoding="utf-8") == text
        print("manifest matches the results on disk" if same else "manifest differs from the results on disk")
        return 0 if same else 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    rs = rows()
    print(f"{OUT.relative_to(ROOT)}: {len(rs)} folders, {sum(r['conversations'] for r in rs)} conversations, "
          f"{sum(r['file_lines'] for r in rs)} lines; sha256 {sha(OUT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
