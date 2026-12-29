"""Errata (errata policy v1) and Erratum #1 on jt-02 (CSO-ADR-013 (2)).

Every number in an erratum is read from the record, never typed; the compact table's v2 columns are the figures the
stage 2 page published; an erratum without its publication date stops the build; pages it does not name are untouched.
"""
import html
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def bsp(monkeypatch):
    monkeypatch.setenv("MQ_DRAFT", "1")            # Erratum #1 is a draft until Gate 3 sets its date
    spec = importlib.util.spec_from_file_location("bsp_errata", ROOT / "scripts/build_site_pages.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def plain(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


# Digits that are names, not measurements: ids, versions, models, the DOI and the erratum's own number.
NAMES = [r"jt-02-v1\.0", r"10\.5281/zenodo\.\d+", r"jt-02", r"rf-01", r"score_v[23]", r"v1\.1", r"v1", r"v2", r"v3",
         r"Jais 3 7B", r"Fanar 2 27B", r"stage [12]", r"#2", r"#1", r"رقم 1", r"Trial #2", r"#\d", r"\(%\)"]


def test_erratum_text_has_no_typed_number(bsp):
    pages = bsp.load("pages.yaml")
    for e in bsp.errata_list(pages):
        texts = [t for lang in ("ar", "en") for t in e["text"][lang]]
        texts += [n[lang] for n in e["notes"].values() for lang in ("ar", "en")]
        for t in texts + [e["title"]["ar"], e["title"]["en"]]:
            rest = re.sub(r"\{[a-z_0-9]+\}", " ", t)          # bound values
            for rx in NAMES:
                rest = re.sub(rx, " ", rest)
            assert not re.search(r"[0-9٠-٩]", rest), f"erratum {e['n']}: a typed number in {rest!r}"


def test_every_erratum_value_is_printed_as_read_from_the_record(bsp):
    pages = bsp.load("pages.yaml")
    for e in bsp.errata_list(pages):
        for lang in ("ar", "en"):
            out = plain("".join(bsp.erratum_text(e, t, pages) for t in e["text"][lang]))
            for k, spec in e["values"].items():
                ref, kind = (spec, "pct1") if isinstance(spec, str) else (spec["ref"], spec.get("fmt", "pct1"))
                if "{" + k + "}" in "".join(e["text"][lang]):
                    assert plain(bsp.fmt(bsp.get(ref), kind)) in out, (lang, k)


def test_an_undated_erratum_stops_the_build(bsp, monkeypatch):
    monkeypatch.delenv("MQ_DRAFT")
    pages = bsp.load("pages.yaml")
    if all(e.get("published") for e in pages.get("errata") or []):
        pytest.skip("every erratum is dated")
    with pytest.raises(ValueError, match="no publication date"):
        bsp.errata_list(pages)


def test_a_failed_check_stops_the_build(bsp):
    pages = bsp.load("pages.yaml")
    e = dict(pages["errata"][0], checks=[{"ref": "rf01-reliability-floor:part1.private_flags.cleared", "equals": 2}])
    with pytest.raises(ValueError, match="erratum 1"):
        bsp.errata_list({**pages, "errata": [e]})


def test_compact_table_v2_columns_are_the_published_figures(bsp):
    """"score_v2 as published": the table's v2 cells must equal the stage 2 page's own published table."""
    pages = bsp.load("pages.yaml")
    t = pages["trials"]["jt02-riyadh-stage2"]
    main = {r["name"]: r for r in t["table"]["rows"]}
    for r in t["erratum_table"]["rows"]:
        m = main[r["name"]]
        assert bsp.get(r["pub2"]) == bsp.get(m["pub"]), r["name"]
        assert bsp.get(r["cost2"]) == bsp.get(m["cost"]), r["name"]
        if "priv2" in r:
            assert bsp.get(r["priv2"]) == bsp.get(m["priv"]), r["name"]
    names = [r["name"] for r in t["erratum_table"]["rows"]]
    assert names == [r["name"] for r in t["table"]["rows"]]          # same models, same order as the page


def test_closed_model_v3_figures_are_the_pages_posthoc_columns():
    r = json.loads((ROOT / "findings/rf01-reliability-floor/results.json").read_text(encoding="utf-8"))["part1"]
    assert r["posthoc_audit"] == {"checked": 18, "equal_to_v3": 18}


def test_rf01_results_are_built_from_the_frozen_rescore():
    p = subprocess.run([sys.executable, "-I", "findings/rf01-reliability-floor/make_results.py", "--check"], cwd=ROOT,
                       capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stdout + p.stderr
    r = json.loads((ROOT / "findings/rf01-reliability-floor/results.json").read_text(encoding="utf-8"))
    assert r["part1"]["source"]["summary_sha256"].startswith("7296b36d")      # frozen 26 Dec 2026 (job-trials #80)
    assert r["verdict"] is None


def test_the_note_and_table_appear_only_where_the_erratum_names(bsp):
    pages = bsp.load("pages.yaml")
    named = set(pages["errata"][0]["trials"])
    for slug in pages["trials"]:
        f = ROOT / "findings" / slug / "index.html"
        if not f.is_file():
            continue
        text = f.read_text(encoding="utf-8")
        # the study the erratum comes from links to it from its own text; every other page only through the note
        assert ("/errata/#erratum-1" in text) == (slug in named or slug == "rf01-reliability-floor"), slug
        assert ('class="mq-tcap"' in text) == (slug == "jt02-riyadh-stage2"), slug
    for path in ("calculator/index.html", "en/calculator/index.html", "errata/index.html", "en/errata/index.html"):
        assert 'id="erratum-1"' in (ROOT / path).read_text(encoding="utf-8") or "/errata/#erratum-1" in (
            ROOT / path).read_text(encoding="utf-8"), path


def test_machines_table_reproduces_the_registered_rows():
    """rf-01 part 3 registered its rows from published data; results.json must give the same counts, recomputed."""
    import yaml
    reg = yaml.safe_load((ROOT / "trials/rf-01-reliability-floor.yaml").read_text(encoding="utf-8"))["part_3_machines"]
    got = {r["case"]: r for r in json.loads((ROOT / "findings/rf01-reliability-floor/results.json")
                                            .read_text(encoding="utf-8"))["part3"]["rows"]}
    assert [t["case"] for t in reg["table"]] == list(got)
    for t in reg["table"]:
        r = got[t["case"]]
        n, of = (int(x) for x in re.match(r"(\d+) of (\d+)", t["identical_text"]).groups())
        assert (r["identical_text"], r["pairs"]) == (n, of), t["case"]
        if t["same_outcome"].startswith("N/A"):
            assert r["same_outcome"] is None
        else:
            n, of = (int(x) for x in re.match(r"(\d+) of (\d+)", t["same_outcome"]).groups())
            assert (r["same_outcome_v2"], r["pairs"]) == (n, of), t["case"]   # registered from the published v2


def test_runtime_builds_are_those_on_record():
    sys.path.insert(0, str(ROOT / "findings/rf01-reliability-floor"))
    import make_results
    runtime = (ROOT / "trials/jt-02-riyadh-clinic.yaml").read_text(encoding="utf-8")
    mac = (ROOT / "results/jt02_mac/provenance.txt").read_text(encoding="utf-8")
    for key, build in make_results.BUILD.items():
        assert f"llama.cpp {build}" in runtime and f"llama.cpp {build}" in mac, key
