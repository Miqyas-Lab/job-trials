<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/brand/miqyas-lockup-on-dark.svg">
  <img src="assets/brand/miqyas-lockup-on-light.svg" alt="مختبر مقياس · Miqyas Lab" width="320">
</picture>

# مختبر مقياس · Miqyas Lab

**مختبر مستقل يختبر نماذج الذكاء الاصطناعي في عمل حقيقي بالعربية، وينشر كل محادثة.** هذا المستودع يحمل تجارب
العمل (Miqyas Job Trials): البروتوكولات المسجّلة قبل التشغيل، والمحادثات الخام، والمصحّحات، والنتائج، والموقع نفسه.

- الموقع: https://miqyaslab.com · بالإنجليزية: https://miqyaslab.com/en/
- كل التجارب في جدول واحد: https://miqyaslab.com/benchmarks/ · https://miqyaslab.com/en/benchmarks/
- تجربة العمل #2 (عيادة الرياض): [المرحلة الثانية](https://miqyaslab.com/findings/jt02-riyadh-stage2/) ·
  [المرحلة الأولى](https://miqyaslab.com/findings/jt02-riyadh-stage1/) · [الملخص التقني بالإنجليزية](docs/jt02_technical_summary.md)
- qt-06، دقة Qwen3 8B: https://miqyaslab.com/findings/qt06-qwen3-8b/
- تجربة العمل #1: https://miqyaslab.com/findings/frontdesk-v2/
- أطلس الإخفاقات (Miqyas Failure Atlas): https://miqyaslab.com/failure-atlas/
- المعيار: https://miqyaslab.com/standard/ · [docs/job_trial_standard_ar.md](docs/job_trial_standard_ar.md) (ملخص عربي) · [docs/job_trial_standard.md](docs/job_trial_standard.md)
- الاستقلالية والتمويل والاستشهاد: https://miqyaslab.com/independence/
- سياسة التصحيح: https://miqyaslab.com/errata/ · [docs/errata_policy.md](docs/errata_policy.md)
- الأرشيف: الإصدار jt-02-v1.0 على Zenodo، DOI [10.5281/zenodo.25299282](https://doi.org/10.5281/zenodo.25299282)
- البيانات على Hugging Face: https://huggingface.co/Miqyas-Lab

لا صلة لمختبر مقياس بـ«مقياس الضاد» (miqyasaldhad.com) ولا بـ Miqyas AI (miqyashq.com) ولا بـ Miqyas (miqyas.ai).

## البنية

```
index.html, en/index.html    الصفحة الرئيسية بالعربية والإنجليزية
benchmarks/                  كل التجارب في جدول واحد (en/benchmarks/ بالإنجليزية)
findings/<slug>/index.html   صفحة دائمة لكل نتيجة منشورة (en/findings/<slug>/ لبعضها)
failure-atlas/, standard/, tools/, independence/, about/, contact/   الأقسام (ولكل منها نسخة في en/)
glossary/, tokenizer/, calculator/, methodology/, errata/, bench/  المعجم، أداة الرموز، الحاسبة، المنهجية، سياسة التصحيح، القياسات الأولى
site/index.yaml, site/pages.yaml   ما يظهر في الموقع، ومن أين يُقرأ كل رقم
scripts/build_site_pages.py  يكتب الصفحات المولّدة والإطار وملفات الزحف (sitemap.xml, robots.txt, llms.txt)
العناوين العربية القديمة (التجارب/، المعيار/، ...) تحويلات إلى العناوين اللاتينية
data/*.json                مصدر كل رقم يظهر في الموقع
assets/base.css            نظام التصميم المشترك
assets/card.js             مولّد بطاقات المشاركة المشترك
scripts/inline.mjs         يزامن نسخ البيانات المضمّنة مع data/*.json
```

## التشغيل محليًا

لا حاجة لأي أدوات — افتح `index.html` مباشرة في المتصفح، أو شغّل خادمًا بسيطًا:

```
python3 -m http.server 8000
```

بعد بناء صفحة نتائج أو تعديل أي صفحة، شغّل `python3 scripts/build_site_pages.py` (و`--check` للتحقق). وقبل تسليم أي تعديل على الموقع شغّل `python3 -m pytest tests`.

بعد تعديل أي ملف في `data/`، شغّل هذا الأمر ليعيد مزامنة النسخ المضمّنة في
صفحات HTML (الاحتياط الذي يعمل حين يفشل `fetch` على `file://`):

```
npm run build
```

## البيانات

كل رقم في الموقع يُقرأ من `/data/*.json` وقت التشغيل. لا رقم مكتوب يدويًا في
صفحة HTML يوجد أيضًا في ملف بيانات — إن أردت تصحيح رقم، صحّحه في `data/` فقط.

## الترخيص

MIT. استخدم البيانات والكود كما تشاء (نصوص FLORES+ في ضريبة الرموز بترخيص CC BY-SA 4.0).

للاستشهاد: [CITATION.cff](CITATION.cff)، أو نص BibTeX في أسفل صفحة كل تجربة، أو الإصدار المؤرشف
DOI [10.5281/zenodo.25299282](https://doi.org/10.5281/zenodo.25299282).

---

## Miqyas Lab (English)

**An independent lab that tests AI models on real work in Arabic and publishes every conversation.** This repository
holds Miqyas Job Trials: protocols registered before any run, raw conversations, scorers, results and the site itself.

- Site: https://miqyaslab.com/en/ · every trial in one table: https://miqyaslab.com/en/benchmarks/
- Job Trial #2 (Riyadh clinic): [stage 2](https://miqyaslab.com/en/findings/jt02-riyadh-stage2/) ·
  [stage 1](https://miqyaslab.com/en/findings/jt02-riyadh-stage1/) · [technical summary](docs/jt02_technical_summary.md)
- qt-06, Qwen3 8B precision: https://miqyaslab.com/en/findings/qt06-qwen3-8b/
- Miqyas Failure Atlas: https://miqyaslab.com/en/failure-atlas/ · the standard: https://miqyaslab.com/en/standard/
- Independence, funding and how to cite: https://miqyaslab.com/en/independence/
- Errata policy: https://miqyaslab.com/en/errata/ · [docs/errata_policy.md](docs/errata_policy.md)
- Archive: release jt-02-v1.0 on Zenodo, DOI [10.5281/zenodo.25299282](https://doi.org/10.5281/zenodo.25299282) ·
  datasets: https://huggingface.co/Miqyas-Lab

Miqyas Lab is not affiliated with Miqyas Al Dhad (miqyasaldhad.com), Miqyas AI (miqyashq.com) or Miqyas (miqyas.ai).

- **Free and open**: no signup, no ads, no tracking.
- **No invented measurements**: anything not yet measured shows as "لم يُقَس بعد" (not measured yet), never a
  placeholder number.

### Running locally

No tooling required: serve the folder with

```
python3 -m http.server 8000
```

After building a findings page or editing any page, run `python3 scripts/build_site_pages.py` (`--check` to verify).
Before handing over a site change, run `python3 -m pytest tests`.
After editing anything in `data/`, resync the inlined `file://` fallback copies embedded in each HTML page:

```
npm run build
```

### License

MIT. Use the data and code freely (the FLORES+ texts in the token tax are CC BY-SA 4.0). To cite: CITATION.cff, the
BibTeX at the foot of each trial page, or DOI 10.5281/zenodo.25299282.
