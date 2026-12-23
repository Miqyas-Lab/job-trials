"""The Hugging Face dataset folder hf/quick-trials is rebuilt from the published record and matches what is committed."""
import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "hf" / "quick-trials"
pq = pytest.importorskip("pyarrow.parquet")
pytest.importorskip("datasets")


def rows(pattern):
    return [r for f in sorted(OUT.glob(pattern)) for r in pq.read_table(f).to_pylist()]


def test_folder_rebuilds_identically():
    r = subprocess.run([sys.executable, "scripts/build_hf_quick_trials.py", "--check"], cwd=ROOT,
                       capture_output=True, text=True)
    assert r.returncode == 0 and "up to date" in r.stdout, r.stdout + r.stderr[-2000:]


def test_card_header_and_configs():
    text = (OUT / "README.md").read_text(encoding="utf-8")
    head = yaml.safe_load(text.split("---\n")[1])
    assert head["license"] == "other" and head["license_link"] == "LICENSE.md" and (OUT / "LICENSE.md").exists()
    for c in head["configs"]:
        for f in c["data_files"]:
            assert f["path"].endswith(".parquet") and list(OUT.glob(f["path"])), f"{c['config_name']}: {f['path']}"
    assert "Quick Trial · exploratory" in text and "do not train models on them" in text
    assert "Emirates" not in text


def test_files_stay_under_githubs_warning():
    assert all(f.stat().st_size < 50_000_000 for f in OUT.rglob("*") if f.is_file())


def test_pages_are_the_registered_photographs_and_audit_matches_results():
    pages = rows("qt07/pages/*.parquet")
    reg = {r["page_id"]: r["jpg_sha256"] for r in csv.DictReader((ROOT / "trials/qt-07/pages.csv").open(encoding="utf-8"))}
    assert len(pages) == 30 and all(hashlib.sha256(p["image"]["bytes"]).hexdigest() == reg[p["page_id"]] for p in pages)
    assert all(p["credit_ar"] and p["credit_en"] for p in pages)
    audit = rows("qt07/audit/*.parquet")
    results = json.loads((ROOT / "findings/qt07-waraqa-fp16-int8/results.json").read_text(encoding="utf-8"))
    assert len(audit) == results["audit"]["places"]
    for v in ("fp16", "int8", "both", "neither"):
        assert sum(a["reviewer_matched"] == v for a in audit) == results["audit"]["all"][v]
