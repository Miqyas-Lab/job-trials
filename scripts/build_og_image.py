"""python3 scripts/build_og_image.py: draw assets/og/miqyas-lab-1200x630.png, the default social preview image.

Shown when a page without its own scorecard is shared on X, LinkedIn or WhatsApp (og:image and twitter:image, written
by scripts/build_site_pages.py). It uses the site's own stylesheet, fonts, logo and colours (A186) and the home page's
approved words: the heading «مختبر مقياس · Miqyas Lab» and its Arabic and English lines. Needs Chrome and Playwright
(pip install playwright); run it after changing the words or the brand, then rebuild the pages. CSO-ADR-006 hotfix.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "og" / "miqyas-lab-1200x630.png"
W, H = 1200, 630

HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<link rel="stylesheet" href="assets/site.css">
<style>
html,body{margin:0;width:1200px;height:630px;background:var(--mq-paper);overflow:hidden}
.og{box-sizing:border-box;width:1200px;height:630px;padding:56px 72px 40px;display:flex;flex-direction:column}
.og-top{display:flex;justify-content:space-between;align-items:flex-start}
.og-top img{height:72px}
.og-main{flex:1;display:flex;align-items:center;gap:48px}
.og-text{flex:1}
.og h1{margin:0;font-family:var(--mq-serif);font-weight:700;font-size:68px;line-height:1.25;color:var(--mq-ink)}
.og .mq-rule{width:96px;height:4px;margin:26px 0}
.og .ar{margin:0;font-family:var(--mq-sans);font-size:30px;line-height:1.6;color:var(--mq-body)}
.og .en{margin:10px 0 0;font-family:var(--mq-sans);font-size:21px;line-height:1.5;color:var(--mq-dim);direction:ltr;text-align:right}
.og .mq-column{display:block;flex:0 0 40px;height:300px}
.og .mq-column .mq-dot{transform:translateY(140px)}
.og-foot{display:flex;justify-content:space-between;border-top:1px solid var(--mq-rule);padding-top:18px;
  font-family:var(--mq-mono);font-size:20px;color:var(--mq-dim);direction:ltr}
</style></head>
<body><div class="og">
  <div class="og-top"><img src="assets/brand/miqyas-lockup-on-light.svg" alt=""></div>
  <div class="og-main">
    <div class="og-text">
      <h1>مختبر مقياس · Miqyas Lab</h1>
      <div class="mq-rule"></div>
      <p class="ar">مختبر مستقل يختبر نماذج الذكاء الاصطناعي في عمل حقيقي بالعربية، وينشر كل محادثة.</p>
      <p class="en">An independent lab that tests AI models on real work in Arabic and publishes every conversation.</p>
    </div>
    <div class="mq-column" aria-hidden="true"><div class="mq-scale">
      <div class="mq-tick" style="top:10%"></div><div class="mq-tick mq-minor" style="top:27%"></div><div class="mq-tick" style="top:44%"></div>
      <div class="mq-tick mq-minor" style="top:61%"></div><div class="mq-tick" style="top:78%"></div><div class="mq-dot"></div>
    </div></div>
  </div>
  <div class="og-foot"><span>miqyaslab.com</span><span>X @miqyaslab</span></div>
</div></body></html>
"""


def main() -> int:
    from playwright.sync_api import sync_playwright
    tmp = ROOT / ".og_build.html"
    tmp.write_text(HTML, encoding="utf-8")
    try:
        with sync_playwright() as p:
            exe = next((c for c in ("/usr/bin/google-chrome", "/usr/bin/chromium") if Path(c).exists()), None)
            b = p.chromium.launch(**({"executable_path": exe} if exe else {}))
            pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
            pg.goto(tmp.as_uri())
            pg.evaluate("document.fonts.ready")
            pg.wait_for_timeout(300)
            OUT.parent.mkdir(parents=True, exist_ok=True)
            pg.screenshot(path=str(OUT), clip={"x": 0, "y": 0, "width": W, "height": H})
            b.close()
    finally:
        tmp.unlink(missing_ok=True)
    print(f"wrote {OUT.relative_to(ROOT)} ({W}x{H}, {OUT.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
