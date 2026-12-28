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


# ---------------------------------------------------------------- CSO-ADR-006 hotfix (17 Dec): discoverability

def indexable():
    """Every page a search engine may index: index.html files that are neither redirects nor noindex."""
    out = {}
    for f in ROOT.rglob("index.html"):
        rel = f.relative_to(ROOT)
        if rel.parts[0] in (".git", "node_modules", "assets"):
            continue
        s = f.read_text(encoding="utf-8")
        if 'http-equiv="refresh"' in s or 'name="robots" content="noindex"' in s:
            continue
        out["/" if rel.parent == Path(".") else f"/{rel.parent.as_posix()}/"] = s
    return out


def test_every_page_has_a_preview_image_that_exists():
    import struct
    pages = indexable()
    assert len(pages) >= 39
    for path, s in pages.items():
        m = re.search(r'<meta property="og:image" content="https://miqyaslab\.com(/[^"]+)"', s)
        assert m, f"{path}: no og:image"
        img = ROOT / m.group(1).lstrip("/")
        assert img.is_file(), f"{path}: {m.group(1)} missing"
        w, h = struct.unpack(">II", img.read_bytes()[16:24])
        assert f'og:image:width" content="{w}"' in s and f'og:image:height" content="{h}"' in s, path
        assert s.count('name="twitter:card" content="summary_large_image"') == 1, path
    w, h = struct.unpack(">II", (ROOT / "assets/og/miqyas-lab-1200x630.png").read_bytes()[16:24])
    assert (w, h) == (1200, 630)


def test_every_hreflang_points_at_a_page_that_points_back():
    pages = indexable()
    for path, s in pages.items():
        alts = dict(re.findall(r'<link rel="alternate" hreflang="(ar|en|x-default)" href="https://miqyaslab\.com([^"]+)"', s))
        if not alts:
            continue
        assert set(alts) == {"ar", "en", "x-default"} and alts["x-default"] == alts["ar"], path
        assert path in (alts["ar"], alts["en"]), path
        other = alts["en"] if path == alts["ar"] else alts["ar"]
        assert other in pages, f"{path}: hreflang points at {other}, which is not a page"
        assert f'hreflang="{"ar" if other == alts["ar"] else "en"}" href="{SITE}{other}"' in pages[other], other
        assert f'href="{SITE}{path}"' in pages[other], f"{other} does not point back at {path}"


def test_the_arabic_standard_page_is_the_standard_and_the_first_measurements_are_at_bench():
    s, b = page("/standard/"), page("/bench/")
    h1 = re.sub(r"<[^>]+>", "", re.search(r"<h1[^>]*>(.*?)</h1>", s, re.S).group(1))
    assert "مختبر مقياس" in h1 and "معيار تجارب العمل" in h1
    assert "المتطلبات العشرة" in s and 'hreflang="en" href="https://miqyaslab.com/en/standard/"' in s
    assert "سلّم التكميم" not in s and "سلّم التكميم" in b
    assert "مختبر مقياس" in re.search(r"<h1[^>]*>(.*?)</h1>", b, re.S).group(1)
    assert 'url=/bench/' in (ROOT / "المعيار" / "index.html").read_text(encoding="utf-8")


def test_the_404_page_leads_back_and_stays_out_of_search():
    s = (ROOT / "404.html").read_text(encoding="utf-8")
    assert 'name="robots" content="noindex"' in s and 'rel="canonical"' not in s
    assert 'href="/benchmarks/"' in s and 'href="/en/benchmarks/"' in s
    assert 'class="mq-wrap mq-prose"' in s   # links in the site's Nile blue (A186), not the browser's default
    assert "404" not in (ROOT / "sitemap.xml").read_text(encoding="utf-8")


def test_every_sitemap_entry_has_the_date_its_page_last_changed():
    from datetime import date, datetime
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo("Asia/Dubai")).date()
    sm = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
    store = json.loads((ROOT / "site/lastmod.json").read_text(encoding="utf-8"))
    urls = re.findall(r"<url><loc>https://miqyaslab\.com([^<]+)</loc>(?:<lastmod>([^<]+)</lastmod>)?", sm)
    assert urls and set(p for p, _ in urls) == set(store) == set(indexable())
    for p, d in urls:
        assert d and d == store[p]["date"] and date.fromisoformat(d) <= today, p


CORE = ["/", "/en/", "/benchmarks/", "/en/benchmarks/", "/calculator/", "/en/calculator/",
        "/findings/jt02-riyadh-stage1/", "/en/findings/jt02-riyadh-stage1/", "/findings/jt02-riyadh-stage2/",
        "/en/findings/jt02-riyadh-stage2/", "/findings/qt06-qwen3-8b/", "/en/findings/qt06-qwen3-8b/",
        "/standard/", "/en/standard/", "/independence/", "/en/independence/"]


@pytest.mark.parametrize("path", CORE)
def test_core_titles_and_descriptions_fit_in_search_results(path):
    s = page(path)
    title = html.unescape(re.search(r"<title>(.*?)</title>", s, re.S).group(1))
    desc = html.unescape(re.search(r'<meta name="description" content="([^"]*)"', s).group(1))
    assert len(title) <= 65, (len(title), title)
    assert len(desc) <= 160, (len(desc), desc)


def test_the_organisation_names_its_own_profiles():
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page("/"), re.S).group(1))
    org = next(x for x in ld.get("@graph", [ld]) if x.get("@type") == "ResearchOrganization")
    assert "https://doi.org/10.5281/zenodo.25299281" in org["sameAs"]
    assert "https://www.linkedin.com/company/miqyas-lab" in org["sameAs"]
    assert not any("linkedin.com/in/" in u for u in org["sameAs"])   # a person's profile would name the founder


def test_the_newest_trial_leads_the_lists_and_the_home_page():
    """qt-07 (22 Dec) was published third in the trials list and missing from the home page's latest trials, because
    the home page picks its rows by slug and the list keeps site/index.yaml's order."""
    import yaml
    trials = yaml.safe_load((ROOT / "site/index.yaml").read_text(encoding="utf-8"))["trials"]
    dates = [t["date"] for t in trials]
    assert dates == sorted(dates, reverse=True), "site/index.yaml trials are not newest first"
    newest = trials[0]["slug"]
    for page in ("index.html", "en/index.html"):
        text = (ROOT / page).read_text(encoding="utf-8")
        table = text.split('class="mq-tbl"', 1)[1].split("</table>", 1)[0]
        first = re.search(r'href="(?:/en)?/findings/([^/"]+)/"', table).group(1)
        assert first == newest, f"{page}: the latest-trials table starts with {first}, not {newest}"


def test_cookie_free_analytics_goes_on_every_page_with_a_csp_and_comes_off_cleanly():
    """CSO-ADR-012: Cloudflare Web Analytics on every page that has a Content-Security-Policy, with its two hosts added
    to script-src and connect-src; idempotent, and an empty token (site/analytics.yaml) leaves no trace."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("bsp", ROOT / "scripts/build_site_pages.py")
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    pages = [p for p in b.targets() if p.suffix == ".html" and 'http-equiv="refresh"' not in p.read_text(encoding="utf-8")]
    assert len(pages) >= 42 and ROOT / "findings/qt07-waraqa-fp16-int8/index.html" in pages     # qt-07 has no CSP
    tok = "0123456789abcdef0123456789abcdef"
    for p in pages:
        before = b.with_analytics(p.read_text(encoding="utf-8"), "")      # the page without the counter
        assert "cloudflareinsights" not in before, p
        on = b.with_analytics(before, tok)
        m = re.search(r'Content-Security-Policy" content="([^"]*)"', on)
        if m:
            script = re.search(r"script-src ([^;]*)", m.group(1)).group(1).split()
            connect = re.search(r"connect-src ([^;]*)", m.group(1)).group(1).split()
            assert script.count(b.CF_SCRIPT) == 1 and connect.count(b.CF_CONNECT) == 1, p
        assert on.count("<!-- mq:analytics -->") == 1 and on.index("<!-- mq:analytics -->") < on.index("</head>"), p
        assert f'"token": "{tok}"' in on
        assert b.with_analytics(on, tok) == on, p                       # idempotent
        assert b.with_analytics(on, "") == before, p                    # removed without a trace
    tz = (ROOT / "tokenizer/index.html").read_text(encoding="utf-8")
    assert "https://huggingface.co" in b.with_analytics(tz, tok)        # a page's own CSP entries stay
    live = b.analytics_token()                                         # the committed token is on every such page
    assert live and all(f'"token": "{live}"' in p.read_text(encoding="utf-8") for p in pages)


def test_analytics_token_is_checked(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("bsp2", ROOT / "scripts/build_site_pages.py")
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    (tmp_path / "site").mkdir()
    monkeypatch.setattr(b, "ROOT", tmp_path)
    (tmp_path / "site/analytics.yaml").write_text('provider: cloudflare\ntoken: "<script>"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="not a Cloudflare"):
        b.analytics_token()
    (tmp_path / "site/analytics.yaml").write_text('provider: cloudflare\ntoken: "0123456789abcdef0123456789abcdef"\n',
                                                  encoding="utf-8")
    assert b.analytics_token() == "0123456789abcdef0123456789abcdef"


def test_no_country_line_about_the_lab():
    """CSO-ADR-011 and the Founder (26 Dec): no "United Arab Emirates" line about the lab on the site, its JSON-LD or the
    dataset cards until incorporation. The non-affiliation sentence is otherwise unchanged: Miqyas Al Dhad and the Saudi
    clothing-sizing company, as verified on 16 Dec (A182)."""
    import yaml
    na = yaml.safe_load((ROOT / "site/pages.yaml").read_text(encoding="utf-8"))["non_affiliation"]
    assert "miqyasaldhad.com" in na["ar"] and "لقياس مقاسات الملابس" in na["ar"]
    assert "miqyasaldhad.com" in na["en"] and "clothing-sizing" in na["en"]
    checked = 0
    for p in list(ROOT.glob("**/*.html")) + [ROOT / "llms.txt", ROOT / "README.md", ROOT / "docs/huggingface/jt02_dataset_card.md",
                                             ROOT / "hf/quick-trials/README.md"]:
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith(("results/", "runs/", "corpus/", "bench/", "methodology/")):
            continue                                  # trial content (an exam question about the UAE) is not a lab line
        text = p.read_text(encoding="utf-8")
        for bad in ("United Arab Emirates", "مستقل في الإمارات", "الإمارات العربية المتحدة، ولا صلة", "addressCountry"):
            assert bad not in text, f"{rel}: {bad}"
        checked += 1
    assert checked > 50


# ---------------------------------------------------------------- CSO-ADR-014: the redesign keeps what search and AI read

def without_scripts(s: str) -> str:
    """The page's words as a reader without JavaScript gets them."""
    s = re.sub(r"<(script|style|template|noscript)\b.*?</\1>", " ", s[s.index("<body"):], flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def structured(s: str) -> list:
    out = []
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', s, re.S):
        d = json.loads(block)
        out += d.get("@graph", [d])
    return out


# What the home pages carried before the redesign (commit 92501fb), read from the pages themselves.
BEFORE = json.loads((ROOT / "tests" / "home_before_adr014.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", ["/", "/en/"])
def test_the_new_home_page_keeps_what_the_old_one_gave_search(path):
    s, old = page(path), BEFORE[path]
    links = {html.unescape(u) for u in re.findall(r'href="([^"]+)"', s[s.index("<body"):])}
    assert not set(old["links"]) - links
    assert re.search(r"<title>(.*?)</title>", s, re.S).group(1) == old["title"]
    for tag in old["address_tags"]:                      # canonical and hreflang, word for word
        assert tag in s, tag
    words = without_scripts(s)
    for w in old["must_say"]:
        assert w in words, w
    assert len(words.split()) > old["words"]
    assert len(re.findall(r"<h1\b", s)) == 1 and s.count("<table") == 1
    h1 = " ".join(re.sub(r"<[^>]+>", " ", re.search(r"<h1[^>]*>(.*?)</h1>", s, re.S).group(1)).split())
    assert "مختبر مقياس" in h1 and "Miqyas Lab" in h1
    levels = [int(x) for x in re.findall(r"<h([1-6])\b", s)]
    assert all(b - a <= 1 for a, b in zip(levels, levels[1:])), levels
    assert not re.search(r"<img(?![^>]*\balt=)", s)
    assert not re.search(r"\son[a-z]+=", s[s.index("<body"):]) and "@@" not in s and "{{" not in s


@pytest.mark.parametrize("path,lang", [("/", "ar"), ("/en/", "en")])
def test_one_description_of_the_lab_everywhere(path, lang):
    import yaml
    lab = yaml.safe_load((ROOT / "site/pages.yaml").read_text(encoding="utf-8"))["lab"]
    s = page(path)
    assert html.escape(lab["description"][lang]) in re.search(r'<meta name="description" content="([^"]*)"', s).group(1).replace("&#x27;", "'")
    assert lab["line"][lang] in without_scripts(s)
    org = next(x for x in structured(s) if x["@type"] == "ResearchOrganization")
    assert org["description"] == lab["description"]["en"]
    assert lab["description"]["en"] in (ROOT / "llms.txt").read_text(encoding="utf-8")
    readme, og = (ROOT / "README.md").read_text(encoding="utf-8"), (ROOT / "scripts/build_og_image.py").read_text(encoding="utf-8")
    assert lab["line"][lang].rstrip(".") in readme and lab["line"][lang] in og


def test_every_trial_page_says_where_it_sits():
    n = 0
    for path, s in indexable().items():
        m = re.match(r"^(/en)?/findings/[^/]+/$", path)
        if not m:
            continue
        trail = [x for x in structured(s) if x["@type"] == "BreadcrumbList"]
        assert len(trail) == 1, path
        items = trail[0]["itemListElement"]
        pre = m.group(1) or ""
        assert [i["item"] for i in items] == [SITE + pre + "/", SITE + pre + "/benchmarks/", SITE + path], path
        assert [i["position"] for i in items] == [1, 2, 3] and all(i["name"] for i in items), path
        n += 1
    assert n >= 16


def test_the_glossary_reads_without_scripts():
    terms = json.loads((ROOT / "data/glossary.json").read_text(encoding="utf-8"))["terms"]
    s = page("/glossary/")
    words = without_scripts(s).replace(" ", "")
    listed = next(x for x in structured(s) if x["@type"] == "DefinedTermSet")["hasDefinedTerm"]
    assert len(listed) == len(terms)
    for t in terms:
        for k in ("ar", "en", "plain", "analogy", "why"):
            assert "".join(t[k].split()) in words, (t["id"], k)
        assert f'id="term-{t["id"]}"' in s


def test_no_arabic_setup_labels_in_the_english_tables():
    for path in ("/en/", "/en/benchmarks/"):
        table = page(path).split('class="mq-tbl"', 1)[1].split("</table>", 1)[0]
        assert not re.search(r"<bdi>[^<]*[؀-ۿ]", table), path


def test_every_page_has_the_one_design():
    """28 Dec 2026: the same header, footer and blue opening on every page, none left in an older look."""
    for path, s in {**indexable(), "/404.html": (ROOT / "404.html").read_text(encoding="utf-8")}.items():
        assert s.count('class="mq-header"') == 1 and s.count('class="mq-footer"') == 1, path
        assert "miqyas-lockup-on-dark.svg" in s.split("<!-- mq:footer -->", 1)[1], path
        if path in ("/", "/en/"):
            continue                                                 # the home pages open with their own blue section
        older = 'href="/assets/plain.css"' in s                      # its stylesheet colours the page's own opening
        assert older != ('<div class="mq-hero">' in s), path
        if not older:
            hero = s.split('<div class="mq-hero">', 1)[1].split("</div>\n<!-- mq:answer", 1)[0]
            assert "<h1" in hero, path
