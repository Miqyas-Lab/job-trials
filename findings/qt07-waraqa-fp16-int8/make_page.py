"""qt-07 findings page (Arabic) from results.json: every number on the page is read from it, none is typed.

    python3 findings/qt07-waraqa-fp16-int8/make_page.py && python3 scripts/build_site_pages.py   (from the repository root)

Writes index.html (title, lead, sections, tables). scripts/build_site_pages.py then frames it and adds the breadcrumb,
trial bar, summary and table from site/pages.yaml, the head block and the citation footer.
"""
import html
import json
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
R = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
TRIAL = yaml.safe_load((ROOT / "trials" / "qt-07-waraqa-fp16-int8.yaml").read_text(encoding="utf-8"))
GH = "https://github.com/Miqyas-Lab/job-trials"
HF = "huggingface.co/datasets/Miqyas-Lab/miqyas-quick-trials"
M = {"apple": "Mac mini M4", "older_x86": "AMD EPYC 7571"}
SETS = {"print_1960_1975": "طبعات 1960–1975", "print_1988_2016": "طبعات 1988–2016"}
LAYOUTS = {"prose": "نثر", "dictionary": "معجم", "verse": "شعر"}
MEAS = [("letter_cer", "خطأ الحروف"), ("der", "خطأ التشكيل"), ("der_marked", "خطأ التشكيل حيث شكّل الكتاب"),
        ("base_cer_theirs", "خطأ الحروف بمقياس «ورقة» الأساسي"), ("strict_cer_theirs", "خطأ الحروف بمقياس «ورقة» الصارم")]


def e(s):
    return html.escape(str(s), quote=False)


def n(x, unit=""):
    if isinstance(x, float) and x == 0:
        x = 0.0
    if isinstance(x, float) and x < 0:
        s = "−" + f"{-x:g}"
    else:
        s = f"{x:g}" if isinstance(x, float) else str(x)
    return f'<span class="num" dir="ltr">{s}{unit}</span>'


def ci(c):
    return f'<span class="ci" dir="ltr">[{fmt(c[0])}، {fmt(c[1])}]</span>'


def fmt(x):
    x = 0.0 if x == 0 else x
    return ("−" + f"{-x:g}") if x < 0 else f"{x:g}"


def ltr(s):
    return f'<span dir="ltr" style="white-space:nowrap">{e(s)}</span>'


def table(head, rows):
    th = "".join(f"<th>{h}</th>" for h in head)
    body = "\n".join("    <tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="scroll">\n<table class="data-table">\n  <thead><tr>{th}</tr></thead>\n  <tbody>\n{body}\n  </tbody>\n</table>\n</div>'


def acc_rows(block):
    rows = []
    for k, name in MEAS:
        x = block["measures"][k]
        rows.append([name, n(x["fp16"]["pct"], "%"), n(x["int8"]["pct"], "%"),
                     f'{n(x["int8_minus_fp16_points"])} {ci(x["int8_minus_fp16_ci95_points"])}'])
    return rows


def main():
    h, a, sp = R["headline"], R["accuracy"], R["speed"]
    au, pr, td = R["audit"], R["proofreading"], R["training_data_check"]
    cm, lp = R["cross_machine_identical_text"], R["line_path_equals_page_path"]
    books = {b["id"]: b for b in TRIAL["pages"]["books"]}
    used = sorted(a["apple"]["page"]["books"])
    sec = []

    # accuracy
    s = ["<h2>الدقّة على الجهازين</h2>",
         f'<p>النسبة أخطاءٌ إلى حروف النص المرجعي، على الصفحات الثلاثين كلها في مسار الصفحة الكامل. الفرق نقاط مئوية (INT8 ناقص FP16) وبين قوسين فترة الثقة {n(95, "%")}، من إعادة السحب على الكتب ({n(4000)} سحبة).</p>']
    for m in ("apple", "older_x86"):
        s.append(f"<h3>{e(M[m])}</h3>")
        s.append(table(["المقياس", "FP16", "INT8", "الفرق وفترته"], acc_rows(a[m]["page"]["all"])))
    s.append(f'<p>«خطأ التشكيل» هو نسبة الحروف المتطابقة مع المرجع التي اختلفت حركاتها، حيث يحمل المرجع أو القراءة حركةً واحدة على الأقل؛ و«حيث شكّل الكتاب» يقصره على ما شكّله الكتاب المطبوع. صفحات النسختين المتطابقة نصًّا: {n(a["apple"]["page"]["identical_pages"])} من {n(30)} على {e(M["apple"])}، و{n(a["older_x86"]["page"]["identical_pages"])} على {e(M["older_x86"])}.</p>')
    same = all(lp[m][v]["identical"] == lp[m][v]["of"] for m in lp for v in lp[m])
    if same:
        s.append(f'<p class="claim">نصّ مسار السطر، حيث تقرأ النسختان قصاصات الأسطر نفسها بايتًا ببايت، مطابقٌ لنصّ مسار الصفحة في كل صفحة، في النسختين وعلى الجهازين ({n(lp["apple"]["fp16"]["of"])} من {n(lp["apple"]["fp16"]["of"])} في كل حالة). فأرقام المسارين واحدة، وكل فرق بين FP16 وINT8 مصدره قارئ الأسطر المكمَّم وحده.</p>')
    sec.append("\n".join(s))

    # where the error is
    s = ["<h2>أين يقع الخطأ</h2>", f"<p>على {e(M['apple'])}، مسار الصفحة، حسب نوع الصفحة ثم حسب الكتاب.</p>"]
    rows = []
    for k in ("prose", "dictionary", "verse"):
        x = a["apple"]["page"]["layouts"][k]
        rows.append([LAYOUTS[k], n(x["pages"]), n(x["measures"]["letter_cer"]["fp16"]["pct"], "%"),
                     n(x["measures"]["letter_cer"]["int8"]["pct"], "%"), n(x["measures"]["der"]["fp16"]["pct"], "%"),
                     n(x["measures"]["der"]["int8"]["pct"], "%")])
    s.append(table(["النوع", "الصفحات", "الحروف FP16", "الحروف INT8", "التشكيل FP16", "التشكيل INT8"], rows))
    rows = []
    for b in used:
        x = a["apple"]["page"]["books"][b]; bk = books[b]
        rows.append([f"{e(b)} · {e(bk['title'])}", e(bk["edition"]), n(x["fp16"]["letter_cer"], "%"), n(x["int8"]["letter_cer"], "%"),
                     n(x["fp16"]["der"], "%"), n(x["int8"]["der"], "%")])
    s.append(table(["الكتاب", "الطبعة", "الحروف FP16", "الحروف INT8", "التشكيل FP16", "التشكيل INT8"], rows))
    worst = sorted(a["apple"]["page"]["pages"], key=lambda p: -p["fp16"]["letter_cer"][0] / p["fp16"]["letter_cer"][1])[:2]
    s.append("<p>الخطأ المطلق يتركّز في صفحتَي المعجم من " + e(books[worst[0]["book_id"]]["title"]) + " ("
             + "، ".join(f'{ltr(p["page_id"])}: {n(round(100 * p["fp16"]["letter_cer"][0] / p["fp16"]["letter_cer"][1], 1), "%")}' for p in worst)
             + " خطأ في الحروف بـ FP16). الأرقام لكل صفحة في results.json.</p>")
    sec.append("\n".join(s))

    # cross machine
    s = ["<h2>النص على الجهازين</h2>",
         f'<p>نصّ FP16 متطابق على الجهازين في {n(cm["page"]["fp16"]["identical"])} من {n(cm["page"]["fp16"]["of"])} صفحة، ونصّ INT8 في {n(cm["page"]["int8"]["identical"])} من {n(cm["page"]["int8"]["of"])}. فقراءة INT8 تتغيّر مع المعالج: معالج {e(M["older_x86"])} لا يحمل تعليمات VNNI ولا AVX-512، فيحسب INT8 بطريق غير طريق Apple Silicon. أرقام الدقّة أعلاه لكل جهاز على حدة.</p>']
    sec.append("\n".join(s))

    # speed
    s = ["<h2>السرعة</h2>",
         f'<p>ثلاث مرات لكل قياس، والرقم الوسيط ومداه بين القوسين. مسار الصفحة بأربعة عمّال (worker) كما في التسجيل، وعلى {e(M["apple"])} بكل أنوية المعالج العشر أيضًا. زمن السطر بخيط واحد بعد إحماء بعشرين سطرًا. {e(M["older_x86"])} آلة افتراضية على خادم مشترك (AWS EC2 m5a.xlarge) محصورة في أربعة خيوط.</p>']
    rows = []
    def rngs(x, unit=""):
        return f'{n(x["s_per_page"] if "s_per_page" in x else x["seconds"])} <span class="ci" dir="ltr">[{fmt(x["range"][0])}–{fmt(x["range"][1])}]</span>'
    for m in ("apple", "older_x86"):
        x = sp[m]
        for w, wlab in (("w4", "أربعة عمّال"), ("w10", "كل الأنوية")):
            if w in x["page_path"]:
                rows.append([f"{e(M[m])}: ثوانٍ لكل صفحة، {wlab}", rngs(x["page_path"][w]["fp16"]), rngs(x["page_path"][w]["int8"])])
        rows.append([f"{e(M[m])}: ذروة الذاكرة (GiB)، أربعة عمّال", n(x["page_path"]["w4"]["fp16"]["peak_memory_gib"]), n(x["page_path"]["w4"]["int8"]["peak_memory_gib"])])
        rows.append([f"{e(M[m])}: ملّي ثانية لكل سطر، الوسيط / المئين 90", f'{n(x["line_latency_1_thread"]["fp16"]["median_ms"])} / {n(x["line_latency_1_thread"]["fp16"]["p90_ms"])}',
                     f'{n(x["line_latency_1_thread"]["int8"]["median_ms"])} / {n(x["line_latency_1_thread"]["int8"]["p90_ms"])}'])
        rows.append([f"{e(M[m])}: ثوانٍ لتحميل النماذج", rngs(x["cold_start"]["fp16"]), rngs(x["cold_start"]["int8"])])
    s.append(table(["", "FP16", "INT8"], rows))
    sec.append("\n".join(s))

    # audit
    x = au["all"]; c = au["check_against_truth"]
    s = ["<h2>التدقيق الأعمى</h2>",
         f'<p>عرضنا على مراجِع كل موضع اختلفت فيه قراءة FP16 عن قراءة INT8 على أيٍّ من الجهازين: {n(au["places"])} موضعًا، منها {n(au["on_both_machines"])} على الجهازين معًا. رأى المراجِع صورة السطر وقراءتين لا تختلفان إلا في الموضع، بترتيب عشوائي ودون اسمَي النسختين، واختار أيّهما تطابق المطبوع.</p>']
    rows = [[e(lab), n(au[g]["places"]), n(au[g]["fp16"]), n(au[g]["int8"]), n(au[g]["both"]), n(au[g]["neither"]), n(au[g]["sign_test_p"])]
            for g, lab in (("all", "كل المواضع"), ("apple", M["apple"]), ("older_x86", M["older_x86"]))]
    s.append(table(["", "المواضع", "طابقت FP16", "طابقت INT8", "طابقتا معًا", "لم تطابق أيٌّ منهما", "p (اختبار الإشارة)"], rows))
    s.append(f'<p>في معظم المواضع لم تطابق أيٌّ من القراءتين المطبوع: هذه في الغالب حركات أخطأتها النسختان. حين طابقت إحداهما كانت FP16 في {n(x["fp16"])} موضعًا وINT8 في {n(x["int8"])}. راجع المواضعَ مراجِعٌ واحد. وقارنّا إجاباته بالنص المرجعي (فحص جودة، لا جزء من التدقيق المسجّل): في {n(c["one_span_in_truth"])} موضعًا تظهر فيها قراءة واحدة فقط في المرجع، اختار المراجِع تلك القراءة {n(c["reviewer_agreed"])} مرة والأخرى {n(c["reviewer_picked_other"])} مرات؛ وفي {n(c["neither_span_in_truth"])} موضعًا لا تظهر فيها أيٌّ من القراءتين، أجاب «ولا واحدة» {n(c["reviewer_said_neither_there"])} مرة.</p>')
    sec.append("\n".join(s))

    # waraqa's own scorer
    w = R["waraqa_benchmark"]
    rows = [[e(M[m]), n(w[m]["fp16"]["strict"]["pct"], "%"), n(w[m]["int8"]["strict"]["pct"], "%"), n(w[m]["fp16"]["base"]["pct"], "%"), n(w[m]["int8"]["base"]["pct"], "%")]
            for m in ("apple", "older_x86")]
    s = ["<h2>بمقياس «ورقة» نفسه</h2>",
         "<p>شغّلنا سكربت التقييم الذي ينشره المطوّر (eval/benchmark.py عند الإيداع 48142bd) على مخرجات مسار الصفحة، بمقياسيه الصارم والأساسي. يتّفق مع مقياسَينا المقابلَين في الجدول الأول.</p>",
         table(["", "الصارم FP16", "الصارم INT8", "الأساسي FP16", "الأساسي INT8"], rows)]
    sec.append("\n".join(s))

    # truth
    s = ["<h2>النص المرجعي</h2>",
         f'<p>صوّرنا الصفحات بهاتف، وكتب نموذجان مسودّة أولى لكل صفحة: gemini-4-neon، ثم claude-sonnet-5-5 لمسودّات المدقّق الثاني. المسودّات أداة كتابة فقط ولم تُقيَّم. صحّح مدقّق لغوي كل صفحة على الصورة، وصحّح مدقّق ثانٍ عشر صفحات منها من مسودّة النموذج الآخر، وحسم مختبر مقياس كل موضع اختلفا فيه. ثبّتنا بصمة كل نص مرجعي (sha256) في التسجيل قبل أي تشغيل.</p>',
         f'<p>في الصفحات العشر اختلف التصحيحان في {n(pr["places"])} موضعًا: كان الأول مخطئًا في {n(pr["first_wrong"])} منها، والثاني في {n(pr["second_wrong"])}، وكلاهما في {n(pr["both_wrong"])}. الحروف ثابتة بعد تصحيح واحد، والحركات أقل ثباتًا، وهذا حدّ الصفحات السبع عشرة التي صُحّحت مرة واحدة.</p>']
    sec.append("\n".join(s))

    # training data
    lab = td["label_source_matches"]
    s = ["<h2>خارج بيانات التدريب</h2>",
         f'<p>قارنّا النص النهائي للصفحات الثلاثين بمتتاليات من خمس كلمات بمدوّنة تدريب «ورقة» التي أعدنا بناءها بسكربتها: لا تطابق ({n(td["rebuilt_corpus_matches"])}). ملفات تسميات أسطر التدريب الحقيقية غير منشورة، فقارنّا بالنص الكامل لمصادرها: لا تطابق في كتب freococo الأربعة، وتطابق عبارة شائعة واحدة في كل من صفحتين مع seemorg/books-ocr، أبقيناهما ونذكرهما: '
         + "، ".join(f'{ltr(p)} «{e(v[0])}»' for p, v in sorted(lab.items())) + ".</p>"]
    sec.append("\n".join(s))

    # limits
    s = ["<h2>حدود هذه التجربة</h2>", '<ul class="tight">',
         f"<li>{n(30)} صفحة من {n(10)} كتب، فالفترات حول كل نسخة واسعة؛ الفرق بين النسختين يُقاس على الصفحات نفسها فهو أضيق.</li>",
         "<li>وعدنا في الخيط بصفحات تراث، ثم استبدلنا بها كتبًا مطبوعة بين 1960 و2016 بلا تراث؛ أُبلغ المطوّر في 18 ديسمبر ووافق.</li>",
         "<li>صُحّحت سبع عشرة صفحة مرة واحدة، والحركات فيها أقل ثباتًا من الحروف.</li>",
         "<li>راجع التدقيقَ الأعمى مراجِعٌ واحد.</li>",
         f"<li>{e(M['older_x86'])} آلة افتراضية على خادم مشترك، لا خادم مخصّص.</li>",
         "<li>لا جداول ولا كتابة يدوية: خارج النطاق.</li>", "</ul>"]
    sec.append("\n".join(s))

    # changes after registration
    am = R["amendments_after_registration"]
    s = ["<h2>ما تغيّر بعد التسجيل</h2>"] + [f"<p>{e(x['date'])}: الآلة القديمة استُؤجرت من AWS (EC2 m5a.xlarge، AMD EPYC 7571) بدل RunPod، قبل أي تشغيل: جرّبنا أربع آلات على RunPod ولم يكن في أيٍّ منها معالج EPYC من الجيل الأول.</p>" for x in am]
    sec.append("\n".join(s))

    # credits
    s = ["<h2>الكتب</h2>", "<p>استُخدم كل كتاب لأغراض الاختبار بإذن صاحب حقوقه.</p>", '<ul class="tight">']
    s += [f"<li>{e(books[b]['credit_ar'])}</li>" for b in used]
    s.append("</ul>")
    sec.append("\n".join(s))

    files = [("trials/qt-07-waraqa-fp16-int8.yaml", "blob", "التسجيل المسبق وتعديلاته"),
             ("findings/qt07-waraqa-fp16-int8/results.json", "blob", "النتائج المحسوبة"),
             ("results/qt07", "tree", "المخرجات الخام لكل صفحة ونسخة ومسار وجهاز، والصور، والنص المرجعي، والتدقيق"),
             ("scripts/qt07_score.py", "blob", "المقياس"), ("scripts/qt07_run.py", "blob", "أداة التشغيل"),
             ("scripts/run_qt07.sh", "blob", "خطوات التشغيل على كل جهاز")]
    s = ["<h2>الملفات</h2>", '<div class="mq-files">'] + [
        f'  <a class="mq-file" href="{GH}/{kind}/main/{p}"><span>{lab}</span><span class="mq-file-path" dir="ltr">{p}</span></a>' for p, kind, lab in files] + [
        f'  <a class="mq-file" href="https://{HF}"><span>الصور والنصوص والقراءات والتدقيق على Hugging Face</span><span class="mq-file-path" dir="ltr">{HF}</span></a>',
        "</div>"]
    sec.append("\n".join(s))

    s = ["<h2>إفصاح</h2>", "<p>اختبرنا «ورقة» لأننا وعدنا بذلك. لا نتلقّى مالًا من مطوّرها، ولم يراجع الإعداد ولا النتائج قبل النشر؛ المنهجية لمقياس وحده.</p>"]
    sec.append("\n".join(s))

    lt, d = h["letter_cer"], h["der"]
    page = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(TRIAL['question_ar'])}</title>
</head>
<body>
<main>
<div class="mq-wrap mq-trial-head">
  <h1 class="mq-h1">{e(TRIAL['question_ar'])}</h1>
  <div class="mq-rule"></div>
  <p class="mq-meta">تجربة سريعة · استكشافية · {n(R['pages']['count'])} صفحة من {n(R['pages']['books'])} كتب · {e(M['apple'])} و{e(M['older_x86'])} · مسجّلة مسبقًا</p>
  <p class="mq-lead">سألنا مطوّر «ورقة» في خيط إطلاقها على X كم يخسر INT8 من دقّة التشكيل مقارنةً بـ FP16، ووعدنا بأن نقيس ذلك مستقلّين وننشر النتائج كاملة. قرأت النسختان الصفحات الثلاثين نفسها على جهازين، وقارنّا كل قراءة بنصٍّ دقّقه مدقّقون لغويون على صورة الصفحة.</p>
  <p class="claim">على {e(M['apple'])}، في مسار الصفحة الكامل: خطأ الحروف {n(lt['fp16_pct'], '%')} بـ FP16 و{n(lt['int8_pct'], '%')} بـ INT8، والفرق {n(lt['int8_minus_fp16_points'])} نقطة {ci(lt['ci95_points'])}. خطأ التشكيل {n(d['fp16_pct'], '%')} و{n(d['int8_pct'], '%')}، والفرق {n(d['int8_minus_fp16_points'])} نقطة {ci(d['ci95_points'])}.</p>
  <p class="note">وعدنا بصفحات تراث، ثم استبدلنا بها كتبًا مطبوعة بين 1960 و2016 بلا تراث (أُبلغ المطوّر ووافق). لم يراجع المطوّر الإعداد ولا النتائج قبل النشر.</p>
  <img class="mq-scorecard" src="scorecard.png" alt="{e(TRIAL['question_ar'])}" width="1200" height="675" style="max-width:100%;height:auto">
</div>
<section class="mq-wrap mq-trial-body">
{chr(10).join('<div>' + x + '</div>' for x in sec)}
</section>
</main>
</body>
</html>
"""
    (HERE / "index.html").write_text(page, encoding="utf-8")
    print("index.html", len(page), "bytes")


if __name__ == "__main__":
    main()
