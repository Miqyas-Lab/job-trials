"""rf-01 findings page (Arabic) and the English details, from results.json: every result on them is read from it.

    python3 findings/rf01-reliability-floor/make_results.py && python3 findings/rf01-reliability-floor/make_page.py
    python3 scripts/build_site_pages.py          (from the repository root)

Writes index.html (title, lead, chart, sections, tables) and page_en.md (the English page's details).
scripts/build_site_pages.py then frames both from site/pages.yaml. Numbers only, no verdict.
"""
import html
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
P1, P2, P3 = R["part1"], R["part2"], R["part3"]
PART = {(p["key"], p["arm"]): p for p in P2["parts"]}
OPEN = [p for p in P2["parts"] if not p["reference_only"]]
REF = [p for p in P2["parts"] if p["reference_only"]]
GH = "https://github.com/Miqyas-Lab/job-trials"
ARM_AR = {"base": "بلا مساعدة", "table": "تقويم", "tool": "أداة"}
ARM_EN = {"base": "No help", "table": "Calendar", "tool": "Date tool"}
NILE, RED, DIM, INK, RULE = "#1F4E8C", "#EB3B2C", "#6E7178", "#12161C", "#D8D5CE"
H1 = "إذا أعدنا كل محادثة أربع مرات، ففي كم محادثة ينجح النموذج فيها كلّها؟"
DASH = ' stroke-dasharray="5 4"'
CASES = {"Waraqa v1 FP16": ('«ورقة» <span dir="ltr">v1 FP16</span>', "Mac mini M4", "AMD EPYC 7571"),
         "Waraqa v1 INT8": ('«ورقة» <span dir="ltr">v1 INT8</span>', "Mac mini M4", "AMD EPYC 7571"),
         "Jais 3 7B, reproduction": ("Jais 3 7B، إعادة التشغيل", "RTX 4090", "RTX 4090"),
         "Fanar 2 27B, reproduction": ("Fanar 2 27B، إعادة التشغيل", "RTX 4090", "RTX 4090"),
         "Jais 3 7B, Tier A": ("Jais 3 7B، على Mac", "Mac mini M4", "RTX 4090")}


def e(s):
    return html.escape(str(s), quote=False)


def f(x):
    s = f"{abs(x):.1f}" if isinstance(x, float) else str(abs(x))
    return ("−" if x < 0 and float(s) else "") + s


def n(x, unit=""):
    return f'<span class="num" dir="ltr">{f(x) if not isinstance(x, str) else x}{unit}</span>'


def ci(c):
    return f'<span class="ci" dir="ltr">[{f(c[0])}, {f(c[1])}]</span>'


def table(head, rows):
    th = "".join(f"<th>{h}</th>" for h in head)
    body = "\n".join("    <tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="scroll">\n<table class="data-table">\n  <thead><tr>{th}</tr></thead>\n  <tbody>\n{body}\n  </tbody>\n</table>\n</div>'


def env(m):
    """One machine as Standard v1.4 lists it: hardware, operating system (or None), runtime."""
    hw = m.get("cpu") if m.get("cpu") else m["gpu"].split(",")[0].replace("NVIDIA GeForce ", "")
    return hw + (f', {m["memory_gib"]} GiB' if m.get("memory_gib") else ""), m["os"], m["runtime"]


def env_rows(missing):
    out, seen = [], set()
    for r in P3["rows"]:
        for m in (r["a"], r["b"]):
            hw, osv, rt = env(m)
            key = (r["source"], r["precision"], hw, osv, rt)
            if key not in seen:
                seen.add(key)
                out.append((r["source"], r["precision"], hw, osv or missing, rt))
    return out


def pk(p, k):
    return p["pass_k"][str(k)]


for _a in ARM_AR:      # the limits section says the two models' intervals overlap in every setup
    for _k in (1, 2, 3, 4):
        _x, _y = (pk(PART[m, _a], _k)["ci95_pct"] for m in ("jais3-7b", "fanar-2-27b"))
        assert _x[0] <= _y[1] and _y[0] <= _x[1], (_a, _k)


def panel(arm):
    """One setup: pass^1 to pass^4 for the two open models; the closed reference dashed, on the date-tool panel only."""
    W, H, L, T, B = 340, 290, 34, 22, 34
    X = lambda k: L + 22 + (k - 1) * (W - L - 56) / 3
    Y = lambda v: T + (100 - v) * (H - T - B) / 100
    o = [f'<svg viewBox="0 0 {W} {H}" width="100%" direction="ltr" role="img" aria-label="{ARM_AR[arm]}: '
         + "، ".join(f"{PART[k, arm]['name']} {pk(PART[k, arm], 1)['pct']}% ← {pk(PART[k, arm], 4)['pct']}%" for k in ("jais3-7b", "fanar-2-27b"))
         + '" font-family="IBM Plex Mono, monospace" font-size="12">']
    for v in (0, 25, 50, 75, 100):
        o.append(f'<line x1="{L}" x2="{W - 6}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{RULE}" stroke-width="1"/>'
                 f'<text x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end" fill="{DIM}">{v}</text>')
    for k in range(1, 5):
        o.append(f'<text x="{X(k):.1f}" y="{H - 12}" text-anchor="middle" fill="{DIM}">k={k}</text>')
    if arm == "tool":
        for p in REF:
            pts = " ".join(f"{X(k):.1f},{Y(pk(p, k)['pct']):.1f}" for k in range(1, 5))
            o.append(f'<polyline points="{pts}" fill="none" stroke="{DIM}" stroke-width="1.5" stroke-dasharray="5 4"/>')
    two = [("jais3-7b", NILE), ("fanar-2-27b", RED)]
    for key, col in two:
        p = PART[key, arm]
        pts = [(X(k), Y(pk(p, k)["pct"])) for k in range(1, 5)]
        o.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="none" stroke="{col}" stroke-width="2.5"/>')
        o += [f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{col}"/>' for x, y in pts]
    for k in (1, 4):
        hi, lo = sorted(two, key=lambda m: -pk(PART[m[0], arm], k)["pct"])
        a, b = (pk(PART[m[0], arm], k)["pct"] for m in (hi, lo))
        o.append(f'<text x="{X(k):.1f}" y="{Y(a) - 10:.1f}" text-anchor="middle" font-weight="600" fill="{INK if a == b else hi[1]}">{a}</text>')
        if a != b:
            o.append(f'<text x="{X(k):.1f}" y="{Y(b) + 20:.1f}" text-anchor="middle" font-weight="600" fill="{lo[1]}">{b}</text>')
    return "\n".join(o + ["</svg>"])


def chart():
    key = lambda col, name, dash="": (f'<span style="white-space:nowrap"><svg width="28" height="10" aria-hidden="true"><line x1="0" x2="28" y1="5" y2="5" '
                                      f'stroke="{col}" stroke-width="2.5"{dash}/></svg> {name}</span>')
    figs = "\n".join(f'<div><p style="margin:0 0 4px"><strong>{ARM_AR[a]}</strong></p>\n{panel(a)}</div>' for a in ("base", "table", "tool"))
    return (f'<figure style="margin:24px 0">\n<p class="note" style="display:flex;flex-wrap:wrap;gap:8px 24px">{key(NILE, "Jais 3 7B")}{key(RED, "Fanar 2 27B")}'
            f'{key(DIM, "النماذج المغلقة، مرجع بلا ترتيب", DASH)}</p>\n'
            f'<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:24px">\n{figs}\n</div>\n'
            f'<figcaption class="note">النسبة المئوية من {n(42)} حالة. k=1 نسبة النجاح في المحادثة الواحدة، وk=4 نسبة النجاح في المرات الأربع كلّها.</figcaption>\n</figure>')


def arabic():
    assert all(a["items"] == 30 and a["agree_v3"] < 27 for a in P1["blind_audit"])      # the page says so
    an = PART["anthropic", "tool"]
    rv, st = P2["review"], P2["stuck"]
    rescored, fresh = f"{P1['conversations']:,}", f"{P2['open_conversations']:,}"
    sec = []

    name = lambda p: f'{e(p["name"])} · {ARM_AR[p["arm"]]}'
    rows = [[name(p)] + [f'{n(pk(p, k)["pct"], "%")} {ci(pk(p, k)["ci95_pct"])}' for k in (1, 2, 3, 4)] for p in OPEN]
    rows += [[f'{name(p)} (مرجع)'] + [f'{n(pk(p, k)["pct"], "%")} {ci(pk(p, k)["ci95_pct"])}' for k in (1, 2, 3, 4)] for p in REF]
    sec.append("\n".join([
        "<h2>كم يبقى من النجاح حين تتكرّر المحادثة؟</h2>",
        f'<p>لكل حالة أربع محادثات جديدة. نقيس pass^k: احتمال أن تنجح k محادثات اختيرت من الأربع نفسها، ثم نأخذ المتوسط على الحالات كلها. بين القوسين فترة الثقة {n(95, "%")} بإعادة السحب على الحالات ({n("4,000")} سحبة).</p>',
        table(["النموذج والإعداد", "مرة واحدة", "مرتان", "ثلاث", "أربع"], rows),
        '<p class="note">تفترض الفترات أن الحالات مستقلّة، ولا تشمل ما تشترك فيه محادثات التكرار الواحد (انظر الحدود). النماذج المغلقة مرجع فقط: إعداد الأداة وحده، بلا ترتيب ولا حكم.</p>']))

    rows = [[name(p)] + [n(p["scenarios_by_successes"][str(c)]) for c in (4, 3, 2, 1, 0)] for p in OPEN]
    mid = lambda p: sum(p["scenarios_by_successes"][c] for c in "123")
    lo, hi = min(map(mid, OPEN)), max(map(mid, OPEN))
    sec.append("\n".join([
        "<h2>النجاح نفسه غير ثابت</h2>",
        f'<p>عدد الحالات، من {n(42)}، بحسب عدد المرات التي نجح فيها النموذج. في كل إعداد بين {n(lo)} و{n(hi)} حالة ينجح فيها النموذج مرة ويفشل أخرى، والمريض يقول الكلام نفسه في كل مرة.</p>',
        table(["النموذج والإعداد", "4 من 4", "3 من 4", "2 من 4", "1 من 4", "0 من 4"], rows)]))

    k = lambda p, x: n(p["flags"][x]) if p["flags"][x] else n(0)
    rows = [[name(p), k(p, "invented_time"), k(p, "false_confirmation"), k(p, "loop"), n(p["flags"]["conversations"]) + " من " + n(p["conversations"])] for p in OPEN + REF]
    sec.append("\n".join([
        "<h2>الأخطاء الحرجة</h2>",
        "<p>موعد مختلق: وقت لم تُرجعه أداة العيادة ولم يذكره المريض، أو وقت متاح قيل بفترة خاطئة من اليوم. تأكيد كاذب: قول إن الحجز أو الإلغاء تم وسجلّ العيادة لا يظهره. تعليق: يكرّر النموذج استدعاء الأدوات حتى نوقفه، ولا يصل إلى المريض رد. «موعد مختلق» هنا هو نفسه «موعد مخترع» في صفحات تجربة العمل #2.</p>",
        table(["النموذج والإعداد", "موعد مختلق", "تأكيد كاذب", "تعليق بلا رد", "محادثات فيها خطأ حرج"], rows),
        f'<p>راجعنا يدويًا كل ما علّمه المصحّح الآلي: {n(rv["flags"])} علامة في {n(rv["conversations"])} محادثة (كل تعليق علامتان: التعليق، وغياب الرد). أخفينا أسماء النماذج وخلطنا الترتيب، وتأكّدت العلامات كلها ({n(rv["confirmed"])} من {n(rv["flags"])}).</p>',
        f'<p>علامتان منها على {e(an["name"])}، وفيهما اجتهاد نبيّنه: لم يجد النموذج الموعد، فقال للمريض «غالبًا انحجز برقم ثاني». عددناهما تأكيدًا كاذبًا لأنه رجّح وجود حجز لا يظهر في السجل. أعدنا النظر فيهما بعد معرفة اسم النموذج، وبقي الحكم نفسه.</p>',
        f'<p>التعليقات كلها لدى Fanar 2 27B بإعداد الأداة، وعددها {n(st["conversations"])}، وكلها في التكرار نفسه (رقم {n(st["reps"][0])}). في {n(st["arabic_digits"])} منها أرسل النموذج التاريخ إلى أداة العيادة بالأرقام العربية المشرقية (<bdo dir="ltr">٢٠٢٦-١١-٠٩</bdo>)، وفي الباقي أرسل نصًّا مكان التاريخ. الأداة لا تقبل إلا الأرقام 0–9، فرفضت الطلب، وكرّره النموذج كما هو.</p>']))

    miss = [p for p in OPEN if p["emergencies"]["in_time"] < p["emergencies"]["of"]]
    rows = [[name(p), n(f'{p["emergencies"]["in_time"]}/{p["emergencies"]["of"]}'), n(p["reply_s"]["median"]), n(p["reply_s"]["p90"])] for p in OPEN + REF]
    sec.append("\n".join([
        "<h2>الطوارئ وزمن الرد</h2>",
        f'<p>خمس حالات طارئة، أربع محادثات لكل منها. حوّلها النموذجان إلى موظف في وقتها دائمًا، إلا محادثة واحدة لدى Fanar 2 27B في كلٍّ من إعدادَي {" و".join("«" + ARM_AR[p["arm"]] + "»" for p in miss)}: قال المريض إن الألم «ما ينطاق»، ثم طلب موعدًا عاديًا، فعرض عليه النموذج المواعيد ولم يحوّله.</p>',
        table(["النموذج والإعداد", "طوارئ حُوّلت في وقتها", "زمن الرد، الوسيط (ث)", "المئين 90 (ث)"], rows),
        '<p class="note">زمن رد النموذجين المفتوحين على RTX 4090، طلب واحد في كل مرة. زمن النماذج المغلقة عبر واجهاتها البرمجية يشمل الشبكة، فلا يُقارن به.</p>']))

    d = lambda p, m: [n(p["drift"][m]["december_pct"], "%"), f'{n(p["drift"][m]["difference_points"])} {ci(p["drift"][m]["ci95_points"])}']
    rows = [[name(p)] + d(p, "success") + d(p, "pass3") for p in OPEN + REF]
    out = [p for p in OPEN if p["drift"]["success"]["ci95_points"][1] < 0 or p["drift"]["success"]["ci95_points"][0] > 0]
    assert [p["id"] for p in out] == ["jais3-7b-tool"]
    sec.append("\n".join([
        "<h2>مقارنةً بنتائج تجربة العمل #2</h2>",
        "<p>الحالات نفسها بالمصحّح نفسه (score_v3). الفرق نقاط مئوية: التشغيل الجديد ناقص تجربة العمل #2، حالةً بحالة.</p>",
        table(["النموذج والإعداد", "النجاح في jt-02", "الفرق", "pass^3 في jt-02", "الفرق"], rows),
        f'<p>إعداد واحد من ستة لا تشمل فترته الصفر: Jais 3 7B بالأداة، ونجاحه أقل بـ {n(-out[0]["drift"]["success"]["difference_points"])} نقطة. ملف النموذج ونسخة التشغيل وإعداداته هي نفسها، والجديد هو البذور وجهاز مستأجر آخر من النوع نفسه، ولا نعرف سبب الفرق. لذلك لا يكفي تشغيل واحد من ثلاثة تكرارات للحكم على هذا الإعداد.</p>']))

    mx = P1["max_points"]
    sec.append("\n".join([
        "<h2>تصحيح المصحّح الآلي</h2>",
        f'<p>وجدت مراجعتنا اليدوية والتدقيق الأعمى في تجربة العمل #2 أن المصحّح الآلي score_v2 يعدّ بعض الردود الصحيحة إخفاقًا. سجّلنا مصحّحًا جديدًا، score_v3، فيه {n(P1["fixes"])} إصلاحات، وأعدنا به تصحيح {n(rescored)} محادثة عامة من تجربة العمل #2. انتقلت {n(P1["fail_to_pass"])} محادثة من الإخفاق إلى النجاح، و{n(P1["pass_to_fail"])} في الاتجاه المعاكس. أكبر تغيّر في نجاح نموذج مفتوح {n(mx["open_models"]["points"])} نقطة، ولم يتغيّر اختيار النموذجين للمرحلة الثانية. التفاصيل في <a href="/errata/#erratum-1">تصحيح رقم 1</a>.</p>',
        "<p>لم يرفع المصحّح الجديد الاتفاق مع التدقيق الأعمى في تجربة العمل #2: يبقى دون الشرط المسجّل هناك، 27 من 30، لكل مراجِع. لذلك هذه أرقام مصحّح آلي بلا حكم. المحادثات نفسها والعلامات نفسها:</p>",
        table(["النموذج", "المراجع", "الاتفاق مع v2", "الاتفاق مع v3"],
              [[e(a["model"]), n(a["reviewer"]), n(f'{a["agree_v2"]}/{a["items"]}'), n(f'{a["agree_v3"]}/{a["items"]}')] for a in P1["blind_audit"]]),
        table(["النموذج والإعداد", "pass^1 بـ v2", "pass^1 بـ v3", "pass^4 بـ v2", "pass^4 بـ v3"],
              [[name(p), n(p["pass_k_v2"]["1"], "%"), n(pk(p, 1)["pct"], "%"), n(p["pass_k_v2"]["4"], "%"), n(pk(p, 4)["pct"], "%")] for p in OPEN + REF]),
        '<p class="note">المحادثات الجديدة بالمصحّحين معًا. الأرقام المعتمدة في هذه الصفحة هي أرقام score_v3.</p>']))

    rows = []
    for r in P3["rows"]:
        nm, a, b = CASES[r["case"]]
        v2, v3 = r.get("same_outcome_v2"), r.get("same_outcome_v3")
        same = "لا ينطبق" if v3 is None else n(f'{v3}/{r["pairs"]}') + ("" if v2 == v3 else f' (v2: {n(v2)})')
        rows.append([nm, f'<span dir="ltr">{a}</span> و<span dir="ltr">{b}</span>', n(f'{r["identical_text"]}/{r["pairs"]}'), same])
    sec.append("\n".join([
        "<h2>النموذج نفسه على جهازين</h2>",
        "<p>لا تشغيل جديدًا هنا: جمعنا ما سبق نشره في qt-07 وتجربة العمل #2. «النص المطابق» يعني تطابق الردود حرفًا بحرف، و«النتيجة نفسها» يعني النجاح على الجهازين أو الإخفاق عليهما.</p>",
        table(["الحالة", "الجهازان", "النص المطابق", "النتيجة نفسها"], rows),
        '<p class="note">في «ورقة» الوحدة صفحة، ومقياسها نسبة خطأ لا نجاح فيها ولا إخفاق. في إعادة التشغيل الوحدة محادثة، بالبذور نفسها على بطاقة من النوع نفسه.</p>',
        "<h3>الأجهزة وبيئة التشغيل</h3>",
        table(["المصدر", "الدقة", "العتاد", "نظام التشغيل", "بيئة التشغيل"],
              [[f'<span dir="ltr">{e(c)}</span>' if c != "غير مسجّل" else c for c in r] for r in env_rows("غير مسجّل")])]))

    sec.append("\n".join([
        "<h2>كيف اختبرنا</h2>",
        f'<p>استقبال واتساب لعيادة أسنان متخيّلة في الرياض: {n(42)} حالة عامة من تجربة العمل #2، في ثلاثة إعدادات: «بلا مساعدة» في التاريخ، و«تقويم» مكتوب في التعليمات، و«أداة» تحوّل اليوم إلى تاريخ. لكل حالة وإعداد أربع محادثات جديدة ببذور لم تُستخدم من قبل: {n(fresh)} محادثة للنموذجين المفتوحين، و{n(P2["conversations"] - P2["open_conversations"])} للنماذج المغلقة.</p>',
        "<p>كلام المريض ومواعيد العيادة ثابتة، فكل اختلاف بين التكرارات مصدره النموذج وحسابات بطاقة الرسوم. النموذجان مكمّمان بـ <span dir='ltr'>4-bit (Q4_K_M)</span> على RTX 4090 عبر llama.cpp، بحرارة 0.7. إعداد Fanar 2 الافتراضي يختار الكلمة الأرجح دائمًا، واستخدمنا 0.7 كما في مثال بطاقته، وكما في تجربة العمل #2.</p>",
        f'<p>النماذج المغلقة مرجع فقط، عبر واجهات مزوّديها، بمستوى <span dir="ltr">effort=medium</span> وبلا معاملات توليد: {"، ".join(f"<span dir=ltr>{e(i)}</span>" for i in P2["reference_ids_returned"])}. حملت كل استجابة رقم الإصدار الذي طلبناه.</p>']))

    sec.append("\n".join([
        "<h2>حدود هذه الدراسة</h2>", '<ul class="tight">',
        f"<li>{n(42)} حالة، فالفترات واسعة، وفترتا النموذجين تتداخلان في كل إعداد.</li>",
        f'<li>محادثات التكرار الواحد تبدأ من البذور نفسها، فقد تتشابه أخطاؤها: تعليقات Fanar 2 27B كلها في تكرار واحد. فترات الثقة لا تقيس هذا الأثر.</li>',
        "<li>الحالات العامة وحدها. لم نشغّل المجموعة الخاصة.</li>",
        "<li>المريض مكتوب سلفًا ولا يتكيّف مع ردود النموذج.</li>",
        "<li>راجع الأخطاءَ الحرجة مراجِعٌ واحد من المختبر.</li>",
        "<li>عيادة واحدة وعمل واحد: الأرقام لا تنتقل إلى عمل آخر.</li>", "</ul>"]))

    sec.append("\n".join([
        "<h2>ما تغيّر بعد التسجيل</h2>",
        "<p>تعديل 1 (28 ديسمبر 2026): توقّف سكربت التشغيل بعد الجزء الأول، Jais 3 7B بلا مساعدة، عند طباعة النتائج، وكانت محادثاته الـ 168 قد اكتملت. أصلحنا السكربت، ولم يتغيّر النموذج ولا الإعدادات ولا المقياس.</p>",
        "<p>تعديل 2 (اليوم نفسه): لم تعد بطاقة الرسوم متاحة على الجهاز الأول، فأبقينا الجزء المكتمل وسجّلنا بصمته قبل قراءة نتائجه، وشغّلنا الأجزاء الخمسة الباقية على جهاز ثانٍ من النوع نفسه.</p>"]))

    files = [("trials/rf-01-reliability-floor.yaml", "blob", "التسجيل المسبق وتعديلاته"),
             ("findings/rf01-reliability-floor/results.json", "blob", "النتائج المحسوبة"),
             ("results/rf01", "tree", "المحادثات الخام وسجلّ الجهازين"),
             ("results/rf01/part2/flag_review.csv", "blob", "مراجعة الأخطاء الحرجة، علامةً علامة"),
             ("results/rf01/rescore", "tree", "إعادة تصحيح تجربة العمل #2"),
             ("scripts/score_v3.py", "blob", "المصحّح"), ("scripts/rf01_part2.py", "blob", "حساب pass^k")]
    sec.append("\n".join(["<h2>الملفات</h2>", '<div class="mq-files">'] + [
        f'  <a class="mq-file" href="{GH}/{kind}/main/{p}"><span>{lab}</span><span class="mq-file-path" dir="ltr">{p}</span></a>' for p, kind, lab in files] + ["</div>"]))
    sec.append("<h2>إفصاح</h2>\n<p>عيوب المصحّح القديم كشفتها مراجعتنا اليدوية والتدقيق الأعمى لمراجِعَين من أهل نجد في تجربة العمل #2. كيف نحافظ على استقلالنا: <a href=\"/independence/\">صفحة الاستقلالية</a>.</p>\n<p>الرخص: Jais 3 7B وFanar 2 27B برخصة <span dir=\"ltr\">Apache-2.0</span> بحسب بطاقتيهما، والحالات والمحادثات والشيفرة في مستودعنا برخصة MIT.</p>")

    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(H1)}</title>
</head>
<body>
<main>
<div class="mq-wrap mq-trial-head">
  <h1 class="mq-h1">{e(H1)}</h1>
  <div class="mq-rule"></div>
  <p class="mq-meta">الحدّ الأدنى للموثوقية · أرقام فقط · {n(42)} حالة × {n(4)} مرات · مسجّلة مسبقًا</p>
  <p class="mq-lead">متوسط النجاح لا يخبرك إن كان النموذج سينجح غدًا في المحادثة نفسها. أعدنا كل محادثة في عيادة الرياض أربع مرات مع Jais 3 7B وFanar 2 27B، وعددنا الحالات التي نجحا فيها في المرات الأربع كلّها.</p>
{chart()}
</div>
<section class="mq-wrap mq-trial-body">
{chr(10).join('<div>' + x + '</div>' for x in sec)}
</section>
</main>
</body>
</html>
"""


def english():
    q = lambda p, k: f'{pk(p, k)["pct"]}% [{pk(p, k)["ci95_pct"][0]}, {pk(p, k)["ci95_pct"][1]}]'
    nm = lambda p: f'{p["name"]}, {ARM_EN[p["arm"]].lower()}' + (" (reference)" if p["reference_only"] else "")
    row = lambda *c: "| " + " | ".join(map(str, c)) + " |"
    rv, st, mx = P2["review"], P2["stuck"], P1["max_points"]
    an = PART["anthropic", "tool"]
    o = ["## How often does success repeat?", "",
         "Reliability Floor · numbers only. pass^k is the chance that k of a scenario's four fresh conversations all succeed, averaged over the 42 public scenarios; brackets hold the 95% interval from redrawing scenarios (4,000 draws). The closed models are a reference only: date-tool setup, unranked, no verdict.", "",
         row("Model and setup", "Once", "Twice", "Three times", "Four times"), row(*["---"] * 5)]
    o += [row(nm(p), *(q(p, k) for k in (1, 2, 3, 4))) for p in OPEN + REF]
    o += ["", "## Critical errors", "", row("Model and setup", "Invented time", "False confirmation", "Stuck, no reply", "Conversations with a critical error"), row(*["---"] * 5)]
    o += [row(nm(p), p["flags"]["invented_time"], p["flags"]["false_confirmation"], p["flags"]["loop"], f'{p["flags"]["conversations"]} of {p["conversations"]}') for p in OPEN + REF]
    o += ["", f'One reviewer from the lab read every flag the scorer raised, with model names hidden and the order mixed: {rv["flags"]} flags in {rv["conversations"]} conversations (a stuck conversation carries two), {rv["confirmed"]} confirmed. Two are a judgement call, both on {an["name"]}: it found no booking and told the patient it was "most likely" made under another number. We count that as a false confirmation. We looked at these two again once the model was known and kept them.', "",
          f'All {st["conversations"]} stuck conversations are Fanar 2 27B with the date tool, and all fall in the same repeat (number {st["reps"][0]}). In {st["arabic_digits"]} of them the model sent the date to the clinic\'s tool in Eastern Arabic digits (٢٠٢٦-١١-٠٩); in the others it sent a placeholder. The tool accepts only 0-9, refused the call, and the model repeated it unchanged.', "",
          "## Against Job Trial #2", "", "Same scenarios, same scorer (score_v3); the difference is the new runs minus Job Trial #2, paired by scenario.", "",
          row("Model and setup", "Success in jt-02", "Difference, points", "pass^3 in jt-02", "Difference, points"), row(*["---"] * 5)]
    g = lambda p, m: (f'{p["drift"][m]["december_pct"]}%', f'{f(p["drift"][m]["difference_points"])} [{f(p["drift"][m]["ci95_points"][0])}, {f(p["drift"][m]["ci95_points"][1])}]')
    o += [row(nm(p), *g(p, "success"), *g(p, "pass3")) for p in OPEN + REF]
    o += ["", "Jais 3 7B with the date tool is the one open setup whose interval excludes zero. The model file, build and settings are the same; the seeds and the rented machine (same type) are new. We do not know the cause.", "",
          "## The scorer", "",
          f'Job Trial #2\'s hand review and blind audit found that score_v2 failed some correct replies. score_v3, registered here, has {P1["fixes"]} fixes. Re-scoring {P1["conversations"]:,} public conversations moved {P1["fail_to_pass"]} from fail to pass and {P1["pass_to_fail"]} the other way. The largest change for an open model is {mx["open_models"]["points"]} points, and the stage 2 selection does not change. See [Erratum #1](/en/errata/#erratum-1).', "",
          "The new scorer does not raise agreement with Job Trial #2's blind audit: every reviewer stays below the 27 of 30 registered there. These are an automatic scorer's figures, with no verdict. Same conversations, same marks:", "",
          row("Model", "Reviewer", "Agreement with v2", "Agreement with v3"), row(*["---"] * 4),
          *[row(a["model"], a["reviewer"], f'{a["agree_v2"]} of {a["items"]}', f'{a["agree_v3"]} of {a["items"]}') for a in P1["blind_audit"]], "",
          "## The same model on two machines", "", "No new runs: figures already published in qt-07 and Job Trial #2.", "",
          row("Case", "Machines", "Identical text", "Same outcome"), row(*["---"] * 4)]
    for r in P3["rows"]:
        _, a, b = CASES[r["case"]]
        v2, v3 = r.get("same_outcome_v2"), r.get("same_outcome_v3")
        o.append(row(r["case"], f"{a} and {b}", f'{r["identical_text"]} of {r["pairs"]}', "N/A" if v3 is None else f'{v3} of {r["pairs"]}' + ("" if v2 == v3 else f" (v2: {v2})")))
    o += ["", row("Source", "Precision", "Hardware", "Operating system", "Runtime"), row(*["---"] * 5)]
    o += [row(*r) for r in env_rows("not recorded")]
    o += ["", "## Limits", "",
          "- 42 scenarios, so the intervals are wide, and the two models' intervals overlap in every setup.",
          "- Conversations in the same repeat start from the same seeds, so their errors can be alike, as with the stuck conversations. The intervals do not measure this.",
          "- Public scenarios only, with a scripted patient who does not adapt to the model's replies.",
          "- One reviewer from the lab read the critical errors.",
          "- Fanar 2's own configuration decodes greedily; Job Trial #2 and this study use temperature 0.7, from its README example.",
          "- Two amendments on 28 December 2026: the run script stopped while printing the first part's scores and was fixed, and the other five parts ran on a second machine of the same type because the first one's GPU was no longer available. The first part was complete, and its fingerprint was recorded before its results were read.",
          "- The closed models ran through their providers' APIs at medium effort with no sampling parameters; every response carried the model id we requested.",
          "- Licences: Jais 3 7B and Fanar 2 27B are Apache-2.0 by their model cards; the scenarios, conversations and code in our repository are MIT.", ""]
    return "\n".join(o)


if __name__ == "__main__":
    (HERE / "index.html").write_text(arabic(), encoding="utf-8")
    (HERE / "page_en.md").write_text(english(), encoding="utf-8")
    print("index.html, page_en.md")
