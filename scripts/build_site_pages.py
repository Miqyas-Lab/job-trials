#!/usr/bin/env python3
"""The site's pages (site revamp 26 Nov 2026; CSO-ADR-006, 16 Dec 2026): writes the generated pages in Arabic and
English, frames every other page with the shared header and footer, adds to each findings page what CSO-ADR-006 asks
for, and writes the crawl files.

    python3 scripts/build_site_pages.py           writes everything
    python3 scripts/build_site_pages.py --check   fails if any file differs from what this script writes

Run it after any findings page is built or changed (Najm's results pipeline writes the page; this script then adds the
breadcrumb, metadata bar, answer table, structured data and citation footer).

- Generated pages: home, benchmarks, failure atlas, tools, independence, about and contact (Arabic at /<name>/, English
  at /en/<name>/), the English standard (from docs/job_trial_standard.md) and the English findings mirrors listed in
  site/pages.yaml (/en/findings/<slug>/).
- Framed pages keep their content; the header goes right after <body> and the footer right before </body>, between
  <!-- mq:header --> / <!-- mq:footer --> markers. Findings pages also get assets/findings.css (<!-- mq:skin -->).
  site/frame.json holds the same header, footer and skin for Najm's page renderer, so a new findings page arrives framed.
- framed() only frames. enrich() then adds, between its own markers, the head block (title, description, canonical,
  hreflang, JSON-LD), the metadata bar, the three-sentence summary and table, and the citation footer, and points
  every link at the Latin addresses. A second run changes nothing.
- The old Arabic addresses (and bench/, calc/, tool/, المسرد/) are redirect pages to the Latin ones.
- sitemap.xml, robots.txt and llms.txt are written from the same lists.
Every number on a generated page is read from a results.json (site/pages.yaml holds the paths), never typed.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import posixpath
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://miqyaslab.com"
EMAIL = "hello@miqyaslab.com"
GITHUB = "https://github.com/Miqyas-Lab/job-trials"
HF = "https://huggingface.co/Miqyas-Lab"
X = "https://x.com/miqyaslab"
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'none'")
CF_SCRIPT = "https://static.cloudflareinsights.com/beacon.min.js"   # Cloudflare Web Analytics, manual beacon
CF_CONNECT = "https://cloudflareinsights.com"                         # (its FAQ: these two CSP entries)
NAME = {"ar": "مختبر مقياس", "en": "Miqyas Lab"}
ORG_ID = SITE + "/#org"
esc = html.escape

# Old addresses and where they now live (A183). Longest prefix wins.
MOVES = {
    "/المعيار/مساهمون/": "/standard/contributors/",
    "/standard/مساهمون/": "/standard/contributors/",
    "/المعيار/": "/bench/",        # the old Arabic address held the first measurements, now at /bench/
    "/المنهجية/": "/methodology/",
    "/المعجم/": "/glossary/",
    "/المسرد/": "/glossary/",
    "/الأداة/": "/tokenizer/",
    "/الحاسبة/": "/calculator/",
    "/التجارب/": "/benchmarks/",
    "/الاستقلالية/": "/independence/",
    "/تواصل/": "/contact/",
    "/calc/": "/calculator/",
    "/tool/": "/tokenizer/",
}
REDIRECTS = ["المعيار", "المعيار/مساهمون", "المنهجية", "المعجم", "المسرد", "الأداة", "الحاسبة", "التجارب",
             "الاستقلالية", "تواصل", "calc", "tool"]
# Pages that keep their own content, at their Latin address (Arabic only), with a title and description each.
FRAMED = {
    "bench": ("القياسات الأولى: التكميم وجودة العربية والسرعة · مختبر مقياس",
              "أولى قياسات مختبر مقياس (أغسطس وسبتمبر 2026): أثر التكميم ودرجة الحرارة على جودة العربية، والسرعة عبر الأجهزة، ورتبة التقييم.",
              None),
    "standard/contributors": ("المساهمون في المعيار · مختبر مقياس",
                              "كل من ساهم بطلب تقييم أو تشغيلة قياس منشورة في مختبر مقياس.", None),
    "methodology": ("المنهجية · مختبر مقياس",
                    "منهجية مختبر مقياس في التقييم: أحجام العينات، وفترات الثقة، والقيود المعروفة، وكيفية الاستشهاد.", None),
    "glossary": ("المعجم · مختبر مقياس",
                 "معجم مختبر مقياس: عشرة مصطلحات على طريق واحد، من سؤالك إلى إجابة النموذج.", None),
    "tokenizer": ("أداة الرموز · مختبر مقياس",
                  "قسّم نصًا عربيًا عبر عدة مقسّمات رموز، وقارن استهلاك الرموز بالعربية مقابل الإنجليزية.", None),
}
NOT_LAUNCHED: list[str] = []   # a page listed here is out of the sitemap, disallowed in robots.txt and noindex until
                               # the Founder approves it; the calculator was launched 17 Dec 2026 (CSO-ADR-007)
OG_DEFAULT = ("/assets/og/miqyas-lab-1200x630.png", 1200, 630)   # drawn by scripts/build_og_image.py
CRAWLERS = ["Googlebot", "Bingbot", "OAI-SearchBot", "ChatGPT-User", "GPTBot", "ClaudeBot", "PerplexityBot",
            "Google-Extended"]


# ---------------------------------------------------------------- data

def load(name: str) -> dict:
    return yaml.safe_load((ROOT / "site" / name).read_text(encoding="utf-8"))


_cache: dict = {}


def results(src: str) -> dict:
    """A trial's results.json by slug, or any JSON file in the repository written as @path."""
    if src not in _cache:
        f = ROOT / src[1:] if src.startswith("@") else ROOT / "findings" / src / "results.json"
        _cache[src] = json.loads(f.read_text(encoding="utf-8"))
    return _cache[src]


def _step(cur, part, ref):
    m = re.fullmatch(r"([^\[]+)(?:\[([^\]]+)\])?", part)
    name, pick = m.groups()
    cur = cur[name]
    if pick is None:
        return [cur]
    if pick == "*":
        return list(cur.values()) if isinstance(cur, dict) else list(cur)
    if pick.isdigit():
        return [cur[int(pick)]]
    want = dict(kv.split("=", 1) for kv in pick.split(","))
    hits = [x for x in cur if all(str(x.get(k)) == v for k, v in want.items())]
    if len(hits) != 1:
        raise KeyError(f"{ref}: {len(hits)} items with {pick}")
    return hits


def get_all(ref: str) -> list:
    """slug:path, where a path is dot-separated names; name[k=v,k2=v2] picks the one list item with those fields,
    name[n] the n-th, name[*] every item; a name of * takes every value of a mapping."""
    src, path = ref.split(":", 1)
    cur = [results(src)]
    for part in re.findall(r"[^.\[\]]+(?:\[[^\]]+\])?", path):
        nxt = []
        for c in cur:
            nxt += list(c.values()) if part == "*" else _step(c, part, ref)
        cur = nxt
    return cur


def get(ref: str):
    """One value: a path (see get_all) that names exactly one value, or min(path) / max(path) / len(path) / sum(path)
    over the values a path names, or sha:slug:Model, the GGUF hash of that model in the trial's model_sha256."""
    m = re.fullmatch(r"(min|max|len|sum)\((.+)\)", ref)
    if m:
        vals = get_all(m.group(2))
        if m.group(1) == "len":
            return len(vals[0]) if len(vals) == 1 and isinstance(vals[0], (list, dict)) else len(vals)
        return {"min": min, "max": max, "sum": sum}[m.group(1)](number(v) for v in vals)
    if ref.startswith("sha:"):
        _, src, model = ref.split(":", 2)
        return sha_for(results(src).get("model_sha256"), model, ref)
    vals = get_all(ref)
    if len(vals) != 1:
        raise KeyError(f"{ref}: {len(vals)} values")
    return vals[0]


def number(x):
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return x
    raise ValueError(f"not a number: {x!r}")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def sha_for(table, model: str, ref: str) -> str:
    """The sha256 of the one GGUF file whose name holds the model's name (Jais 3 7B -> Jais-3-7B-Q4_K_M.gguf)."""
    if isinstance(table, dict):
        pairs = list(table.items())
    elif isinstance(table, list):
        pairs = [(s.split(None, 1)[1], s.split(None, 1)[0]) for s in table if len(s.split(None, 1)) == 2]
    else:
        pairs = []
    hits = [h for f, h in pairs if _norm(model) in _norm(Path(f).name)]
    if len(hits) != 1:
        raise KeyError(f"{ref}: {len(hits)} files for {model}")
    return hits[0]


def fmt(v, kind: str = "pct") -> str:
    if kind == "text":
        return esc(str(v))
    if kind == "ci":
        a, b = (number(x) for x in v)
        return f'<span class="mq-n">{a:.2f}–{b:.2f}</span>'
    v = number(v)
    if kind == "int":
        s = f"{v:,}"
    elif kind == "pct":
        s = (f"{v:.0f}" if float(v).is_integer() else f"{v:.1f}") + "%"
    elif kind == "pct1":
        s = f"{v:.1f}"
    elif kind == "usd":
        s = f"{v:g}"         # the unit is in the column header, as on the page itself ("دولار")
    elif kind == "x":
        s = f"{v:.2f}×"
    else:
        raise ValueError(kind)
    return f'<span class="mq-n">{s}</span>'


def run_checks(t: dict, slug: str):
    """Words that state a count are checked against the data (site/pages.yaml, checks:)."""
    for c in t.get("checks", []):
        if "unique" in c:
            got = len({json.dumps(v, sort_keys=True, ensure_ascii=False) for v in get_all(c["unique"])})
        elif "count_true" in c:
            got = sum(1 for v in get_all(c["count_true"]) if v is True)
        else:
            got = get(c["ref"])
        if got != c["equals"]:
            raise ValueError(f"{slug}: {c} gives {got}")


def summary(t: dict, lang: str) -> str:
    s = t["summary"]
    text = " ".join(s[lang].split())
    vals = {}
    for k, spec in (s.get("values") or {}).items():
        ref, kind = (spec, "pct") if isinstance(spec, str) else (spec["ref"], spec.get("fmt", "pct"))
        vals[k] = fmt(get(ref), kind)
    return text.format(**vals)


# ---------------------------------------------------------------- frame

NAV = [("benchmarks", "التجارب", "Benchmarks"), ("failure-atlas", "أطلس الإخفاقات", "Failure Atlas"),
       ("standard", "المعيار", "Standard"), ("tools", "الأدوات", "Tools"), ("independence", "الاستقلالية", "Independence")]


def header(lang: str = "ar", alt: str | None = None) -> str:
    pre = "" if lang == "ar" else "/en"
    alt = alt or ("/en/" if lang == "ar" else "/")
    links = "\n".join(f'        <a href="{pre}/{p}/">{ar if lang == "ar" else en}</a>' for p, ar, en in NAV)
    lang_link = (f'<a class="mq-lang" href="{alt}" hreflang="en" lang="en">English</a>' if lang == "ar" else
                 f'<a class="mq-lang" href="{alt}" hreflang="ar" lang="ar">العربية</a>')
    sections, menu, home = ("الأقسام", "القائمة", "مختبر مقياس: الصفحة الرئيسية") if lang == "ar" else (
        "Sections", "Menu", "Miqyas Lab: home")
    return f"""<!-- mq:header -->
<link rel="stylesheet" href="/assets/site.css">
<header class="mq-header">
  <div class="mq-bar">
    <nav class="mq-nav" aria-label="{sections}">
      <button type="button" class="mq-menu-btn" aria-label="{menu}" aria-expanded="false"><img src="/assets/brand/miqyas-favicon.svg" alt=""></button>
      <div class="mq-menu">
{links}
      </div>
    </nav>
    <div class="mq-brand">
      <a href="{pre}/" aria-label="{home}"><img src="/assets/brand/miqyas-lockup-on-light.svg" alt="مختبر مقياس · Miqyas Lab"></a>
      <span class="mq-sep"></span>
      {lang_link}
      <a class="mq-ext" href="{GITHUB}">GitHub</a>
      <a class="mq-ext" href="{HF}">Hugging Face</a>
    </div>
  </div>
</header>
<!-- /mq:header -->"""


def footer(lang: str = "ar") -> str:
    pre = "" if lang == "ar" else "/en"
    about, method, contact = ("عن المختبر", "المنهجية", "تواصل") if lang == "ar" else ("About", "Methodology", "Contact")
    method_href = "/methodology/"
    return f"""<!-- mq:footer -->
<footer class="mq-footer">
  <div class="mq-bar" data-nosnippet>
    <span class="mq-foot-brand"><img src="/assets/brand/miqyas-lockup-on-dark.svg" alt="{NAME[lang]}" width="170" height="48"><a class="mq-n" href="mailto:{EMAIL}">{EMAIL}</a></span>
    <span><a href="{pre}/about/">{about}</a><a href="{method_href}">{method}</a><a href="{pre}/contact/">{contact}</a><a href="{GITHUB}">GitHub</a><a href="{HF}">Hugging Face</a><a href="{X}">X @miqyaslab</a></span>
  </div>
</footer>
<script src="/assets/site.js" defer></script>
<!-- /mq:footer -->"""


HEADER = header()
FOOTER = footer()
SKIN = """<!-- mq:skin -->
<link rel="stylesheet" href="/assets/findings.css">
<!-- /mq:skin -->"""
SKIN_PLAIN = SKIN.replace("findings.css", "plain.css")   # bench, methodology, contributors, glossary, tokenizer


def analytics_token() -> str:
    f = ROOT / "site" / "analytics.yaml"
    conf = yaml.safe_load(f.read_text(encoding="utf-8")) if f.is_file() else {}
    tok = str((conf or {}).get("token") or "").strip()
    if tok and not re.fullmatch(r"[A-Za-z0-9]{16,64}", tok):
        raise ValueError("site/analytics.yaml: the token is not a Cloudflare Web Analytics site token")
    if tok and (conf or {}).get("provider") != "cloudflare":
        raise ValueError("site/analytics.yaml: only provider cloudflare is wired")
    return tok


def with_analytics(text: str, token: str) -> str:
    """The cookie-free counter on every page a reader sees (not the old-address redirects): the beacon before </head>
    and, where the page has a Content-Security-Policy, its two hosts in script-src and connect-src. Idempotent; an
    empty token removes both."""
    text = re.sub(r"\n?<!-- mq:analytics -->.*?<!-- /mq:analytics -->", "", text, flags=re.S)
    if 'http-equiv="refresh"' in text or "</head>" not in text:
        return text
    m = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)"', text)
    if m:
        csp = m.group(1).replace(" " + CF_SCRIPT, "").replace(" " + CF_CONNECT, "")
        if token:
            for d, host in (("script-src", CF_SCRIPT), ("connect-src", CF_CONNECT)):
                if re.search(rf"(^|; ){d} ", csp):
                    csp = re.sub(rf"((?:^|; ){d} [^;]*)", lambda x: x.group(1) + " " + host, csp, count=1)
                else:
                    csp += f"; {d} 'self' {host}"
        text = text[:m.start(1)] + csp + text[m.end(1):]
    if token:
        i = text.find("</head>")
        if i < 0:
            raise ValueError("missing </head>")
        beacon = (f'<!-- mq:analytics --><script type="module" src="{CF_SCRIPT}" '
                  f"data-cf-beacon='{{\"token\": \"{token}\"}}'></script><!-- /mq:analytics -->")
        text = text[:i] + beacon + "\n" + text[i:]
    return text


def framed(text: str, skin: str = "", lang: str = "ar") -> str:
    """The shared header and footer (and the skin, for pages written outside this script); nothing else changes."""
    text = re.sub(r"\n?<!-- mq:skin -->.*?<!-- /mq:skin -->", "", text, flags=re.S)
    if skin:
        i = text.find("</head>")
        if i < 0:
            raise ValueError("missing </head> or </body>")
        text = text[:i] + skin + "\n" + text[i:]
    text = re.sub(r"\n?<!-- mq:header -->.*?<!-- /mq:header -->", "", text, flags=re.S)
    text = re.sub(r"\n?<!-- mq:footer -->.*?<!-- /mq:footer -->", "", text, flags=re.S)
    text = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + "\n" + header(lang), text, count=1)
    i = text.rfind("</body>")
    if i < 0:
        raise ValueError("missing </head> or </body>")
    return text[:i] + footer(lang) + "\n" + text[i:]


def png_size(p: Path) -> tuple[int, int]:
    b = p.read_bytes()[:24]
    return int.from_bytes(b[16:20], "big"), int.from_bytes(b[20:24], "big")


def og_image(path: str) -> tuple[str, int, int]:
    """The picture shown when a page is shared: a findings page's own scorecard (Arabic and English page alike) when
    it has one, otherwise the default card in the site's colours (CSO-ADR-006 hotfix)."""
    m = re.match(r"^(?:/en)?/findings/([a-z0-9-]+)/$", path)
    if m and (ROOT / "findings" / m.group(1) / "scorecard.png").is_file():
        src = f"/findings/{m.group(1)}/scorecard.png"
        return (src, *png_size(ROOT / src.lstrip("/")))
    return OG_DEFAULT


def content_sha(text: str) -> str:
    """The words, links and pictures of a page, without the head, the shared frame and the styling; when they change,
    the page's sitemap lastmod becomes the build day (site/lastmod.json keeps the dates)."""
    m = re.search(r"<main\b.*?</main>", text, flags=re.S)
    body = m.group(0) if m else text[max(text.find("<body"), 0):]
    body = re.sub(r"<!-- mq:(header|footer|skin) -->.*?<!-- /mq:\1 -->", "", body, flags=re.S)
    body = re.sub(r"<style\b.*?</style>|<!--.*?-->", "", body, flags=re.S)
    refs = re.findall(r'(?:href|src|alt)="([^"]*)"', body)
    words = html.unescape(re.sub(r"<[^>]+>", " ", body)).split()
    return hashlib.sha256(" ".join(words + refs).encode()).hexdigest()[:16]


def jsonld(data) -> str:
    return ('<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            .replace("</", "<\\/") + "</script>")


def head_block(lang: str, path: str, title: str, desc: str, alt: str | None, ld=None) -> str:
    """Title, description, canonical, hreflang and structured data: the one place a page's metadata is written."""
    url = SITE + path
    lines = [f"<title>{esc(title)}</title>",
             f'<meta name="description" content="{esc(desc)}">',
             f'<link rel="canonical" href="{url}">',
             f'<meta property="og:title" content="{esc(title)}">',
             f'<meta property="og:description" content="{esc(desc)}">',
             f'<meta property="og:url" content="{url}">',
             f'<meta property="og:site_name" content="{NAME[lang]}">',
             '<meta property="og:type" content="website">',
             f'<meta property="og:locale" content="{"ar_AR" if lang == "ar" else "en_US"}">']
    img, w, h = og_image(path)
    lines += [f'<meta property="og:image" content="{SITE + img}">',
              f'<meta property="og:image:width" content="{w}">',
              f'<meta property="og:image:height" content="{h}">',
              f'<meta property="og:image:alt" content="{esc(title)}">',
              '<meta name="twitter:card" content="summary_large_image">',
              '<meta name="twitter:site" content="@miqyaslab">',
              f'<meta name="twitter:image" content="{SITE + img}">']
    if alt:
        ar, en = (path, alt) if lang == "ar" else (alt, path)
        lines += [f'<link rel="alternate" hreflang="ar" href="{SITE + ar}">',
                  f'<link rel="alternate" hreflang="en" href="{SITE + en}">',
                  f'<link rel="alternate" hreflang="x-default" href="{SITE + ar}">']
    if path in NOT_LAUNCHED:
        lines.append('<meta name="robots" content="noindex">')
    if ld:
        lines.append(jsonld(ld))
    return "<!-- mq:meta -->\n" + "\n".join(lines) + "\n<!-- /mq:meta -->"


def page(lang: str, path: str, title: str, desc: str, body: str, alt: str | None = None, ld=None) -> str:
    is_home = path in ("/", "/en/")
    css = '\n<link rel="stylesheet" href="/assets/pages/home.css">' if is_home else ""
    home_js = '\n<script src="/assets/pages/home.js" defer></script>' if is_home else ""
    return f"""<!DOCTYPE html>
<html lang="{lang}" dir="{"rtl" if lang == "ar" else "ltr"}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="referrer" content="strict-origin-when-cross-origin">
<meta name="viewport" content="width=device-width, initial-scale=1">
{head_block(lang, path, title, desc, alt, ld)}
<link rel="icon" href="/assets/brand/miqyas-favicon.svg" type="image/svg+xml">{css}
</head>
<body class="mq-page{" mq-ltr" if lang == "en" else ""}{" mq-home" if is_home else ""}">
{header(lang, alt)}
{body}
{footer(lang)}{home_js}
</body>
</html>
"""


def set_head(text: str, block: str) -> str:
    """Replaces a framed page's own title, description, canonical, og text and hreflang with block."""
    i, j = text.find("<head>"), text.find("</head>")
    if i < 0 or j < 0:
        raise ValueError("missing <head>")
    head = text[i:j]
    head = re.sub(r"\n?<!-- mq:meta -->.*?<!-- /mq:meta -->", "", head, flags=re.S)
    for pat in (r"<title>.*?</title>", r'<meta name="description"[^>]*>', r'<link rel="canonical"[^>]*>',
                r'<meta property="og:(?:title|description|url|site_name|locale|type|image(?::\w+)?)"[^>]*>',
                r'<meta name="twitter:[\w:]+"[^>]*>',
                r'<link rel="alternate" hreflang[^>]*>'):
        head = re.sub(r"\n?[ \t]*" + pat, "", head, flags=re.S)
    m = re.search(r"<meta charset[^>]*>", head)
    k = m.end() if m else len("<head>")
    head = head[:k] + "\n" + block + head[k:]
    return text[:i] + head + text[j:]


def relink(text: str, here: str) -> str:
    """Points every link that names an old address (absolute, relative, on miqyaslab.com, percent-encoded) at the
    Latin one. here: the page's address, for relative links."""
    def target(v: str) -> str | None:
        raw = v
        if raw.startswith(SITE + "/"):
            raw = raw[len(SITE):]
        if re.match(r"^[a-z]+:|^#|^//", raw):
            return None
        rest = ""
        m = re.search(r"[?#]", raw)
        if m:
            raw, rest = raw[:m.start()], raw[m.start():]
        p = unquote(raw)
        if not p.startswith("/"):
            p = posixpath.normpath(posixpath.join(here, p)) + ("/" if p.endswith("/") or p in ("", ".") else "")
        if not p.endswith("/") and "." not in posixpath.basename(p):
            p += "/"
        for old in sorted(MOVES, key=len, reverse=True):
            if p.startswith(old):
                return MOVES[old] + p[len(old):] + rest
        return None

    def sub(m):
        new = target(html.unescape(m.group(2)))
        return m.group(0) if new is None else f'{m.group(1)}="{esc(new)}"'
    return re.sub(r'\b(href|action)="([^"]*)"', sub, text)


def not_found() -> str:
    """404.html: GitHub Pages serves it at any missing address, so every link on it is absolute; noindex, no canonical."""
    body = """<main>
  <div class="mq-wrap"><div class="mq-hero"><h1 class="mq-h1">الصفحة غير موجودة</h1>
    <p class="mq-lead">ربما نُقلت هذه الصفحة أو تغيّر عنوانها. ابدأ من <a href="/benchmarks/">كل التجارب</a>.</p></div></div>
  <div class="mq-wrap mq-prose" style="padding-top:44px;padding-bottom:64px">
    <div lang="en" dir="ltr">
      <h2 class="mq-h2">Page not found</h2>
      <p class="mq-lead">This page may have moved or changed its address. Start from <a href="/en/benchmarks/">all benchmarks</a>.</p>
    </div>
  </div>
</main>"""
    text = page("ar", "/404.html", "الصفحة غير موجودة · مختبر مقياس", "الصفحة غير موجودة على موقع مختبر مقياس. Page not found.", body)
    text = re.sub(r'\n<link rel="canonical"[^>]*>|\n<meta property="og:url"[^>]*>', "", text)
    return text.replace("<!-- /mq:meta -->", '<meta name="robots" content="noindex">\n<!-- /mq:meta -->', 1)


def redirect(target: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<title>انتقلت هذه الصفحة · مختبر مقياس</title>
<meta http-equiv="refresh" content="0; url={target}">
<link rel="canonical" href="{SITE}{target}">
<meta name="robots" content="noindex">
</head>
<body>
<p>انتقلت هذه الصفحة إلى <a href="{target}">{SITE}{target}</a>.</p>
</body>
</html>
"""


# ---------------------------------------------------------------- shared pieces

def trial_list():
    idx, pages = load("index.yaml"), load("pages.yaml")
    out = []
    for t in idx["trials"]:
        p = pages["trials"][t["slug"]]
        out.append({**t, **p, "slug": t["slug"]})
    return out, pages


def link_ar(t):
    return f"/findings/{t['slug']}/"


def link_en(t):
    return f"/en/findings/{t['slug']}/" if t.get("en_page") else f"/findings/{t['slug']}/"


def headline(t, lang: str) -> str:
    labels = load("pages.yaml")["labels_en"]
    bars = t.get("bars") or {}
    if not bars and t.get("headline"):
        bars = {t["headline"]["label"]: t["headline"]["ref"]}
    if not bars:
        return "—"
    parts = []
    for label, ref in bars.items():
        lab = label if lang == "ar" else labels.get(label, label)
        parts.append(f'<span class="mq-pair"><bdi>{esc(lab)}</bdi> {fmt(get(ref), "pct1")}</span>')
    return " ".join(parts)


def doi_link(pages) -> str:
    d = pages["release"]["doi"]
    return f'<a class="mq-n" href="https://doi.org/{d}">{d}</a>'


def raw_link(slug: str) -> str | None:
    if (ROOT / "findings" / slug / "results.json").is_file():
        return f"{GITHUB}/blob/main/findings/{slug}/results.json"
    return None


def trials_table(trials, pages, lang: str, rows=None) -> str:
    T = pages["types"]
    rows = rows or trials
    if lang == "ar":
        head = ["التجربة", "العنوان", "النوع", "التاريخ", "الرقم الرئيسي", "البيانات الخام", "الأرشيف"]
    else:
        head = ["Trial", "Title", "Type", "Date", "Headline figure", "Raw data", "Archive"]
    out = ['<div class="mq-scroll"><table class="mq-tbl">', "<thead><tr>" +
           "".join(f"<th>{h}</th>" for h in head) + "</tr></thead><tbody>"]
    for t in rows:
        title = t["title"] if lang == "ar" else t["en"]["title"]
        href = link_ar(t) if lang == "ar" else link_en(t)
        note = "" if lang == "ar" or t.get("en_page") else ' <span class="mq-dim">(Arabic)</span>'
        raw = raw_link(t["slug"])
        data = f'<a href="{raw}">results.json</a>' if raw else "—"
        arch = doi_link(pages) if t.get("doi") else "—"
        out.append(f'<tr><td><span class="mq-badge">{esc(t["id"][lang])}</span></td>'
                   f'<td><a href="{href}">{esc(title)}</a>{note}</td><td>{esc(T[t["type"]][lang])}</td>'
                   f'<td><span class="mq-n">{t["date"]}</span></td><td>{headline(t, lang)}</td>'
                   f"<td>{data}</td><td>{arch}</td></tr>")
    out.append("</tbody></table></div>")
    return "\n".join(out)


def cell(row: dict, col: dict, lang: str) -> str:
    v = row.get(col["field"])
    if v is None:
        return "—"
    if col["field"] == "name":
        return esc(v)
    if col.get("snap"):
        vals = [get(r) for r in (v if isinstance(v, list) else [v])]
        return "<br>".join(f'<code class="mq-sha">{esc(str(x))}</code>' for x in vals)
    if col.get("map"):
        return esc(col["map"][lang].get(v, v))
    return fmt(get(v), col.get("fmt", "pct1"))


# ---------------------------------------------------------------- errata (errata policy v1; Erratum #1, CSO-ADR-013)

MONTHS = {"ar": ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر",
                 "ديسمبر"],
          "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                 "November", "December"]}
DRAFT = {"ar": "مسودة، لم تُنشر بعد", "en": "draft, not yet published"}


def day(d, lang: str) -> str:
    """A date as people write it: 16 ديسمبر 2026 / 16 December 2026."""
    if not hasattr(d, "month"):
        d = datetime.strptime(str(d), "%Y-%m-%d").date()
    return f'<span class="mq-n">{d.day}</span> {MONTHS[lang][d.month - 1]} <span class="mq-n">{d.year}</span>'


def errata_list(pages: dict) -> list:
    """The dated errata in site/pages.yaml. An erratum without its publication date stops the build (it is a draft
    until Gate 3 sets the date); MQ_DRAFT=1 renders it marked as a draft, for review only."""
    import os
    out = []
    for e in pages.get("errata") or []:
        if not e.get("published") and os.environ.get("MQ_DRAFT") != "1":
            raise ValueError(f"erratum {e['n']}: no publication date (published: in site/pages.yaml); a draft builds "
                             "only with MQ_DRAFT=1")
        run_checks(e, f"erratum {e['n']}")
        out.append(e)
    return out


GATE3 = "{{GATE3_DATE}}"


def gate3_date(text: str, pages: dict, lang: str = "en") -> str:
    """Standard v1.4 is published with rf-01 and Erratum #1, so its date is the erratum's; a draft says so."""
    if GATE3 not in text:
        return text
    e = errata_list(pages)[0]
    return text.replace(GATE3, re.sub(r"<[^>]+>", "", day(e["published"], lang)) if e.get("published") else DRAFT[lang])


def erratum_text(e: dict, s: str, pages: dict) -> str:
    """Erratum text: escaped words, numbers read from the record (values:), the release tag and DOI from pages.yaml."""
    vals = {"doi": esc(pages["release"]["doi"]), "tag": esc(pages["release"]["tag"])}
    for k, spec in (e.get("values") or {}).items():
        ref, kind = (spec, "pct1") if isinstance(spec, str) else (spec["ref"], spec.get("fmt", "pct1"))
        vals[k] = fmt(get(ref), kind)
    return esc(" ".join(s.split())).format(**vals)


def erratum_when(e: dict, lang: str) -> str:
    return day(e["published"], lang) if e.get("published") else DRAFT[lang]


def erratum_notes(t: dict, pages: dict, lang: str) -> str:
    return erratum_notes_for(t["slug"], pages, lang)


def erratum_notes_for(key: str, pages: dict, lang: str) -> str:
    """The dated note at the top of every page an erratum names (a trial's slug, or "calculator"), linking to its entry
    on the errata page."""
    out = []
    pre = "" if lang == "ar" else "/en"
    for e in errata_list(pages):
        if key not in e["notes"]:
            continue
        label = f"تصحيح رقم {e['n']}" if lang == "ar" else f"Erratum #{e['n']}"
        sep = "، " if lang == "ar" else ", "
        more = "التفاصيل" if lang == "ar" else "Details"
        note = erratum_text(e, e["notes"][key][lang], pages)
        out.append(f'<p class="mq-correction" role="note"><strong>{label}{sep}{erratum_when(e, lang)}:</strong> {note} '
                   f'<a href="{pre}/errata/#erratum-{e["n"]}">{more}</a>.</p>')
    return "\n".join(out)


def erratum_table(t: dict, lang: str) -> str:
    spec = t.get("erratum_table")
    if not spec:
        return ""
    return f'<p class="mq-tcap">{esc(spec["caption"][lang])}</p>\n' + answer_table({"table": spec}, lang)


def errata_entries(pages: dict, lang: str) -> str:
    """Every erratum, newest first, for the errata page."""
    items = sorted(errata_list(pages), key=lambda e: -e["n"])
    if not items:
        return ""
    trials = pages["trials"]
    out = []
    for e in items:
        label = f"تصحيح رقم {e['n']}" if lang == "ar" else f"Erratum #{e['n']}"
        paras = "\n".join(f"    <p>{erratum_text(e, p, pages)}</p>" for p in e["text"][lang])
        links = " · ".join(f'<a href="{"/en" if lang == "en" and trials[s].get("en_page") else ""}/findings/{s}/">'
                           f'{esc(trials[s]["id"][lang])}</a>' for s in e["trials"])
        if "calculator" in e["notes"]:
            links += f' · <a href="{"" if lang == "ar" else "/en"}/calculator/">{"الحاسبة" if lang == "ar" else "Cost calculator"}</a>'
        on = "الصفحات المعنية: " if lang == "ar" else "Pages corrected: "
        out.append(f"""  <section class="mq-erratum" id="erratum-{e['n']}">
    <h2 class="mq-h2">{label} · {esc(e['title'][lang])}</h2>
    <p class="mq-dim">{erratum_when(e, lang)} · {on}{links}</p>
{paras}
  </section>""")
    return "\n".join(out)


def errata_block(pages: dict, lang: str) -> str:
    entries = errata_entries(pages, lang)
    if not entries:
        return ""
    head = "التصحيحات المنشورة" if lang == "ar" else "Published errata"
    return (f'<div class="mq-wrap mq-prose mq-read{" mq-en" if lang == "en" else ""}"><h2 class="mq-h2">{head}</h2>\n{entries}\n</div>')


def answer_table(t: dict, lang: str) -> str:
    spec = t.get("table")
    if not spec:
        return ""
    cols = spec["columns"]
    rows = list(spec.get("rows") or [])
    if spec.get("rows_from"):
        rf = spec["rows_from"]
        items = get(rf["list"])
        for i, it in enumerate(items):
            r = {"name": it[rf["name"]]}
            if rf.get("path"):
                r["path"] = it[rf["path"]]
            if rf.get("snap"):
                base = re.sub(r"\s*\(.*\)$", "", it[rf["name"]])
                r["snapshot"] = f"sha:{rf['snap']}:{base}"
                if rf.get("snap_in") and get(r["snapshot"]) not in get(rf["snap_in"]):
                    raise ValueError(f"{rf['list']}: {base}'s hash is not in {rf['snap_in']}")
            if rf.get("snap_field"):
                r["snapshot"] = f"{rf['list']}[{i}].{rf['snap_field']}"
            for k, sub in rf["values"].items():
                r[k] = f"{rf['list']}[{i}].{sub}"
            rows.append(r)
        if rf.get("sort"):
            rows.sort(key=lambda r: -number(get(r[rf["sort"]])))
        if rf.get("sort_asc"):
            rows.sort(key=lambda r: number(get(r[rf["sort_asc"]])))
    out = ['<div class="mq-scroll"><table class="mq-tbl">',
           "<thead><tr>" + "".join(f'<th{" class=mq-num" if c.get("fmt") or c.get("num") else ""}>{esc(c[lang])}</th>'
                                   for c in cols) + "</tr></thead><tbody>"]
    for r in rows:
        out.append("<tr>" + "".join(f'<td{" class=mq-num" if c.get("fmt") or c.get("num") else ""}>{cell(r, c, lang)}</td>'
                                    for c in cols) + "</tr>")
    out.append("</tbody></table></div>")
    if spec.get("note"):
        out.append(f'<p class="mq-tnote">{esc(spec["note"][lang])}</p>')
    return "\n".join(out)


def trialbar(t: dict, pages: dict, lang: str) -> str:
    T = pages["types"]
    items = [f'<span class="mq-badge">{esc(t["id"][lang])}</span>', f'<span>{esc(T[t["type"]][lang])}</span>',
             f'<span class="mq-n">{t["date"]}</span>']
    commit = None
    if (ROOT / "findings" / t["slug"] / "results.json").is_file():
        commit = results(t["slug"]).get("results_commit")
    if commit:
        lab = "إيداع النتائج" if lang == "ar" else "results commit"
        items.append(f'<span>{lab} <a class="mq-n" href="{GITHUB}/commit/{commit}">{commit[:7]}</a></span>')
    if t.get("doi"):
        items.append(f"<span>DOI {doi_link(pages)}</span>")
        rel = pages["release"]["tag"]
        items.append(f'<span><a class="mq-n" href="{GITHUB}/releases/tag/{rel}">{rel}</a></span>')
    if lang == "ar" and t.get("en_page"):
        items.append(f'<span><a href="{link_en(t)}" hreflang="en" lang="en">English</a></span>')
    if lang == "en":
        items.append(f'<span><a href="{link_ar(t)}" hreflang="ar" lang="ar">العربية</a></span>')
    lab = "بيانات التجربة" if lang == "ar" else "Trial details"
    return f'<div class="mq-trialbar" role="group" aria-label="{lab}">' + "".join(items) + "</div>"


def bibtex(t: dict, pages: dict) -> str:
    key = "miqyaslab_" + re.sub(r"[^a-z0-9]+", "_", t["slug"].lower()) + "_" + t["date"][:4]
    series = "Miqyas Lab — Miqyas Job Trials" if t["type"] != "meas" else "Miqyas Lab"
    lines = [f"@misc{{{key},",
             f"  title        = {{{series} ({t['id']['en']}): {t['en']['title']}}},",
             "  author       = {{Miqyas Lab}},",
             f"  year         = {{{t['date'][:4]}}},",
             f"  howpublished = {{\\url{{{SITE}{link_ar(t)}}}}},"]
    if t.get("doi"):
        lines += [f"  doi          = {{{pages['release']['doi']}}},",
                  f"  note         = {{Release {pages['release']['tag']}, {GITHUB}}}"]
    else:
        lines.append(f"  note         = {{{GITHUB}}}")
    return "\n".join(lines) + "\n}"


def cite_block(t: dict, trials, pages: dict, lang: str) -> str:
    raw = raw_link(t["slug"])
    others = [o for o in trials if o["slug"] != t["slug"]]
    href = link_ar if lang == "ar" else link_en
    cross = " · ".join(f'<a href="{href(o)}">{esc(o["id"][lang])}</a>' for o in others)
    if lang == "ar":
        h, d, c, x, folder = "إعادة الإنتاج والاستشهاد", "البيانات الخام", "للاستشهاد (BibTeX)", "تجارب منشورة أخرى", "مجلد التجربة"
    else:
        h, d, c, x, folder = "Reproduce and cite", "Raw data", "Cite (BibTeX)", "Other published trials", "trial folder"
    data = [f'<a href="{raw}">results.json</a>'] if raw else []
    data.append(f'<a href="{GITHUB}/tree/main/findings/{t["slug"]}">{folder}</a>')
    data.append(f'<a href="/benchmarks/">{"كل التجارب" if lang == "ar" else "all trials"}</a>'
                if lang == "ar" else '<a href="/en/benchmarks/">all trials</a>')
    return f"""<!-- mq:cite -->
<section class="mq-wrap mq-cite" aria-label="{h}">
  <h2>{h}</h2>
  <p><strong>{d}:</strong> {" · ".join(data)}</p>
  <p><strong>{c}</strong></p>
  <pre dir="ltr">{esc(bibtex(t, pages))}</pre>
  <p><strong>{x}:</strong> {cross}</p>
</section>
<!-- /mq:cite -->"""


def org(lang_desc: str = "en") -> dict:
    pages = load("pages.yaml")
    return {"@type": "ResearchOrganization", "@id": ORG_ID, "name": NAME["en"], "alternateName": NAME["ar"],
            "url": SITE + "/", "description": pages["lab"]["description"]["en"], "logo": SITE + "/assets/brand/miqyas-lockup-on-light.svg",
            "disambiguatingDescription": pages["non_affiliation"]["en"],
            "sameAs": pages["same_as"]}


def findings_ld(t: dict, pages: dict, lang: str, path: str) -> dict:
    url = SITE + path
    title = t["en"]["title"] if lang == "en" else (t.get("h1") or {}).get("ar", t["title"])
    desc = (t.get("description") or {}).get(lang) or (t.get("description") or {}).get("ar") or title
    ds = {"@type": "Dataset", "@id": SITE + link_ar(t) + "#dataset", "name": t["en"]["title"],
          "alternateName": (t.get("h1") or {}).get("ar", t["title"]), "description": desc, "url": SITE + link_ar(t),
          "inLanguage": "ar", "isAccessibleForFree": True, "license": t.get("license", "https://opensource.org/licenses/MIT"),
          "creator": {"@id": ORG_ID}, "publisher": {"@id": ORG_ID}, "datePublished": t["date"],
          "isPartOf": {"@type": "CreativeWorkSeries", "name": "Miqyas Job Trials", "url": SITE + "/benchmarks/"}}
    raw = raw_link(t["slug"])
    dist = []
    if raw:
        dist.append({"@type": "DataDownload", "encodingFormat": "application/json",
                     "contentUrl": f"https://raw.githubusercontent.com/Miqyas-Lab/job-trials/main/findings/{t['slug']}/results.json"})
    art = {"@type": "ScholarlyArticle", "@id": url + "#article", "headline": title[:110], "inLanguage": lang,
           "datePublished": t["date"], "author": {"@id": ORG_ID}, "publisher": {"@id": ORG_ID}, "url": url,
           "about": {"@id": ds["@id"]}, "isBasedOn": {"@id": ds["@id"]}}
    if t.get("doi"):
        rel, doi = pages["release"]["tag"], pages["release"]["doi"]
        dist.append({"@type": "DataDownload", "encodingFormat": "application/zip",
                     "contentUrl": f"{GITHUB}/archive/refs/tags/{rel}.zip"})
        ds.update({"identifier": f"https://doi.org/{doi}", "version": rel, "archivedAt": f"https://doi.org/{doi}"})
        art["identifier"] = f"https://doi.org/{doi}"
    if dist:
        ds["distribution"] = dist
    pre = "" if lang == "ar" else "/en"
    steps = [(NAME[lang], pre + "/"), ("التجارب" if lang == "ar" else "Benchmarks", pre + "/benchmarks/"), (t["id"][lang], path)]
    trail = {"@type": "BreadcrumbList", "@id": url + "#breadcrumb", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": name, "item": SITE + p} for i, (name, p) in enumerate(steps, 1)]}
    return {"@context": "https://schema.org", "@graph": [ds, art, trail, org()]}


# ---------------------------------------------------------------- the glossary

def with_terms(text: str) -> tuple[str, dict]:
    """CSO-ADR-014: the glossary's terms as text in the page, from data/glossary.json, so that a reader without scripts,
    a search engine or an assistant finds them; and the same terms as structured data. The drawn path stays above."""
    terms = json.loads((ROOT / "data" / "glossary.json").read_text(encoding="utf-8"))["terms"]
    lat = lambda s: re.sub(r"[A-Za-z0-9][A-Za-z0-9.,/ -]*[A-Za-z0-9]|[A-Za-z0-9]", lambda m: f'<span class="lt">{m[0]}</span>', esc(s))
    items = "\n".join(f'''  <section id="term-{t["id"]}">
    <h3>{esc(t["ar"])} <span class="lt">{esc(t["en"])}</span></h3>
    <p>{lat(t["plain"])}</p>
    <p><b>تشبيه:</b> {lat(t["analogy"])}</p>
    <p><b>لماذا يهمك؟</b> {lat(t["why"])}</p>
  </section>''' for t in terms)
    text = re.sub(r"<!-- mq:terms -->.*?<!-- /mq:terms -->\n", "", text, flags=re.S)
    i = text.index("</article>") + len("</article>\n")
    text = text[:i] + f'''<!-- mq:terms -->
<section class="terms" aria-labelledby="all-terms">
  <h2 id="all-terms">المصطلحات كاملة</h2>
{items}
</section>
<!-- /mq:terms -->
''' + text[i:]
    url = SITE + "/glossary/"
    ld = {"@context": "https://schema.org", "@graph": [{
        "@type": "DefinedTermSet", "@id": url + "#terms", "url": url, "name": "معجم مختبر مقياس", "inLanguage": "ar",
        "publisher": {"@id": ORG_ID}, "hasDefinedTerm": [
            {"@type": "DefinedTerm", "@id": f'{url}#term-{t["id"]}', "url": f'{url}#term-{t["id"]}', "name": t["ar"],
             "alternateName": t["en"], "description": t["plain"], "inDefinedTermSet": {"@id": url + "#terms"}} for t in terms]},
        org()]}
    return text, ld


# ---------------------------------------------------------------- findings pages

HERO_ON, HERO_OFF = '<!-- mq:hero --><div class="mq-hero">\n', "\n</div><!-- /mq:hero -->"


def enrich(text: str, t: dict, trials, pages: dict) -> str:
    """CSO-ADR-006 on an Arabic findings page: head block, links, H1, metadata bar, summary and table, citation."""
    path = link_ar(t)
    alt = link_en(t) if t.get("en_page") else None
    text = relink(text, path)
    desc = (t.get("description") or {}).get("ar")
    if not desc:
        m = re.search(r'<meta name="description" content="([^"]*)"', text)
        if not m:
            raise ValueError(f"{t['slug']}: no description (add one in site/pages.yaml)")
        desc = html.unescape(m.group(1))
    h1 = (t.get("h1") or {}).get("ar")
    title = f"{(t.get('head_title') or {}).get('ar') or h1 or t['title']} · {NAME['ar']}"   # head_title: a short <title>; the H1 stays
    text = set_head(text, head_block("ar", path, title, desc, alt, findings_ld(t, pages, "ar", path)))
    if alt:
        text = re.sub(r'(<a class="mq-lang" href=")[^"]*(")', lambda m: m.group(1) + alt + m.group(2), text, count=1)
    text = re.sub(r"<!-- mq:top -->.*?<!-- /mq:top -->\n", "", text, flags=re.S)
    text = re.sub(r"\n<!-- mq:answer -->.*?<!-- /mq:answer -->", "", text, flags=re.S)
    text = re.sub(r"<!-- mq:cite -->.*?<!-- /mq:cite -->\n", "", text, flags=re.S)
    text = text.replace(HERO_ON, "").replace(HERO_OFF, "")
    m = re.search(r"<h1\b[^>]*>(.*?)</h1>", text, flags=re.S)
    if not m:
        raise ValueError(f"{t['slug']}: no <h1>")
    if h1:
        text = text[:m.start(1)] + esc(h1) + text[m.end(1):]
        m = re.search(r"<h1\b[^>]*>(.*?)</h1>", text, flags=re.S)
    crumb = "" if "mq-crumb" in text[:m.start()] else (
        f'<nav class="mq-crumb" aria-label="المسار"><a href="/benchmarks/">التجارب</a> › '
        f'<span>{esc(t["id"]["ar"])}</span></nav>\n')
    top = f"<!-- mq:top -->\n{crumb}{trialbar(t, pages, 'ar')}\n<!-- /mq:top -->\n"
    corr = t.get("correction")
    corr_html = f'<p class="mq-correction" role="note">{esc(corr["ar"])}</p>\n' if corr else ""
    notes = erratum_notes(t, pages, "ar")
    answer = (f"\n<!-- mq:answer -->\n<div class=\"mq-answer\">\n{corr_html}{notes + chr(10) if notes else ''}"
              f"<p class=\"mq-summary\">{summary(t, 'ar')}</p>\n"
              f"{answer_table(t, 'ar')}\n{erratum_table(t, 'ar') + chr(10) if t.get('erratum_table') else ''}"
              f"</div>\n<!-- /mq:answer -->")
    k = m.start() if crumb else text.rindex('<nav class="mq-crumb"', 0, m.start())
    text = text[:k] + HERO_ON + text[k:m.start()] + top + text[m.start():m.end()] + HERO_OFF + answer + text[m.end():]
    i = text.find("<!-- mq:footer -->")
    if i < 0:
        raise ValueError(f"{t['slug']}: not framed")
    return text[:i] + cite_block(t, trials, pages, "ar") + "\n" + text[i:]


MD_INLINE = [(r"`([^`]+)`", r"<code>\1</code>"), (r"\*\*([^*]+)\*\*", r"<strong>\1</strong>"),
             (r"(?<![*\w])\*([^*\n]+)\*(?![*\w])", r"<em>\1</em>"), (r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>')]


def md_inline(s: str) -> str:
    s = esc(s, quote=False)
    for a, b in MD_INLINE:
        s = re.sub(a, b, s)
    return s


def md(text: str, shift: int = 0) -> str:
    """The Markdown the two English source documents use: headings, paragraphs, lists, tables, quotes."""
    out, para, lst, tbl = [], [], None, []

    def flush():
        nonlocal para, lst, tbl
        if para:
            out.append(f"<p>{md_inline(' '.join(para))}</p>")
        if lst:
            tag, items = lst
            out.append(f"<{tag}>" + "".join(f"<li>{md_inline(i)}</li>" for i in items) + f"</{tag}>")
        if tbl:
            rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in tbl if not re.fullmatch(r"\|?[\s:|-]+\|?", r.strip())]
            h, *body = rows
            out.append('<div class="mq-scroll"><table class="mq-tbl"><thead><tr>' + "".join(f"<th>{md_inline(c)}</th>" for c in h)
                       + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{md_inline(c)}</td>" for c in r) + "</tr>" for r in body)
                       + "</tbody></table></div>")
        para, lst, tbl = [], None, []

    for line in text.splitlines():
        s = line.rstrip()
        h = re.match(r"^(#{1,6})\s+(.*)", s)
        li = re.match(r"^\s*([-*]|\d+\.)\s+(.*)", s)
        if not s.strip():
            flush()
        elif h:
            flush()
            n = min(len(h.group(1)) + shift, 6)
            out.append(f"<h{n}>{md_inline(h.group(2))}</h{n}>")
        elif s.lstrip().startswith("|"):
            if para or lst:
                flush()
            tbl.append(s)
        elif li:
            tag = "ol" if li.group(1)[0].isdigit() else "ul"
            if para or tbl:
                flush()
            if lst and lst[0] != tag:
                flush()
            lst = lst or (tag, [])
            lst[1].append(li.group(2))
        elif lst and line.startswith("  "):
            lst[1][-1] += " " + s.strip()
        elif s.startswith(">"):
            flush()
            out.append(f"<blockquote>{md_inline(s.lstrip('> '))}</blockquote>")
        else:
            if lst or tbl:
                flush()
            para.append(s.strip())
    flush()
    return "\n".join(out)


def md_sections(text: str, names: list[str]) -> str:
    """The named ## sections of a Markdown file, each with its ### subsections."""
    parts = re.split(r"(?m)^(?=## )", text)
    got = {p.splitlines()[0][3:].strip(): p for p in parts if p.startswith("## ")}
    missing = [n for n in names if n not in got]
    if missing:
        raise KeyError(f"sections not found: {missing}")
    return "\n".join(got[n] for n in names)


def en_findings(t: dict, trials, pages: dict) -> tuple:
    path = link_en(t)
    corr = t.get("correction")
    notes = erratum_notes(t, pages, "en")
    en_notes = f"\n    {notes}" if notes else ""
    en_table = f"\n    {erratum_table(t, 'en')}" if t.get("erratum_table") else ""
    if t.get("details_en"):
        src = (ROOT / t["details_en"]["source"]).read_text(encoding="utf-8")
        details = md(md_sections(src, t["details_en"]["sections"]))
    else:
        details = md(t.get("details_en_text", ""))
    body = f"""<main>
  <div class="mq-wrap mq-en" style="padding-bottom:24px">
    <div class="mq-hero">
    <nav class="mq-crumb" aria-label="Breadcrumb"><a href="/en/benchmarks/">Benchmarks</a> › <span>{esc(t['id']['en'])}</span></nav>
    {trialbar(t, pages, 'en')}
    <h1 class="mq-h1">{esc(t['en']['title'])}</h1>
    </div>
    <div class="mq-answer">
    {f'<p class="mq-correction" role="note">{esc(corr["en"])}</p>' if corr else ''}{en_notes}
    <p class="mq-summary">{summary(t, 'en')}</p>
    {answer_table(t, 'en')}{en_table}
    </div>
  </div>
  <section class="mq-wrap mq-en mq-prose" style="padding-bottom:32px">
    <p class="mq-dim">This is the English version. The full Arabic page, with every chart, the complete tables and the
    raw files, is at <a href="{link_ar(t)}" hreflang="ar">{SITE}{link_ar(t)}</a>.</p>
{details}
  </section>
</main>
{cite_block(t, trials, pages, 'en')}"""
    title = f"{(t.get('head_title') or {}).get('en') or t['en']['title']} · {NAME['en']}"
    return ("en", path, title, t["description"]["en"], body, link_ar(t), findings_ld(t, pages, "en", path))


# ---------------------------------------------------------------- generated pages

def section(inner: str, band: bool = False, pad: str = "48px") -> str:
    cls = ' class="mq-band"' if band else ""
    return f'<section{cls}><div class="mq-wrap" style="padding-top:{pad};padding-bottom:{pad}">{inner}</div></section>'


def intro(h1: str, lead: str) -> str:
    return f'<div class="mq-wrap"><div class="mq-hero"><h1 class="mq-h1">{h1}</h1><p class="mq-lead">{lead}</p></div></div>'


def strokes() -> str:
    """The 36 strokes of the home page's "who we serve" picture in their first shape (a skyline); assets/pages/home.js
    moves the same strokes into the other two."""
    out, starts = [], (0, 6, 18, 28)
    for i in range(36):
        c = max(k for k, s in enumerate(starts) if i >= s)
        x, y, red = 14 + c * 24, 90 - (i - starts[c]) * 7, i == 17
        out.append(f'<div class="who-s" style="width:19cqw;height:{4 if red else 2.6}cqw;transform:translate({x}cqw,{y}cqw) '
                   f'translate(-50%,-50%) rotate(0deg);transition-delay:{i * 12}ms"><div class="who-b" '
                   f'style="background:{"#EB3B2C" if red else "#1F4E8C"};animation-delay:{i * .1 - 3.6:.1f}s"></div></div>')
    return "\n".join(out)


def latest_table(rows, pages, lang: str) -> str:
    """The home page's table of the latest trials: a real table, stacked on narrow screens by assets/pages/home.css."""
    ar = lang == "ar"
    labels = pages["labels_en"]
    head = ["التجربة", "العنوان", "النوع", "التاريخ", "الرقم الرئيسي", "البيانات والأرشيف"] if ar else [
        "Trial", "Title", "Type", "Date", "Headline figure", "Data and archive"]
    region = "أحدث التجارب المنشورة" if ar else "Latest published trials"
    out = [f'<div class="mq-latest" tabindex="0" role="region" aria-label="{region}"><table class="mq-tbl"><thead><tr>'
           + "".join(f'<th scope="col">{h}</th>' for h in head) + "</tr></thead><tbody>"]
    for t in rows:
        title, href = (t["title"], link_ar(t)) if ar else (t["en"]["title"], link_en(t))
        note = "" if ar or t.get("en_page") else ' <span class="mq-dim">(Arabic)</span>'
        bars = t.get("bars") or ({t["headline"]["label"]: t["headline"]["ref"]} if t.get("headline") else {})
        figs = "".join(f'<span class="mq-fig"><bdi>{esc(k if ar else labels.get(k, k))}</bdi> {fmt(get(ref), "pct1")}</span> '
                       for k, ref in bars.items()) or "—"
        raw = raw_link(t["slug"])
        data = " ".join(x for x in (f'<a class="mq-n" href="{raw}">results.json</a>' if raw else "",
                                    doi_link(pages) if t.get("doi") else "") if x) or "—"
        out.append(f'<tr><td>{esc(t["id"][lang])}</td><th scope="row"><a href="{href}">{esc(title)}</a>{note}</th>'
                   f'<td>{esc(pages["types"][t["type"]][lang])}</td><td><time class="mq-n" datetime="{t["date"]}">{t["date"]}</time></td>'
                   f"<td>{figs}</td><td>{data}</td></tr>")
    return "\n".join(out) + "\n</tbody></table></div>"


HOME_LATEST = ("rf01-reliability-floor", "qt07-waraqa-fp16-int8", "jt02-riyadh-stage2", "jt02-riyadh-stage1", "frontdesk-v2")


def home(trials, pages, lang: str) -> tuple:
    """CSO-ADR-014: the lab first, the latest results as proof. The text is in site/home_ar.html and site/home_en.html;
    the lab's description comes from site/pages.yaml and every number in the table from the results."""
    body = (ROOT / "site" / f"home_{lang}.html").read_text(encoding="utf-8").strip()
    for mark, value in (("@@LAB_LINE@@", esc(pages["lab"]["line"][lang])), ("@@STROKES@@", strokes()),
                        ("@@TRIALS@@", latest_table([t for t in trials if t["slug"] in HOME_LATEST], pages, lang))):
        if body.count(mark) != 1:
            raise ValueError(f"site/home_{lang}.html: {mark} must appear once")
        body = body.replace(mark, value)
    if lang == "ar":
        path, alt, title = "/", "/en/", "مختبر مقياس (Miqyas Lab): تقييم مستقل للذكاء الاصطناعي العربي"
    else:
        path, alt, title = "/en/", "/", "Miqyas Lab (مختبر مقياس) — independent Arabic AI evaluation lab"
    desc = pages["lab"]["description"][lang]
    ld = {"@context": "https://schema.org", "@graph": [org(), {
        "@type": "WebSite", "@id": SITE + "/#site", "url": SITE + "/", "name": NAME["en"], "alternateName": NAME["ar"],
        "description": pages["lab"]["description"]["en"], "inLanguage": ["ar", "en"], "publisher": {"@id": ORG_ID}}, {
        "@type": "WebPage", "@id": SITE + path + "#page", "url": SITE + path, "name": title, "description": desc,
        "inLanguage": lang, "isPartOf": {"@id": SITE + "/#site"}, "about": {"@id": ORG_ID}}]}
    return (lang, path, title, desc, body, alt, ld)


def benchmarks(trials, pages, lang: str) -> tuple:
    upd = pages["updated"]
    if lang == "ar":
        h = intro("التجارب", "كل تجربة نشرها مختبر مقياس، الأحدث أولًا، في جدول واحد. لكل تجربة بروتوكول مسجّل في git قبل "
                  "التشغيل، ومحادثات خام منشورة. تجارب العمل تصدر حكمًا لكل نموذج ومهمة وجهاز؛ التجارب السريعة أرقام فقط.")
        upd_l = f'<p class="mq-dim">آخر تحديث: <span class="mq-n">{upd}</span> · <a href="/methodology/">المنهجية</a> · <a href="/standard/">المعيار</a></p>'
        extra = section('<div id="mq-trials"></div>', pad="40px")
        title, desc, path, alt = ("التجارب: كل نتائج مختبر مقياس في جدول واحد · مختبر مقياس",
                                  "جدول واحد بكل تجارب مختبر مقياس المنشورة: النماذج، والأرقام الرئيسية، وروابط البيانات الخام ومعرّفات DOI.",
                                  "/benchmarks/", "/en/benchmarks/")
    else:
        h = intro("Benchmarks", "Every trial Miqyas Lab has published, newest first, in one table. Each trial has a "
                  "protocol committed to git before the run and published raw conversations. Job Trials give a verdict per "
                  "model, task and machine; Quick Trials give numbers only. Most trial pages are in Arabic; those marked "
                  "(Arabic) have no English version yet.")
        upd_l = f'<p class="mq-dim">Last updated: <span class="mq-n">{upd}</span> · <a href="/en/standard/">The standard</a> · <a href="/methodology/">Methodology (Arabic)</a></p>'
        extra = ""
        title, desc, path, alt = ("Benchmarks: every Miqyas Lab trial in one table · Miqyas Lab",
                                  "One table of every published Miqyas Lab trial: models, headline figures, raw data links and DOIs.",
                                  "/en/benchmarks/", "/benchmarks/")
    body = f"<main>\n  {h}\n  {section(upd_l + trials_table(trials, pages, lang), band=True, pad='32px')}\n  {extra}\n</main>"
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "url": SITE + path, "name": title,
          "inLanguage": lang, "publisher": {"@id": ORG_ID}, "dateModified": upd,
          "hasPart": [{"@type": "Dataset", "@id": SITE + link_ar(t) + "#dataset", "name": t["en"]["title"],
                       "url": SITE + link_ar(t)} for t in trials]}
    return (lang, path, title, desc, body, alt, ld)


def atlas(trials, pages, lang: str) -> tuple:
    import collections
    tax = yaml.safe_load((ROOT / "atlas/taxonomy_v1.yaml").read_text(encoding="utf-8"))
    rows = [json.loads(x) for x in (ROOT / "findings/frontdesk-v2/failures.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    total = results("frontdesk-v2")["conversations"]
    setups = len({r["config"] for r in rows})
    causes = collections.Counter(c for r in rows for c in r["causes"])
    sits = collections.Counter(r["situation"] for r in rows)
    n = lambda v: f'<span class="mq-n">{v:,}</span>'
    if lang == "ar":
        h = intro("أطلس الإخفاقات · <span lang=\"en\" dir=\"ltr\">Miqyas Failure Atlas</span>",
                  "أين تخفق النماذج العربية المفتوحة في عمل حقيقي: صف موسوم لكل محادثة فاشلة، موسوم بقواعد مكتوبة في الكود لا باليد.")
        lead = (f"<p>الإصدار الأول من تجربة العمل #1، استقبال واتساب لعيادة أسنان: {n(len(rows))} محادثة فاشلة من {n(total)}، "
                f"من {n(setups)} إعدادات نماذج. لكل صف: النموذج وإعداده، والجهاز، والحالة وفئتها، والموقف الذي تختبره، "
                "وسبب أو أكثر للإخفاق، وسبب المصحّح، وحالة العيادة النهائية، وملف المحادثة.</p>")
        ch, sh, cols_c, cols_s = "الأسباب", "المواقف", ["السبب", "القاعدة (بالإنجليزية)", "محادثات"], ["الموقف", "محادثات"]
        links = (f'<p><a href="{HF}/miqyas-failure-atlas">البيانات على Hugging Face</a> · <a href="{GITHUB}/blob/main/atlas/taxonomy_v1.yaml">التصنيف</a> · '
                 f'<a href="{GITHUB}/blob/main/findings/frontdesk-v2/failures.jsonl">الصفوف (JSONL)</a> · <a href="/findings/frontdesk-v2/">صفحة التجربة</a></p>'
                 "<p class=\"mq-dim\">لا تُعاد تسمية أي وسم ولا يُحذف بعد نشره؛ الإصدار الجديد يضيف ويربط. القاعدة تسمّي ما حدث، لا سبب فعل النموذج له.</p>")
        title = "أطلس الإخفاقات: أين تخفق النماذج العربية في عمل حقيقي · مختبر مقياس"
        desc = f"Miqyas Failure Atlas: {len(rows):,} محادثة فاشلة من {total:,} في استقبال عيادة على واتساب، موسومة بالسبب والموقف بقواعد مكتوبة في الكود."
        path, alt = "/failure-atlas/", "/en/failure-atlas/"
    else:
        h = intro("Miqyas Failure Atlas", "Where open Arabic models fail on real jobs: one tagged row per failed "
                  "conversation, tagged by rules written in code, none by hand.")
        lead = (f"<p>Version 1 comes from Job Trial #1, a dental clinic's WhatsApp front desk in Gulf Arabic: {n(len(rows))} "
                f"failed conversations out of {n(total)}, from {n(setups)} model setups. Each row holds the model and setup, the "
                "machine, the episode and its category, the situation it tested, one or more causes of failure, the scorer's "
                "reason, the clinic's final state and the transcript file.</p>")
        ch, sh, cols_c, cols_s = "Causes", "Situations", ["Cause", "Rule", "Conversations"], ["Situation", "Conversations"]
        links = (f'<p><a href="{HF}/miqyas-failure-atlas">Dataset on Hugging Face</a> · <a href="{GITHUB}/blob/main/atlas/taxonomy_v1.yaml">Taxonomy</a> · '
                 f'<a href="{GITHUB}/blob/main/findings/frontdesk-v2/failures.jsonl">Rows (JSONL)</a> · <a href="/findings/frontdesk-v2/">Trial page (Arabic)</a></p>'
                 "<p class=\"mq-dim\">Tags are never renamed or removed once published; a new version adds and maps. A rule names what went wrong, not why the model did it.</p>")
        title = "Miqyas Failure Atlas: where Arabic models fail on real work · Miqyas Lab"
        desc = f"Miqyas Failure Atlas: {len(rows):,} failed conversations out of {total:,} on a clinic's WhatsApp front desk, tagged by cause and situation with rules written in code."
        path, alt = "/en/failure-atlas/", "/failure-atlas/"
    ct = ['<div class="mq-scroll"><table class="mq-tbl"><thead><tr>' + "".join(f"<th>{c}</th>" for c in cols_c) + "</tr></thead><tbody>"]
    for k, v in tax["causes"].items():
        ct.append(f'<tr><td>{esc(v[lang])}</td><td dir="ltr" lang="en">{esc(v["rule"])}</td><td class="mq-num">{n(causes.get(k, 0))}</td></tr>')
    ct.append("</tbody></table></div>")
    st = ['<div class="mq-scroll"><table class="mq-tbl"><thead><tr>' + "".join(f"<th>{c}</th>" for c in cols_s) + "</tr></thead><tbody>"]
    for k, v in tax["situations"].items():
        st.append(f'<tr><td>{esc(v[lang])}</td><td class="mq-num">{n(sits.get(k, 0))}</td></tr>')
    st.append("</tbody></table></div>")
    body = (f"<main>\n  {h}\n  " + section(lead + f'<h2 class="mq-h2">{ch}</h2>' + "".join(ct) + f'<h2 class="mq-h2" style="margin-top:32px">{sh}</h2>'
                                       + "".join(st) + links, band=True, pad="32px") + "\n</main>")
    ld = {"@context": "https://schema.org", "@type": "Dataset", "@id": SITE + "/failure-atlas/#dataset", "name": "Miqyas Failure Atlas",
          "alternateName": "أطلس الإخفاقات", "description": desc, "url": SITE + "/failure-atlas/", "license": "https://opensource.org/licenses/MIT",
          "creator": {"@id": ORG_ID}, "sameAs": [f"{HF}/miqyas-failure-atlas"], "inLanguage": ["ar", "en"],
          "distribution": [{"@type": "DataDownload", "encodingFormat": "application/jsonl",
                            "contentUrl": "https://raw.githubusercontent.com/Miqyas-Lab/job-trials/main/findings/frontdesk-v2/failures.jsonl"}]}
    return (lang, path, title, desc, body, alt, ld)


def tools(trials, pages, lang: str) -> tuple:
    if lang == "ar":
        items = [("أداة الرموز", "قسّم نصًا عربيًا عبر عدة مقسّمات رموز، وقارن عدد الرموز بالعربية والإنجليزية.", "/tokenizer/"),
                 ("حاسبة التكلفة", "قارن تكلفة المحادثات العربية شهريًا على واجهة برمجية أو بطاقة مستأجرة أو جهاز تملكه، بأرقام قسناها.", "/calculator/"),
                 ("المعجم", "عشرة مصطلحات على طريق واحد، من سؤالك إلى إجابة النموذج.", "/glossary/")]
        h, open_l = intro("الأدوات", "أدوات صغيرة تعمل في المتصفح، بلا حساب ولا إرسال لنصك إلى أي خادم."), "افتح"
        title, desc, path, alt = ("الأدوات: أداة الرموز وحاسبة التكلفة والمعجم · مختبر مقياس",
                                  "أدوات مختبر مقياس: أداة لمقارنة رموز العربية والإنجليزية، وحاسبة لتكلفة التشغيل المحلي، ومعجم للمصطلحات.",
                                  "/tools/", "/en/tools/")
    else:
        items = [("Tokenizer", "Split an Arabic text with several tokenizers and compare token counts in Arabic and English.", "/tokenizer/"),
                 ("Cost calculator", "Compare the monthly cost of Arabic conversations on an API, a rented GPU or your own machine, from numbers we measured.", "/en/calculator/"),
                 ("Glossary", "Ten terms along one path, from your question to the model's answer.", "/glossary/")]
        h, open_l = intro("Tools", "Small tools that run in your browser, with no account and without sending your text to any server. "
                          "The tokenizer and the glossary are in Arabic."), "Open"
        title, desc, path, alt = ("Tools: tokenizer, cost calculator and glossary · Miqyas Lab",
                                  "Miqyas Lab tools: compare Arabic and English token counts, estimate local-hosting cost, and read the glossary.",
                                  "/en/tools/", "/tools/")
    cards = "".join(f'<div class="mq-card" style="padding:24px;display:flex;flex-direction:column"><h3>{a}</h3>'
                    f'<p style="margin:10px 0 20px;font-size:16px;line-height:1.7;color:#3A3F47;flex:1">{b}</p>'
                    f'<a class="mq-btn-line" style="align-self:flex-start" href="{c}">{open_l}'
                    f'{" (Arabic)" if lang == "en" and not c.startswith("/en/") else ""}</a></div>' for a, b, c in items)
    body = f'<main>\n  {h}\n  <section class="mq-band"><div class="mq-wrap mq-grid" style="padding-top:40px;padding-bottom:56px">{cards}</div></section>\n</main>'
    return (lang, path, title, desc, body, alt, None)


def card(title, text):
    return (f'<div class="mq-card" style="padding:24px"><h3>{title}</h3>'
            f'<p style="margin:10px 0 0;font-size:16px;line-height:1.75;color:#3A3F47">{text}</p></div>')


def repo_bibtex(pages) -> str:
    r = pages["release"]
    return ("@software{miqyaslab_job_trials_2026,\n  title     = {Miqyas Lab — Miqyas Job Trials (jt-02)},\n"
            "  author    = {{Miqyas Lab}},\n  year      = {2026},\n"
            f"  version   = {{{r['tag']}}},\n  doi       = {{{r['doi']}}},\n  url       = {{{GITHUB}}}\n}}")


def independence(trials, pages, lang: str) -> tuple:
    na = pages["non_affiliation"][lang]
    if lang == "ar":
        body = f"""<main>
  {intro("الاستقلالية والتمويل", "مختبر مقياس مختبر مستقل. القواعد أدناه تنطبق على كل مختبر وكل نموذج، ولا يغيّرها أي داعم.")}
  <section class="mq-band"><div class="mq-wrap mq-grid" style="padding-top:40px;padding-bottom:40px">
    {card("استقلال مالي عن المختبرات", "لا نقبل أي مال نقدي من مختبر تُختبر نماذجه هنا، ولا أي دعم مشروط باختبار نموذج أو الترويج له.")}
    {card("كل دعم معلن", 'قد نقبل رصيدًا سحابيًا أو عتادًا أو خدمات من أي جهة. كل دعم قيمته <span class="mq-n">50</span> دولارًا أو أكثر يُعلن هنا وفي صفحة كل تجربة يمسّها، باسم الجهة ونوع الدعم.')}
    {card("القواعد نفسها للجميع", "لا أحد يدفع ليظهر في أي مقارنة، وقواعد الاطلاع المسبق أدناه واحدة لكل المختبرات.")}
  </div></section>
  <section class="mq-wrap mq-prose mq-read">
    <h2 class="mq-h2">الاطلاع المسبق قبل النشر</h2>
    <p>قبل نشر تجربة عمل، أو دراسة معمّقة لنموذج واحد وعدنا بها، نرسل المسودة إلى المختبر قبل خمسة أيام عمل إن كانت لدينا جهة اتصال فيه، لتصحيح أخطاء الوقائع أو الإعداد فقط. لا يحق له منع النشر ولا تأخيره، وكل تصحيح يُسجَّل علنًا.</p>
    <p>التجارب السريعة التي تُنشر يوم صدور النموذج لا تمر باطلاع مسبق؛ أي خطأ فيها يُصحَّح بعد النشر علنًا، وقد نعيد تشغيلها.</p>
    <p>كيف نصحّح الأخطاء في التجارب المنشورة: <a href="/errata/">سياسة التصحيح</a>.</p>
    <h2 class="mq-h2" style="margin-top:36px">ما لا يستطيع الداعم فعله</h2>
    <p>لا يحق لأي داعم اختيار النتائج، أو منع نشر نتيجة سلبية، أو شراء ترتيب في أي مقارنة. البروتوكول يُسجَّل في git قبل التشغيل، والمخرجات الخام تُنشر كاملة، فالدعم لا يغيّر ما يُقاس ولا كيف يُقاس.</p>
    <h2 class="mq-h2" style="margin-top:36px">العتاد</h2>
    <p>كل صفحة تجربة تذكر الجهاز الذي شُغّلت عليه: نوع البطاقة أو الجهاز، ومزوّد الحوسبة إن كان مستأجرًا. الدعم المتلقّى بكل أنواعه في الجدول أدناه.</p>
    <h2 class="mq-h2" style="margin-top:36px">العمل الاستشاري</h2>
    <p>قد نقدّم أعمالًا استشارية مدفوعة في نشر النماذج العربية. هذه الأعمال منفصلة عن المقارنات العامة المنشورة هنا، ولا تُستخدم بياناتها فيها. أي تجربة عامة تتناول نموذجًا لعميل استشاري تُعلن ذلك في مقدمتها.</p>
    <h2 class="mq-h2" style="margin-top:36px">الدعم المتلقّى</h2>
    <div class="mq-scroll"><table class="mq-tbl"><thead><tr><th>السنة</th><th>الجهة ونوع الدعم</th></tr></thead>
    <tbody><tr><td><span class="mq-n">2026</span></td><td>RunPod: رصيد سحابي ترويجي بقيمة <span class="mq-n">5</span> دولارات، غير مرتبط بأي نموذج أو تجربة.</td></tr></tbody></table></div>
    <h2 class="mq-h2" style="margin-top:36px">للاستشهاد</h2>
    <p>كل صفحة تجربة تحمل نص استشهاد خاصًا بها (BibTeX). للاستشهاد بالمستودع كله، الإصدار المؤرشف على Zenodo: {doi_link(pages)}</p>
    <pre dir="ltr" class="mq-cite-box">{esc(repo_bibtex(pages))}</pre>
    <h2 class="mq-h2" style="margin-top:36px">لا صلة لنا بجهات أخرى</h2>
    <p>{esc(na)}</p>
    <p class="mq-dim" style="margin-top:24px">كل تعديل على هذه الصفحة مؤرخ ومحفوظ في <a href="{GITHUB}/commits/main/independence">سجل git العام</a>.</p>
  </section>
</main>"""
        title = "الاستقلالية والتمويل والاستشهاد · مختبر مقياس"
        desc = "قواعد مختبر مقياس في التمويل والاستقلالية والاطلاع المسبق قبل النشر، والدعم المتلقّى، وكيفية الاستشهاد بالتجارب."
        path, alt = "/independence/", "/en/independence/"
    else:
        body = f"""<main>
  {intro("Independence and funding", "Miqyas Lab is an independent lab. The rules below apply to every lab and every model, and no supporter can change them.")}
  <section class="mq-band"><div class="mq-wrap mq-grid" style="padding-top:40px;padding-bottom:40px">
    {card("Financially independent of labs", "We accept no cash from any lab whose models are tested here, and no support conditional on testing or promoting a model.")}
    {card("All support disclosed", 'We may accept cloud credit, hardware or services from anyone. Any support worth <span class="mq-n">USD 50</span> or more is disclosed here and on the page of every trial it touches, with the giver and the kind of support.')}
    {card("The same rules for everyone", "Nobody pays to appear in any comparison, and the preview rules below are the same for every lab.")}
  </div></section>
  <section class="mq-wrap mq-prose mq-read">
    <h2 class="mq-h2">Preview before publication</h2>
    <p>Before we publish a Job Trial, or a single-model deep dive we promised, we send the draft to the lab five working days ahead when we have a contact there, for factual or setup errors only. The lab cannot veto or delay publication, and every correction is logged publicly.</p>
    <p>Quick Trials published on a model's release day get no preview; any error in them is corrected publicly after publication, and we may re-run them.</p>
    <p>How we correct errors in published trials: <a href="/en/errata/">the errata policy</a>.</p>
    <h2 class="mq-h2" style="margin-top:36px">What a supporter cannot do</h2>
    <p>No supporter can choose results, stop a negative result from being published or buy a place in any comparison. The protocol is committed to git before the run and the raw outputs are published in full, so support changes neither what is measured nor how.</p>
    <h2 class="mq-h2" style="margin-top:36px">Compute</h2>
    <p>Every trial page names the machine it ran on: the GPU or computer model, and the compute provider when it was rented. Support of every kind that we received is in the table below.</p>
    <h2 class="mq-h2" style="margin-top:36px">Advisory work</h2>
    <p>We may do paid advisory work on deploying Arabic models. That work is separate from the public comparisons published here, and its data is not used in them. Any public trial that covers a model of an advisory client says so at the top.</p>
    <h2 class="mq-h2" style="margin-top:36px">Support received</h2>
    <div class="mq-scroll"><table class="mq-tbl"><thead><tr><th>Year</th><th>Giver and kind of support</th></tr></thead>
    <tbody><tr><td><span class="mq-n">2026</span></td><td>RunPod: promotional cloud credit worth <span class="mq-n">USD 5</span>, tied to no model or trial.</td></tr></tbody></table></div>
    <h2 class="mq-h2" style="margin-top:36px">How to cite</h2>
    <p>Every trial page carries its own citation (BibTeX). To cite the whole repository, use the release archived on Zenodo: {doi_link(pages)}</p>
    <pre dir="ltr" class="mq-cite-box">{esc(repo_bibtex(pages))}</pre>
    <h2 class="mq-h2" style="margin-top:36px">Not affiliated</h2>
    <p>{esc(na)}</p>
    <p class="mq-dim" style="margin-top:24px">Every change to this page is dated and kept in the <a href="{GITHUB}/commits/main/independence">public git history</a>.</p>
  </section>
</main>"""
        title = "Independence, funding and how to cite · Miqyas Lab"
        desc = "Miqyas Lab's rules on funding, independence and pre-publication previews, the support it has received, and how to cite its trials."
        path, alt = "/en/independence/", "/independence/"
    return (lang, path, title, desc, body, alt, None)


def about(trials, pages, lang: str) -> tuple:
    na = pages["non_affiliation"][lang]
    if lang == "ar":
        body = f"""<main>
  {intro("عن مختبر مقياس", "مختبر مقياس مختبر مستقل يختبر أداء نماذج الذكاء الاصطناعي في حالات استخدام عربية، ثم يساعد المؤسسات على فهمها وتشغيلها على أجهزتها.")}
  <section class="mq-wrap mq-prose mq-read">
    <p>نضع النموذج في وظيفة حقيقية، مثل استقبال عيادة على واتساب، بحالات مكتوبة مسبقًا ومحادثات كاملة، ثم ننشر الأرقام وكل محادثة. برنامج التجارب اسمه «تجارب العمل» (<span lang="en" dir="ltr">Miqyas Job Trials</span>)، وبيانات الإخفاقات في «أطلس الإخفاقات» (<span lang="en" dir="ltr">Miqyas Failure Atlas</span>).</p>
    <p><a href="/benchmarks/">التجارب</a> · <a href="/standard/">المعيار</a> · <a href="/independence/">الاستقلالية</a> · <a href="/contact/">تواصل</a></p>
    <h2 class="mq-h2" style="margin-top:32px">لا صلة لنا بجهات أخرى</h2>
    <p>{esc(na)}</p>
  </section>
</main>"""
        title, desc, path, alt = ("عن مختبر مقياس (Miqyas Lab) · مختبر مقياس",
                                  "من هو مختبر مقياس: مختبر مستقل يختبر أداء نماذج الذكاء الاصطناعي في حالات استخدام عربية، ولا صلة له بجهات أخرى تحمل الاسم نفسه.",
                                  "/about/", "/en/about/")
    else:
        body = f"""<main>
  {intro("About Miqyas Lab", "Miqyas Lab is an independent lab that tests how AI models perform in Arabic use cases, then helps organisations understand them and run them on their own machines.")}
  <section class="mq-wrap mq-prose mq-read">
    <p>We put a model in a real job, such as a clinic's WhatsApp front desk, with scenarios written in advance and complete conversations, then publish the numbers and every conversation. The trial programme is Miqyas Job Trials; the failure data is the Miqyas Failure Atlas.</p>
    <p><a href="/en/benchmarks/">Benchmarks</a> · <a href="/en/standard/">The standard</a> · <a href="/en/independence/">Independence</a> · <a href="/en/contact/">Contact</a></p>
    <h2 class="mq-h2" style="margin-top:32px">Not affiliated</h2>
    <p>{esc(na)}</p>
  </section>
</main>"""
        title, desc, path, alt = ("About Miqyas Lab (مختبر مقياس) · Miqyas Lab",
                                  "Who Miqyas Lab is: an independent lab that tests how AI models perform in Arabic use cases, not affiliated with other organisations of a similar name.",
                                  "/en/about/", "/about/")
    return (lang, path, title, desc, body, alt, {"@context": "https://schema.org", "@type": "AboutPage", "url": SITE + path,
                                                 "mainEntity": org()})


def route(title, text, btn, href):
    return (f'<div class="mq-card" style="padding:24px;display:flex;flex-direction:column"><h3>{title}</h3>'
            f'<p style="margin:10px 0 20px;font-size:16px;line-height:1.75;color:#3A3F47;flex:1">{text}</p>'
            f'<a class="mq-btn" style="align-self:flex-start" href="{href}">{btn}</a></div>')


def contact(trials, pages, lang: str) -> tuple:
    subj = "%D9%85%D8%B3%D8%A7%D8%B9%D8%AF%D8%A9%20%D9%81%D9%8A%20%D8%AA%D8%B4%D8%BA%D9%8A%D9%84%20%D9%86%D9%85%D9%88%D8%B0%D8%AC%20%D9%85%D8%AD%D9%84%D9%8A"
    if lang == "ar":
        cards = (route("مؤسسة تريد تشغيل ذكاء اصطناعي محلي", "عيادة أو بنك أو جهة حكومية. نساعد في اختيار النموذج المناسب لعملك، وتشغيله على أجهزتك، وتدريب فريقك عليه.", "راسلنا", f"mailto:{EMAIL}?subject={subj}")
                 + route("مختبر أو مطوّر يريد اختبار نموذج", "اطلب اختبار نموذجك علنًا على GitHub. نختبر بالقواعد نفسها لكل النماذج، ولا نقبل مالًا من مختبر نختبر نماذجه.", "اطلب اختبارًا", f"{GITHUB}/issues/new?title=Model%20test%20request%3A%20")
                 + route("صحافة وباحثون", "للأسئلة عن تجاربنا وبياناتنا، أو لطلب تعليق على نتيجة منشورة.", "راسلنا", f"mailto:{EMAIL}"))
        h, direct = intro("تواصل معنا", "اختر ما يناسب طلبك. نرد على كل رسالة، ولا نشارك عنوانك مع أي جهة."), "البريد المباشر"
        title, desc, path, alt = ("تواصل مع مختبر مقياس · مختبر مقياس",
                                  "تواصل مع مختبر مقياس: تشغيل ذكاء اصطناعي محلي، أو طلب اختبار نموذج، أو أسئلة صحفية وبحثية.",
                                  "/contact/", "/en/contact/")
    else:
        cards = (route("An organisation that wants local AI", "A clinic, a bank or a government body. We help choose the right model for your work, run it on your machines and train your team.", "Email us", f"mailto:{EMAIL}")
                 + route("A lab or developer with a model to test", "Request a public test of your model on GitHub. We test every model by the same rules and accept no money from labs whose models we test.", "Request a test", f"{GITHUB}/issues/new?title=Model%20test%20request%3A%20")
                 + route("Press and researchers", "Questions about our trials and data, or a comment on a published result.", "Email us", f"mailto:{EMAIL}"))
        h, direct = intro("Contact", "Pick the route that fits. We answer every message and never share your address."), "Direct email"
        title, desc, path, alt = ("Contact Miqyas Lab · Miqyas Lab",
                                  "Contact Miqyas Lab: running AI on your own machines, requesting a model test, or press and research questions.",
                                  "/en/contact/", "/contact/")
    body = (f'<main>\n  {h}\n  <section class="mq-band"><div class="mq-wrap mq-grid" style="padding-top:40px;padding-bottom:56px">{cards}</div></section>\n'
            f'  <section class="mq-wrap" style="padding-top:28px;padding-bottom:48px"><p class="mq-dim">{direct}: <a href="mailto:{EMAIL}" class="mq-n">{EMAIL}</a></p></section>\n</main>')
    return (lang, path, title, desc, body, alt, None)


def ar_standard(trials, pages) -> tuple:
    """The Arabic page of the Job Trial Standard, from docs/job_trial_standard_ar.md (a summary; the English text is
    the reference). Until 17 Dec this address held the first measurements, now at /bench/ (builder fault)."""
    src = gate3_date((ROOT / "docs/job_trial_standard_ar.md").read_text(encoding="utf-8"), pages, "ar")
    first, rest = src.split("\n", 1)
    h1 = first.lstrip("# ").strip()
    body = f"""<main>
  <div class="mq-wrap"><div class="mq-hero"><h1 class="mq-h1">{esc(h1)}</h1></div></div>
  <div class="mq-wrap" style="padding-top:28px"><p class="mq-dim">ملخص عربي للمعيار من <a href="{GITHUB}/blob/main/docs/job_trial_standard_ar.md" dir="ltr">docs/job_trial_standard_ar.md</a>. النص الكامل بالإنجليزية هو المرجع: <a href="/en/standard/" hreflang="en" dir="ltr">The Miqyas Job Trial Standard</a>.</p></div>
  <section class="mq-wrap mq-prose" style="padding-bottom:56px">
{md(rest)}
  </section>
</main>"""
    return ("ar", "/standard/", "معيار تجارب العمل · مختبر مقياس",
            "معيار تجارب العمل في مختبر مقياس: ما يجب أن تفي به كل تجربة قبل التشغيل وبعده، من التسجيل المسبق إلى النشر الكامل.",
            body, "/en/standard/", None)


def en_standard(trials, pages) -> tuple:
    src = gate3_date((ROOT / "docs/job_trial_standard.md").read_text(encoding="utf-8"), pages)
    first, rest = src.split("\n", 1)
    h1 = first.lstrip("# ").strip()
    body = f"""<main>
  <div class="mq-wrap mq-en"><div class="mq-hero"><h1 class="mq-h1">{esc(h1)}</h1></div></div>
  <div class="mq-wrap mq-en" style="padding-top:28px"><p class="mq-dim">The English text of the standard, from <a href="{GITHUB}/blob/main/docs/job_trial_standard.md">docs/job_trial_standard.md</a>. An Arabic summary is at <a href="/standard/" hreflang="ar">{SITE}/standard/</a>. Errors in published trials are corrected under the <a href="/en/errata/">errata policy</a>.</p></div>
  <section class="mq-wrap mq-en mq-prose" style="padding-bottom:56px">
{md(rest)}
  </section>
</main>"""
    title = "The Job Trial Standard (Miqyas Job Trials) · Miqyas Lab"
    desc = "The Miqyas Lab Job Trial Standard: what every trial must do before and after it runs, from pre-registration and private test sets to full publication."
    return ("en", "/en/standard/", title, desc, body, "/standard/", None)


def errata(trials, pages, lang: str) -> tuple:
    """CSO-ADR-005 (4): the errata policy from docs/errata_policy.md; the English page in full, the Arabic page its
    Arabic summary, both read from the one file."""
    src = (ROOT / "docs/errata_policy.md").read_text(encoding="utf-8")
    en, ar = src.split("\n---\n", 1)
    first, rest = en.split("\n", 1)
    srcl = f'<a href="{GITHUB}/blob/main/docs/errata_policy.md">docs/errata_policy.md</a>'
    hist = f'{GITHUB}/commits/main/docs/errata_policy.md'
    if lang == "ar":
        summary = " ".join(re.sub(r"^\*\*ملخص بالعربية\.\*\*", "", ar.strip()).split())
        lead, more = summary.split(". ", 1)
        body = f"""<main>
  {intro("سياسة التصحيح", esc(lead) + ".")}
  {errata_block(pages, "ar")}
  <section class="mq-wrap mq-prose mq-read">
    <p>{esc(more)}</p>
    <p>النص الكامل للسياسة بالإنجليزية: <a href="/en/errata/" hreflang="en" dir="ltr">Errata policy</a>، ومصدرها في المستودع <a href="{GITHUB}/blob/main/docs/errata_policy.md" dir="ltr">docs/errata_policy.md</a>.</p>
    <p class="mq-dim" style="margin-top:24px">كل تعديل على هذه السياسة مؤرخ ومحفوظ في <a href="{hist}">سجل git العام</a>.</p>
  </section>
</main>"""
        return ("ar", "/errata/", "سياسة التصحيح · مختبر مقياس",
                "كيف يصحّح مختبر مقياس الأخطاء في تجاربه المنشورة: ما يُصحَّح، وكيف يُرسَل البلاغ، وكيف يُنشر التصحيح.",
                body, "/en/errata/", None)
    h1 = first.lstrip("# ").split(" · ")[0].strip()
    body = f"""<main>
  <div class="mq-wrap mq-en"><div class="mq-hero"><h1 class="mq-h1">{esc(h1)}</h1></div></div>
  <div class="mq-wrap mq-en" style="padding-top:28px"><p class="mq-dim">From {srcl}. The Arabic summary is at <a href="/errata/" hreflang="ar">{SITE}/errata/</a>.</p></div>
  {errata_block(pages, "en")}
  <section class="mq-wrap mq-en mq-prose" style="padding-bottom:56px">
{md(rest)}
  </section>
</main>"""
    return ("en", "/en/errata/", "Errata policy · Miqyas Lab",
            "How Miqyas Lab corrects errors in its published trials: what we correct, how to report an error, and how a correction is published.",
            body, "/errata/", None)


def calculator(trials, pages, lang: str) -> tuple:
    """CSO-ADR-007: the cost calculator from data/calculator.json, the same page in Arabic and English. Everything
    measured is printed from the data file; the browser only does the arithmetic (assets/pages/calc-math.js)."""
    d = json.loads((ROOT / "data/calculator.json").read_text(encoding="utf-8"))
    ar = lang == "ar"
    L = (lambda a, e: a if ar else e)
    n = lambda v, nd=None: f'<span class="mq-n">{v:,}</span>' if nd is None else f'<span class="mq-n">{v:,.{nd}f}</span>'
    api0, models = d["api"][0], d["local"]["models"]
    rental = d["local"]["rental"]
    typ = d["job"]["typical_conversation"]
    cached = max(a["mean"]["cached_tokens"] / a["mean"]["input_tokens"] for a in d["api"])
    cached_pct = math.ceil(100 * cached)
    jt = "/findings/jt02-riyadh-stage2/" if ar else "/en/findings/jt02-riyadh-stage2/"

    def field(fid, label, value="", step="any", hint="", placeholder=""):
        v = f' value="{value}"' if value != "" else ""
        ph = f' placeholder="{esc(placeholder)}"' if placeholder else ""
        h = f'<small class="mq-dim">{hint}</small>' if hint else ""
        return (f'<label class="mq-field" for="{fid}"><span>{label}</span>'
                f'<input id="{fid}" type="number" min="0" step="{step}" inputmode="decimal"{v}{ph} dir="ltr">{h}</label>')

    def select(fid, label, options, chosen):
        opts = "".join(f'<option value="{k}"{" selected" if k == chosen else ""}>{esc(t)}</option>' for k, t in options)
        return f'<label class="mq-field" for="{fid}"><span>{label}</span><select id="{fid}">{opts}</select></label>'

    def out(oid, label, numeric=True):
        return f'<div class="mq-out"><span>{label}</span><strong id="{oid}"{" class=mq-n" if numeric else ""}>—</strong></div>'

    api_opts = [(a["key"], f'{a["provider"]} {a["model_id"]}') for a in d["api"]]
    model_opts = [(m["key"], m["name"]) for m in models]
    mach = d["machines"]
    machine_opts = [("rtx4090", mach["rtx4090"]["name"]), ("mac_m4_32gb", mach["mac_m4_32gb"]["name"]),
                    ("custom", L("جهاز آخر (أدخل أرقامه)", "Other machine (enter its numbers)"))]
    p0 = api0["prices_usd_per_mtok"]
    usd_m = L("دولار لكل مليون رمز", "US dollars per million tokens")
    if rental["what"] != "RunPod Secure Cloud on-demand, RTX 4090, compute only":
        raise ValueError("the rental changed: update the calculator's sentence about it")
    rent_what = L("السعر المعلن لاستئجار بطاقة RTX 4090 عند الطلب على RunPod Secure Cloud، للحوسبة فقط",
                  "Published on-demand rate for an RTX 4090 on RunPod Secure Cloud, compute only")

    card_api = (f'<div class="mq-card mq-calc-card"><h3>{L("واجهة برمجية", "An API")}</h3>'
                f'<p class="mq-sub">{L("الأسعار المعلنة كما قرأناها في", "Published prices as read on")} <span class="mq-n">{api0["prices_read"]}</span>{L("؛ ", "; ")}'
                f'{L("غيّرها إن تغيّرت.", "change them if they have changed.")}</p>'
                + select("api-model", L("النموذج (كما اختُبر)", "Model (as tested)"), api_opts, api0["key"])
                + field("api-in", L("سعر الإدخال", "Input price"), p0["in"], hint=usd_m)
                + field("api-cached", L("سعر الإدخال المخزّن مؤقتًا", "Cached input price"), p0["cached"], hint=usd_m)
                + field("api-out", L("سعر الإخراج (يشمل رموز التفكير)", "Output price (thinking tokens included)"), p0["out"], hint=usd_m)
                + '<div class="mq-outs">' + out("api-monthly", L("التكلفة الشهرية", "Monthly cost"))
                + out("api-perconv", L("متوسط تكلفة المحادثة", "Mean cost per conversation"))
                + out("api-typical", L("محادثة نموذجية (الوسيط)", "Typical conversation (median)"))
                + out("api-percompleted", L("تكلفة المحادثة المكتملة", "Cost per completed conversation")) + "</div></div>")

    card_rent = (f'<div class="mq-card mq-calc-card"><h3>{L("بطاقة RTX 4090 مستأجرة", "A rented RTX 4090")}</h3>'
                 f'<p class="mq-sub">{rent_what}{L("، ", ", ")}{L("قرأناه في", "read on")} <span class="mq-n">{rental["read"]}</span>.</p>'
                 + select("rent-model", L("النموذج المفتوح", "Open model"), model_opts, models[0]["key"])
                 + field("rent-rate", L("سعر الساعة", "Hourly rate"), rental["usd_per_hour"], hint=L("دولار لكل ساعة", "US dollars per hour"))
                 + '<div class="mq-outs">' + out("rent-machines", L("البطاقات المطلوبة", "GPUs needed"), False)
                 + out("rent-alwayson", L("إيجار دائم شهريًا (للردود الحية)", "Always-on rental a month (for live replies)"))
                 + out("rent-floor", L("حد الحوسبة الفعلية الأدنى (نظري)", "Active-compute floor (theoretical)"))
                 + out("rent-percompleted", L("تكلفة المحادثة المكتملة (إيجار دائم)", "Cost per completed conversation (always-on)")) + "</div></div>")

    card_own = (f'<div class="mq-card mq-calc-card"><h3>{L("جهاز تملكه", "A machine you own")}</h3>'
                f'<p class="mq-sub">{L("سعر الجهاز والكهرباء والصيانة من عندك؛ السعة من قياسنا.", "The machine price, electricity and maintenance are yours; the capacity is what we measured.")}</p>'
                + select("own-machine", L("الجهاز", "Machine"), machine_opts, "mac_m4_32gb")
                + select("own-model", L("النموذج المفتوح", "Open model"), model_opts, models[0]["key"])
                + f'<div id="own-cap-row" hidden>{field("own-cap", L("محادثات في الساعة على هذا الجهاز", "Conversations an hour on this machine"), step="1")}</div>'
                + field("own-price", L("سعر الجهاز", "Machine price"), hint=L("دولار، للجهاز الواحد", "US dollars, per machine"))
                + field("own-months", L("فترة الإهلاك", "Depreciation period"), 36, step="1", hint=L("بالأشهر؛ افتراض قابل للتعديل", "months; an editable assumption"))
                + field("own-watts", L("استهلاك الجهاز", "Power draw"), hint=L("واط أثناء العمل", "watts while running"))
                + field("own-kwh", L("سعر الكهرباء", "Electricity price"), hint=L("دولار لكل كيلوواط ساعة", "US dollars per kWh"))
                + field("own-mhours", L("ساعات الصيانة شهريًا", "Maintenance hours a month"))
                + field("own-mrate", L("تكلفة ساعة الصيانة", "Cost of a maintenance hour"), hint=L("دولار", "US dollars"))
                + '<p id="own-status" class="mq-status" role="status"></p>'
                + '<div class="mq-outs">' + out("own-machines", L("الأجهزة المطلوبة", "Machines needed"), False)
                + out("own-monthly", L("التكلفة الشهرية", "Monthly cost"))
                + out("own-percompleted", L("تكلفة المحادثة المكتملة", "Cost per completed conversation")) + "</div></div>")

    # the measured inputs, printed from the data file
    api_rows = "".join(
        f'<tr><td>{esc(a["provider"])} <code class="mq-sha">{esc(a["model_id"])}</code></td><td class="mq-num">{n(a["mean"]["input_tokens"], 0)}</td>'
        f'<td class="mq-num">{n(a["mean"]["output_tokens"], 0)}</td><td class="mq-num">{n(a["mean"]["cost_usd"], 4)}</td>'
        f'<td class="mq-num">{n(a["success_pct"], 1)}</td><td class="mq-num">{n(a["conversations"])}</td></tr>' for a in d["api"])
    def mcell(mc):
        if mc["status"] == "measured":
            return (f'{n(mc["active_s_mean"], 2)} {L("ث", "s")} · {n(mc["conversations_per_hour"])} {L("في الساعة", "an hour")}'
                    f' <small class="mq-dim">({n(mc["conversations"])} {L("محادثة", "conversations")})</small>')
        return L("لا يتّسع في ذاكرة 32 غيغابايت", "Does not fit in 32 GB") if mc["status"] == "does_not_fit" else L("لم يُقَس بعد", "Not yet measured")
    loc_rows = "".join(f'<tr><td>{esc(m["name"])}</td><td class="mq-num">{n(m["success_pct"], 1)}</td>'
                       f'<td>{mcell(m["machines"]["rtx4090"])}</td><td>{mcell(m["machines"]["mac_m4_32gb"])}</td></tr>' for m in models)
    th = lambda *cols: "<thead><tr>" + "".join(f"<th{' class=mq-num' if i else ''}>{c}</th>" for i, c in enumerate(cols)) + "</tr></thead>"
    measured = (f'<h2 class="mq-h2">{L("الأرقام المقيسة التي تستخدمها الحاسبة", "The measured numbers the calculator uses")}</h2>'
                f'<p>{L("متوسط المحادثة على الحالات العامة، إعداد أداة التاريخ، المحاولات الرئيسية.", "Mean conversation, public scenarios, date-tool setup, main runs.")}</p>'
                f'<div class="mq-scroll"><table class="mq-tbl">'
                + th(L("الواجهة البرمجية", "API model"), L("رموز إدخال", "Input tokens"), L("رموز إخراج", "Output tokens"),
                     L("تكلفة المحادثة (دولار)", "Cost per conversation (US dollars)"), L("مكتملة (%)", "Completed (%)"), L("محادثات", "Conversations"))
                + f"<tbody>{api_rows}</tbody></table></div>"
                f'<div class="mq-scroll" style="margin-top:20px"><table class="mq-tbl">'
                + "<thead><tr>" + f'<th>{L("النموذج المفتوح", "Open model")}</th><th class="mq-num">{L("مكتملة (%)", "Completed (%)")}</th>'
                f'<th>{L("RTX 4090: ثوانٍ فعلية للمحادثة · السعة", "RTX 4090: active seconds per conversation · capacity")}</th>'
                f'<th>{L("Mac mini M4، 32 غيغابايت", "Mac mini M4, 32 GB")}</th></tr></thead>'
                + f"<tbody>{loc_rows}</tbody></table></div>")

    if ar:
        h1, lead = "حاسبة التكلفة", (
            f'كم تكلّف محادثات عمل بالعربية كل شهر على واجهة برمجية، أو على بطاقة مستأجرة، أو على جهاز تملكه؟ الأرقام من تجربة العمل #2: '
            f'استقبال واتساب لعيادة أسنان في الرياض. المحادثة النموذجية فيها {n(typ["patient_messages"], 0)} رسائل من المريض و{n(typ["patient_words"], 0)} كلمة، '
            f'لكن النموذج يُعاد إرسال تعليماته وأدواته وسياقه في كل خطوة، فتُحسب آلاف الرموز. آخر تحديث للبيانات: <span class="mq-n">{d["updated"]}</span>.')
        notes = [
            f'لم نستخدم التخزين المؤقت للطلبات في jt-02؛ خزّن مزوّدان جزءًا صغيرًا تلقائيًا (أقل من {n(cached_pct)}٪ من رموز الإدخال). مع إعداده قد تنخفض تكلفة الإدخال المتكرر كثيرًا.',
            f'تكلفة المحادثة المكتملة تستخدم نسب النجاح المسجّلة مسبقًا بمصحّح score_v2 على الحالات العامة. جدول الحساسية ونتائج الحالات المختومة للنماذج المفتوحة في <a href="{jt}">صفحة jt-02</a>.',
            'عدد الأجهزة محسوب على تشغيل متواصل على مدار الساعة، وهذا سقف: حركة العيادة الحقيقية تتجمّع في ساعات الذروة، فقد تحتاج أجهزة أكثر.',
            'حد الحوسبة الفعلية يحسب الثواني التي يجيب فيها النموذج فقط: حد أدنى نظري لخدمة تُدفع بالاستخدام، لا فاتورة خادم يعمل دائمًا.',
            'قسنا محادثة واحدة في كل مرة؛ الخادم الذي يخدم عدة محادثات معًا يخدم أكثر.',
            'غالبًا ما تكون السيادة على البيانات هي الدافع الحقيقي للتشغيل المحلي، لا التكلفة وحدها. حتى لو كانت الواجهة البرمجية أرخص شهريًا، قد يبقى التشغيل المحلي هو الخيار الصحيح إن كانت بياناتك لا يجوز أن تغادر جهازك أو بلدك.']
        src = (f'المصدر: <a href="{GITHUB}/blob/main/data/calculator.json">data/calculator.json</a>، يكتبه '
               f'<a href="{GITHUB}/blob/main/scripts/build_calc_data.py">scripts/build_calc_data.py</a> من المحادثات الخام في results/jt02*. '
               'الحاسبة لا تقارن بين الخيارات ولا توصي بأحدها.')
        conv_l, conv_h, notes_h = "المحادثات شهريًا", "عدد المحادثات الكاملة مع العملاء في الشهر", "قبل أن تقرأ النتائج"
        err = "تعذّر تحميل بيانات الحاسبة."
        title = "حاسبة تكلفة المحادثات العربية: واجهة برمجية أو جهاز · مختبر مقياس"
        desc = "احسب تكلفة محادثات عمل عربية شهريًا على واجهة برمجية أو بطاقة مستأجرة أو جهاز تملكه، بأرقام قسناها في تجربة العمل #2."
        path, alt = "/calculator/", "/en/calculator/"
    else:
        h1, lead = "Cost calculator", (
            f'What do work conversations in Arabic cost a month on an API, a rented GPU or a machine you own? The numbers come '
            f'from Job Trial #2, a Riyadh dental clinic\'s WhatsApp front desk. A typical conversation there has {n(typ["patient_messages"], 0)} '
            f'patient messages and {n(typ["patient_words"], 0)} words, but the model\'s instructions, tools and history are sent again at every '
            f'step, so thousands of tokens are billed. Data last updated: <span class="mq-n">{d["updated"]}</span>.')
        notes = [
            f'We did not use prompt caching in jt-02; two providers cached a small part automatically (under {n(cached_pct)}% of input tokens). With caching set up, repeated input can cost much less.',
            f'Cost per completed conversation uses the pre-registered score_v2 rates on the public scenarios. The sensitivity table and the open models\' sealed-set scores are on the <a href="{jt}">jt-02 page</a>.',
            'The machine count assumes round-the-clock use, which is a ceiling: real clinic traffic clusters in peak hours, so you may need more machines.',
            'The active-compute floor counts only the seconds the model is answering: a theoretical lower bound for a pay-per-use service, not an always-on server bill.',
            'We measured one conversation at a time; a server that handles several at once serves more.',
            'Data sovereignty is often the real reason to run locally, not cost alone. Even if an API is cheaper each month, running locally may still be right when your data must not leave your machine or your country.']
        src = (f'Source: <a href="{GITHUB}/blob/main/data/calculator.json">data/calculator.json</a>, written by '
               f'<a href="{GITHUB}/blob/main/scripts/build_calc_data.py">scripts/build_calc_data.py</a> from the raw conversations in results/jt02*. '
               'The calculator does not rank the options or recommend one.')
        conv_l, conv_h, notes_h = "Conversations a month", "complete customer conversations a month", "Before you read the results"
        err = "The calculator data could not be loaded."
        title = "Arabic AI cost calculator: API or your own machine · Miqyas Lab"
        desc = "Estimate the monthly cost of Arabic work conversations on an API, a rented GPU or a machine you own, from numbers measured in Job Trial #2."
        path, alt = "/en/calculator/", "/calculator/"
    cnote = erratum_notes_for("calculator", pages, lang)
    cnote = f'\n  <div class="mq-wrap" style="padding-top:8px">{cnote}</div>' if cnote else ""
    body = f"""<main class="mq-calc">
  {intro(h1, lead)}{cnote}
  <section class="mq-band"><div class="mq-wrap" style="padding-top:32px;padding-bottom:40px">
    <div class="mq-calc-top">{field("conv", conv_l, 3000, step="1", hint=conv_h)}</div>
    <p id="calc-error" class="mq-status" hidden>{err}</p>
    <div class="mq-calc-grid">{card_api}{card_rent}{card_own}</div>
  </div></section>
  <section class="mq-wrap mq-prose" style="padding-top:32px;padding-bottom:16px">
    <h2 class="mq-h2">{notes_h}</h2>
    <ul>{"".join(f"<li>{x}</li>" for x in notes)}</ul>
    {measured}
    <p class="mq-dim" style="margin-top:20px">{src}</p>
  </section>
</main>
<script src="/assets/pages/calc-math.js" defer></script>
<script src="/assets/pages/calc.js" defer></script>"""
    return (lang, path, title, desc, body, alt, None)


# ---------------------------------------------------------------- crawl files

def sitemap(entries: list) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for path, alt, lang, lastmod in entries:
        if path in NOT_LAUNCHED:
            continue
        lines = [f"  <url><loc>{SITE}{path}</loc>" + (f"<lastmod>{lastmod}</lastmod>" if lastmod else "")]
        if alt:
            ar, en = (path, alt) if lang == "ar" else (alt, path)
            lines += [f'    <xhtml:link rel="alternate" hreflang="ar" href="{SITE}{ar}"/>',
                      f'    <xhtml:link rel="alternate" hreflang="en" href="{SITE}{en}"/>',
                      f'    <xhtml:link rel="alternate" hreflang="x-default" href="{SITE}{ar}"/>']
        out.append("\n".join(lines) + "</url>" if len(lines) == 1 else "\n".join(lines) + "\n  </url>")
    return "\n".join(out) + "\n</urlset>\n"


def robots() -> str:
    dis = "".join(f"Disallow: {p}\n" for p in NOT_LAUNCHED)
    note = "# Pages not launched yet stay out of search.\n" if NOT_LAUNCHED else ""
    groups = "".join(f"User-agent: {b}\nAllow: /\n{dis}\n" for b in CRAWLERS)
    return ("# Miqyas Lab (miqyaslab.com): search engines and AI assistants are welcome.\n"
            f"{note}\n{groups}User-agent: *\nAllow: /\n{dis}\nSitemap: {SITE}/sitemap.xml\n")


def llms(trials, pages) -> str:
    r = pages["release"]
    lines = ["# Miqyas Lab (مختبر مقياس)", "",
             "> " + pages["lab"]["description"]["en"] + " " + pages["non_affiliation"]["en"].split(". ", 1)[1], "",
             f"- Benchmarks, every trial in one table: {SITE}/en/benchmarks/ (Arabic: {SITE}/benchmarks/)",
             f"- The Job Trial Standard: {SITE}/en/standard/ (Markdown: {GITHUB}/blob/main/docs/job_trial_standard.md)",
             f"- Miqyas Failure Atlas: {SITE}/en/failure-atlas/ (dataset: {HF}/miqyas-failure-atlas)",
             f"- Independence, funding and how to cite: {SITE}/en/independence/",
             f"- Errata policy, how we correct published trials: {SITE}/en/errata/ (Markdown: {GITHUB}/blob/main/docs/errata_policy.md)",
             f"- Cost calculator (API, rented GPU or own machine, from jt-02 measurements): {SITE}/en/calculator/ (data: {GITHUB}/blob/main/data/calculator.json)",
             f"- Archive: Miqyas Lab — Miqyas Job Trials (jt-02), release {r['tag']}, DOI https://doi.org/{r['doi']}",
             f"- Code and raw data (MIT): {GITHUB}; datasets: {HF}", "", "## Trials (raw JSON: findings/<slug>/results.json in the repository)", ""]
    for t in trials:
        en = f"; English: {SITE}{link_en(t)}" if t.get("en_page") else ""
        lines.append(f"- [{t['id']['en']}: {t['en']['title']}]({SITE}{link_ar(t)}){en}")
    lines += ["", "## Markdown", "",
              f"- Job Trial #2 technical summary: https://raw.githubusercontent.com/Miqyas-Lab/job-trials/main/docs/jt02_technical_summary.md",
              f"- Job Trial Standard: https://raw.githubusercontent.com/Miqyas-Lab/job-trials/main/docs/job_trial_standard.md",
              f"- Errata policy: https://raw.githubusercontent.com/Miqyas-Lab/job-trials/main/docs/errata_policy.md"]
    return "\n".join(lines) + "\n"


def hf_card(trials, pages) -> str:
    """The jt-02 dataset card for Hugging Face (CSO-ADR-006 (5)); Mahmoud uploads it. Numbers read from the results."""
    s1, s2 = (next(t for t in trials if t["slug"] == k) for k in ("jt02-riyadh-stage1", "jt02-riyadh-stage2"))
    plain = lambda h: re.sub(r"<[^>]+>", "", h)
    r = pages["release"]
    rows = []
    for row in s2["table"]["rows"]:
        snap = get(row["snapshot"]) if isinstance(row["snapshot"], str) else ""
        priv = plain(fmt(get(row["priv"]), "pct1")) if row.get("priv") else "not run (public only)"
        rows.append(f"| {row['name']} | `{snap}` | {plain(fmt(get(row['pub']), 'pct1'))} | {priv} | "
                    f"{plain(fmt(get(row['cost']), 'usd'))} |")
    return f"""---
license: mit
language:
- ar
- en
pretty_name: "Miqyas Lab — Miqyas Job Trials (jt-02)"
tags:
- arabic
- najdi-arabic
- evaluation
- agents
- tool-use
---

# Miqyas Lab — Miqyas Job Trials (jt-02)

Job Trial #2 from [Miqyas Lab](https://miqyaslab.com/en/) (مختبر مقياس), an independent lab that tests how AI
models perform in Arabic use cases and publishes every conversation: open Arabic models as the WhatsApp front
desk of a dental clinic in Riyadh, with patients writing in Najdi Arabic. Numbers only, no verdict.

- Stage 1: {plain(summary(s1, "en"))}
- Stage 2: {plain(summary(s2, "en"))}

## Stage 2 at a glance (date tool)

| Model | Snapshot tested | Public (%) | Private (%) | Cost per correct (US dollars) |
| --- | --- | --- | --- | --- |
{chr(10).join(rows)}

The closed models are a reference only: public scenarios, unranked, no verdict. Open-model cost is active RTX 4090
time at the published hourly rental rate; closed-model cost is published token rates.

## Source

Everything is in [github.com/Miqyas-Lab/job-trials](https://github.com/Miqyas-Lab/job-trials): the registration
(`trials/jt-02-riyadh-clinic.yaml`), the results (`findings/jt02-riyadh-stage1/`, `findings/jt02-riyadh-stage2/`),
the raw runs and scores (`results/jt02*`), the scorer (`scripts/score_v2.py`) and the public scenarios. The private
scenarios stay sealed and are not published. Pages: {SITE}{link_en(s2)} and {SITE}{link_en(s1)}; technical summary:
`docs/jt02_technical_summary.md`.

## Citation

Release {r["tag"]}, archived on Zenodo: https://doi.org/{r["doi"]}

```bibtex
{bibtex(s2, pages)}
```

Miqyas Lab is not affiliated with Miqyas Al Dhad or with Miqyas, the Saudi clothing-sizing company.
"""


def hf_card_rf01(trials, pages) -> str:
    """The rf-01 dataset card (CSO-ADR-013): written into docs/huggingface/ and copied by scripts/build_hf_rf01.py."""
    t = next(t for t in trials if t["slug"] == "rf01-reliability-floor")
    p2 = results(t["slug"])["part2"]
    arms = {"base": "no help", "table": "calendar", "tool": "date tool"}
    iv = lambda x: f'{x["pct"]:.1f} [{x["ci95_pct"][0]:.1f}, {x["ci95_pct"][1]:.1f}]'
    rows = "\n".join(f'| {p["name"]}{" (reference)" if p["reference_only"] else ""} | {arms[p["arm"]]} | {iv(p["pass_k"]["1"])} | '
                     f'{iv(p["pass_k"]["4"])} | {p["flags"]["conversations"]} of {p["conversations"]} |' for p in p2["parts"])
    return f"""---
license: mit
language:
- ar
- en
pretty_name: "Miqyas Lab — Reliability Floor (rf-01)"
tags:
- arabic
- najdi-arabic
- evaluation
- agents
- tool-use
- reliability
configs:
- config_name: conversations
  data_files: conversations.jsonl
- config_name: pass_k
  data_files: pass_k.jsonl
- config_name: flag_review
  data_files: flag_review.jsonl
- config_name: machines
  data_files: machines.jsonl
---

# Miqyas Lab — Reliability Floor (rf-01)

A reliability study from [Miqyas Lab](https://miqyaslab.com/en/) (مختبر مقياس), an independent lab that tests how AI
models perform in Arabic use cases. Numbers only, no verdict.

{re.sub(r"<[^>]+>", "", summary(t, "en"))}

## Results

Success in one conversation and in all four, over 42 public scenarios (%), with 95% intervals from redrawing scenarios:

| Model | Setup | Once | All four times | Conversations with a critical error |
| --- | --- | --- | --- | --- |
{rows}

The closed models are a reference only: date-tool setup, unranked, no verdict.

## What is in it

- `conversations`: {p2["conversations"]:,} conversations, one per row: model, setup, scenario, repeat (5 to 8), the patient's and the
  model's messages, the tool calls with their results, and the score. Patients write in Najdi Arabic and are scripted;
  the clinic is fictional.
- `pass_k`: success in one, two, three and four conversations per model and setup, under both scorers.
- `flag_review`: every critical error the scorer flagged, with the hand review's mark.
- `machines`: the same model on two machines, from figures already published in qt-07 and Job Trial #2.

## Limits

42 public scenarios, one job and one clinic, so the intervals are wide. Conversations in the same repeat start from the
same seeds, which the intervals do not measure. One reviewer from the lab read the critical errors. These scenarios are
public, so a model trained after their publication may have seen them.

## Source

The registration (`trials/rf-01-reliability-floor.yaml`), the raw runs (`results/rf01/`) and the scorer
(`scripts/score_v3.py`) are in [github.com/Miqyas-Lab/job-trials]({GITHUB}). Page: {SITE}{link_en(t)}

## Citation

```bibtex
{bibtex(t, pages)}
```

Miqyas Lab is not affiliated with Miqyas Al Dhad or with Miqyas, the Saudi clothing-sizing company.
"""


# ---------------------------------------------------------------- names

BARE = [(re.compile(r"(?<!مختبر )(?<![؀-ۿ])مقياس(?! الضاد)(?![؀-ۿ])"), "bare مقياس"),
        (re.compile(r"\bMiqyas\b(?! (?:Lab|Job Trials?|Failure Atlas|Al Dhad|Job Trial Standard))(?!-Lab)"), "bare Miqyas"),
        (re.compile(r"Miqyas (?:Lab )?AI\b"), "Miqyas AI")]


def check_names(path: str, text: str):
    """CSO-ADR-006: the title and description never name the lab without "Lab" / «مختبر»."""
    for pat in (r"<title>(.*?)</title>", r'<meta name="description" content="([^"]*)"', r'<meta property="og:title" content="([^"]*)"'):
        for m in re.finditer(pat, text, flags=re.S):
            for rx, what in BARE:
                if rx.search(html.unescape(m.group(1))):
                    raise ValueError(f"{path}: {what} in {m.group(1)!r}")


# ---------------------------------------------------------------- all files

def targets() -> dict[Path, str]:
    trials, pages = trial_list()
    for t in trials:
        run_checks(t, t["slug"])
    out: dict[Path, str] = {}
    entries = []          # (path, alt, lang, lastmod) for the sitemap
    gen = []
    for fn in (home, benchmarks, atlas, tools, independence, about, contact, calculator, errata):
        for lang in ("ar", "en"):
            gen.append(fn(trials, pages, lang))
    gen.append(ar_standard(trials, pages))
    gen.append(en_standard(trials, pages))
    for t in trials:
        if t.get("en_page"):
            gen.append(en_findings(t, trials, pages))
    for lang, path, title, desc, body, alt, ld in gen:
        f = ROOT / path.strip("/") / "index.html" if path != "/" else ROOT / "index.html"
        out[f] = page(lang, path, title, desc, body, alt, ld)
        entries.append((path, alt, lang, None))
    for d, (title, desc, alt) in FRAMED.items():
        path = f"/{d}/"
        f = ROOT / d / "index.html"
        text = relink(framed(f.read_text(encoding="utf-8"), skin=SKIN_PLAIN), path)
        if alt:
            text = re.sub(r'(<a class="mq-lang" href=")[^"]*(")', lambda m: m.group(1) + alt + m.group(2), text, count=1)
        ld = None
        if d == "glossary":
            text, ld = with_terms(text)
        out[f] = set_head(text, head_block("ar", path, title, desc, alt, ld))
        entries.append((path, alt, "ar", None))
    for t in trials:
        f = ROOT / "findings" / t["slug"] / "index.html"
        out[f] = enrich(framed(f.read_text(encoding="utf-8"), skin=SKIN), t, trials, pages)
        entries.append((link_ar(t), link_en(t) if t.get("en_page") else None, "ar", None))
    for d in REDIRECTS:
        new = MOVES[f"/{d}/"]
        out[ROOT / d / "index.html"] = redirect(new)
    for f, text in out.items():
        if f.name == "index.html" and 'http-equiv="refresh"' not in text:
            check_names(str(f.relative_to(ROOT)), text)
    out[ROOT / "404.html"] = not_found()
    token = analytics_token()                          # CSO-ADR-012: cookie-free counts on every page a reader sees
    for f in list(out):
        if f.suffix == ".html":
            out[f] = with_analytics(out[f], token)
    store = ROOT / "site" / "lastmod.json"            # path -> {sha of what a reader sees, the day it last changed}
    old = json.loads(store.read_text(encoding="utf-8")) if store.is_file() else {}
    today = datetime.now(ZoneInfo("Asia/Dubai")).date().isoformat()
    dated, new = [], {}
    for path, alt, lang, _ in entries:
        sha = content_sha(out[ROOT / path.strip("/") / "index.html" if path != "/" else ROOT / "index.html"])
        day = old[path]["date"] if old.get(path, {}).get("sha") == sha else today
        new[path] = {"sha": sha, "date": day}
        dated.append((path, alt, lang, day))
    out[store] = json.dumps(new, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    dated.sort(key=lambda e: (e[0].startswith("/en/"), e[0] != "/", e[0]))
    out[ROOT / "sitemap.xml"] = sitemap(dated)
    out[ROOT / "robots.txt"] = robots()
    out[ROOT / "llms.txt"] = llms(trials, pages)
    out[ROOT / "docs" / "huggingface" / "jt02_dataset_card.md"] = hf_card(trials, pages)
    out[ROOT / "docs" / "huggingface" / "rf01_dataset_card.md"] = hf_card_rf01(trials, pages)
    out[ROOT / "site" / "frame.json"] = json.dumps({"header": HEADER, "footer": FOOTER, "skin": SKIN},
                                                   ensure_ascii=False, indent=1) + "\n"
    return out


def main(argv) -> int:
    bad = []
    for p, text in targets().items():
        if "--check" in argv:
            if not p.is_file() or p.read_text(encoding="utf-8") != text:
                bad.append(str(p.relative_to(ROOT)))
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
    if "--check" in argv:
        print("pages up to date" if not bad else "not up to date: " + ", ".join(bad))
        return 1 if bad else 0
    print("wrote the generated pages, framed and enriched the others, the redirects, sitemap.xml, robots.txt, "
          "llms.txt and site/frame.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
