# Errata policy · سياسة التصحيح

Miqyas Lab, version 1, 17 December 2026 (CSO-ADR-005, item 4). It applies to every trial published at
miqyaslab.com and in github.com/Miqyas-Lab/job-trials. Every change to this policy is dated and kept in the public git
history.

## What we correct

We correct three kinds of error in a published trial:

1. **Harness bugs**: a fault in our own code that changed what a model saw, what it could do, or how it was scored.
2. **Setup mismatches**: a model run with settings other than those registered or stated on the page (template,
   sampling, context length, quantisation, tool path).
3. **Factual errors**: a wrong number, name, date, version or statement on the page or in the files.

A disagreement with the method or the standard is not an erratum. Raise it as an issue; it may change a future trial,
not a published one.

## How to report one

Open an issue at github.com/Miqyas-Lab/job-trials/issues or write to hello@miqyaslab.com. A report needs evidence we
can check: the pinned script and line, the commit, or the raw output file that shows the error. We acknowledge every
report within **3 working days**, with what we will check and by when.

## How a correction is made

- **Versioned.** The corrected numbers are a new version of the trial's results, built by the trial's own scripts.
  If the trial is archived on Zenodo, the correction is a new release and a new version DOI.
- **Old numbers kept.** The page carries a dated correction note at the top saying what changed and why; the old
  numbers stay readable in a changelog at the foot of the page and in the git history. Nothing is overwritten silently.
- **Re-runs as registered.** If a correction needs new runs, they follow the trial's registered protocol, and both
  results stay public.
- **Same rule for every lab.** Quick Trials published on a model's release day have no preview before publication;
  this policy is how their errors are corrected afterwards (CSO-ADR-004, D5).

## What a correction never does

- It never opens a sealed test set. A report about private-set results is checked by us against the sealed data;
  the set itself is not shared or sent to any outside service.
- It never changes a registered rule after the results are known, and never turns a numbers-only trial into a verdict.

---

**ملخص بالعربية.** نصحّح في أي تجربة منشورة ثلاثة أنواع من الأخطاء: خللًا في أدواتنا، أو إعدادًا يخالف المسجّل أو
المعلن، أو خطأً في الوقائع. يُرسل البلاغ عبر GitHub أو البريد hello@miqyaslab.com مع دليل يمكن فحصه: السكربت المثبّت أو
الإيداع أو ملف المخرجات الخام، ونردّ على كل بلاغ خلال ثلاثة أيام عمل. يُنشر التصحيح نسخةً جديدة من النتائج مع ملاحظة
مؤرخة في أعلى الصفحة، وتبقى الأرقام القديمة وسجلّ التغييرات منشورة، ولا يفتح أي تصحيح مجموعات الاختبار المختومة.
