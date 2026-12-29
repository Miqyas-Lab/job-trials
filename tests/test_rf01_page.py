"""rf-01's findings page is built from the results and says only what they hold."""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "findings/rf01-reliability-floor"


def test_results_are_current_and_part_2_rebuilds():
    for cmd in ([str(HERE / "make_results.py"), "--check"], ["scripts/rf01_part2.py", "--check"]):
        r = subprocess.run([sys.executable, *cmd], cwd=ROOT, capture_output=True, text=True,
                           env={"PATH": "/usr/bin:/bin", "MIQYAS_CLINIC": "riyadh"})
        assert r.returncode == 0, r.stdout + r.stderr


def test_the_page_is_what_its_script_writes():
    spec = importlib.util.spec_from_file_location("rf01_page", HERE / "make_page.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    page = (HERE / "index.html").read_text(encoding="utf-8")
    assert (HERE / "page_en.md").read_text(encoding="utf-8") == m.english()
    body = lambda t: re.search(r'<section class="mq-wrap mq-trial-body">.*?</section>', t, re.S).group(0)
    words = lambda t: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", body(t)))
    assert words(page) == words(m.arabic())


def test_every_flag_has_one_hand_mark():
    r = json.loads((HERE / "results.json").read_text(encoding="utf-8"))["part2"]
    assert r["review"]["flags"] == sum(p["flags"]["all"] for p in r["parts"])
    assert all(0 <= p["flags"]["confirmed"] <= p["flags"]["all"] for p in r["parts"])


def test_no_verdict_word_on_either_page():
    for path in ("findings/rf01-reliability-floor/index.html", "en/findings/rf01-reliability-floor/index.html"):
        text = (ROOT / path).read_text(encoding="utf-8")
        for word in ("يُنشر", "بإشراف بشري", "Deploy", "Supervised"):
            assert word not in text, (path, word)


def test_one_publication_date_for_the_erratum_the_study_and_the_standard():
    """While Erratum #1 is a draft the site only builds with MQ_DRAFT=1. Once it has a date, rf-01 and Standard v1.4 carry it."""
    import yaml
    published = yaml.safe_load((ROOT / "site/pages.yaml").read_text(encoding="utf-8"))["errata"][0]["published"]
    docs = [(ROOT / p).read_text(encoding="utf-8") for p in ("docs/job_trial_standard.md", "docs/job_trial_standard_ar.md")]
    if published is None:
        assert all("{{GATE3_DATE}}" in d for d in docs)
        return
    trials = yaml.safe_load((ROOT / "site/index.yaml").read_text(encoding="utf-8"))["trials"]
    assert next(t for t in trials if t["slug"] == "rf01-reliability-floor")["date"] == str(published)
    assert not any("{{GATE3_DATE}}" in d for d in docs)
