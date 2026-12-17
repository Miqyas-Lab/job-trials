"""job-trials site tests: run `python3 -m pytest tests` from the repository root before a site PR is handed over.

The generated files must be what their scripts write; the cost calculator (CSO-ADR-007) must stay hidden from search
until the Founder approves its texts, and its arithmetic in the browser must match a computation done here by hand.
"""
import html
import json
import math
import posixpath
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://miqyaslab.com"
CALC = ["/calculator/", "/en/calculator/"]


def run(*args):
    return subprocess.run([sys.executable, "-I", *args], cwd=ROOT, capture_output=True, text=True, timeout=300)


@pytest.mark.parametrize("script", ["scripts/build_calc_data.py", "scripts/build_site_data.py", "scripts/build_site_pages.py"])
def test_generated_files_are_what_their_script_writes(script):
    r = run(script, "--check")
    assert r.returncode == 0, r.stdout + r.stderr


def page(path):
    return (ROOT / path.strip("/") / "index.html").read_text(encoding="utf-8")


def not_launched():
    import importlib.util
    spec = importlib.util.spec_from_file_location("bsp", ROOT / "scripts/build_site_pages.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.NOT_LAUNCHED


def test_a_page_is_in_search_only_once_launched():
    """A page in NOT_LAUNCHED is hidden (robots, noindex, no sitemap); the calculator, launched 17 Dec, is not."""
    robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
    sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
    hidden = not_launched()
    groups = [g for g in robots.split("\n\n") if "User-agent:" in g]
    assert groups
    for p in set(hidden) | set(CALC):
        if p in hidden:
            assert all(f"Disallow: {p}" in g for g in groups) and SITE + p not in sitemap, p
            assert '<meta name="robots" content="noindex">' in page(p), p
        else:
            assert f"Disallow: {p}" not in robots and f"<loc>{SITE}{p}</loc>" in sitemap, p
            assert 'name="robots"' not in page(p), p


def test_the_two_calculator_pages_point_at_each_other():
    for here, other in (CALC, CALC[::-1]):
        text = page(here)
        alt = dict(re.findall(r'<link rel="alternate" hreflang="([a-z-]+)" href="([^"]+)"', text))
        assert alt == {"ar": SITE + CALC[0], "en": SITE + CALC[1], "x-default": SITE + CALC[0]}, here
        assert re.search(rf'<a class="mq-lang" href="{re.escape(other)}"', text), here


def test_every_internal_link_resolves():
    broken = []
    for f in ROOT.glob("**/*.html"):
        rel = "/" + str(f.relative_to(ROOT))
        if any(x in rel for x in ("/results/", "/runs/", "/corpus/", "/node_modules/")):
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if 'http-equiv="refresh"' in text:
            target = re.search(r'url=([^"]+)"', text).group(1)
            if not (ROOT / target.strip("/") / "index.html").is_file():
                broken.append((rel, target))
            continue
        here = posixpath.dirname(rel) + "/"
        for v in re.findall(r'(?:href|src)="([^"]*)"', text):
            v = html.unescape(v)
            if v.startswith(SITE):
                v = v[len(SITE):] or "/"
            if re.match(r"^[a-z]+:|^#|^//", v):
                continue
            p = unquote(re.split(r"[?#]", v)[0])
            if not p:
                continue
            if not p.startswith("/"):
                p = posixpath.normpath(posixpath.join(here, p)) + ("/" if p.endswith("/") else "")
            q = ROOT / p.lstrip("/")
            if not ((q / "index.html").is_file() if p.endswith("/") else (q.is_file() or (q / "index.html").is_file())):
                broken.append((rel, v))
    assert not broken, broken[:10]


# ---- the calculator's arithmetic, done here by hand and in the browser's own code (node)

DATA = json.loads((ROOT / "data/calculator.json").read_text(encoding="utf-8"))
OWNED = {"price": 2000, "months": 36, "watts": 30, "kwh": 0.10, "maintHours": 2, "maintRate": 20}   # example inputs


def by_key(items, key):
    return next(x for x in items if x["key"] == key)


def hand(conv):
    """The page's numbers for `conv` conversations a month, worked out from the data file without calc-math.js."""
    h, rate = DATA["local"]["hours_per_month"], DATA["local"]["rental"]["usd_per_hour"]
    out = {}
    for a in DATA["api"]:
        monthly = a["mean"]["cost_usd"] * conv                      # the mean billed cost of a jt-02 conversation
        out[f"api:{a['key']}"] = {"monthly": monthly, "perCompleted": monthly / (conv * a["success_pct"] / 100)}
    for m in DATA["local"]["models"]:
        g = m["machines"]["rtx4090"]
        n = max(1, math.ceil(conv / (g["conversations_per_hour"] * h)))
        out[f"rent:{m['key']}"] = {"machines": n, "alwaysOn": n * rate * h, "floor": rate * conv * g["active_s_mean"] / 3600}
        for mk, mc in m["machines"].items():
            if mc["status"] != "measured":
                out[f"own:{mk}:{m['key']}"] = {"status": "not_measured"}
                continue
            n = max(1, math.ceil(conv / (mc["conversations_per_hour"] * h)))
            monthly = n * (OWNED["price"] / OWNED["months"] + OWNED["watts"] / 1000 * h * OWNED["kwh"]) + OWNED["maintHours"] * OWNED["maintRate"]
            out[f"own:{mk}:{m['key']}"] = {"machines": n, "monthly": monthly}
    return out


JS = r"""
const fs = require("fs"), vm = require("vm"), ctx = {self: {}};       // loaded the way the browser loads it
vm.createContext(ctx); vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const C = ctx.self.MQCalc, d = JSON.parse(fs.readFileSync(0, "utf8"));
const D = d.data, conv = d.conv, h = D.local.hours_per_month, rate = D.local.rental.usd_per_hour, out = {};
for (const a of D.api) out["api:" + a.key] = C.api(a, conv);
for (const m of D.local.models) {
  out["rent:" + m.key] = C.rental(m, conv, rate, h);
  for (const [mk, mc] of Object.entries(m.machines))
    out["own:" + mk + ":" + m.key] = mc.status === "measured" ? C.owned(m, conv, mc.conversations_per_hour, d.owned, h) : {status: "not_measured"};
}
process.stdout.write(JSON.stringify(out));
"""


@pytest.mark.parametrize("conv", [3000, 2_000_000])
def test_the_browser_arithmetic_matches_the_hand_computation(conv):
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    r = subprocess.run([node, "-e", JS, str(ROOT / "assets/pages/calc-math.js")],
                       input=json.dumps({"data": DATA, "conv": conv, "owned": OWNED}), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    got, want = json.loads(r.stdout), hand(conv)
    assert set(got) == set(want)
    for k, w in want.items():
        for field, v in w.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                assert got[k][field] == pytest.approx(v, rel=1e-6), (k, field)
            else:
                assert got[k].get(field) == v, (k, field)


def test_the_mac_cannot_run_a_model_that_did_not_fit():
    fanar = by_key(DATA["local"]["models"], "fanar-2-27b")
    assert fanar["machines"]["mac_m4_32gb"]["status"] == "does_not_fit"
    assert "لا يتّسع في ذاكرة 32 غيغابايت" in page("/calculator/") and "Does not fit in 32 GB" in page("/en/calculator/")
