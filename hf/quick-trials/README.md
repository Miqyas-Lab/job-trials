---
license: other
license_name: miqyas-quick-trials
license_link: LICENSE.md
language:
- ar
- en
pretty_name: "Miqyas Lab — Miqyas Quick Trials"
task_categories:
- image-to-text
tags:
- arabic
- ocr
- tashkeel
- diacritics
- quantization
- evaluation
size_categories:
- n<1K
configs:
- config_name: qt07_pages
  default: true
  data_files:
  - split: test
    path: qt07/pages/*.parquet
- config_name: qt07_audit
  data_files:
  - split: test
    path: qt07/audit/*.parquet
---

# Miqyas Lab — Miqyas Quick Trials

Quick Trials from [Miqyas Lab](https://miqyaslab.com/en/) (مختبر مقياس), an independent lab that tests AI models on
real work in Arabic and publishes every number. A Quick Trial asks one measured question about one model: numbers
only, no verdict. Each trial has its own configurations here; the page, registration and raw outputs are on GitHub.

## qt-07 · Does quantising Waraqa's line reader to INT8 change its accuracy or speed? (FP16 against INT8)

Quick Trial · exploratory. Waraqa v1 (`ieasybooks-org/waraqa`, revision
`e4832897906b6de6fdbe4245653031ddc70ede33`): the FP16 checkpoint (`models/v1.onnx`, sha256 `4b365feb518204c465543c94174d839234c07d3f00444d1ed9b7d963ee3b65d5`) against the
INT8 checkpoint (`models/v1-int8.onnx`, sha256 `37acb6288f5d557b0dbf16cbd864baa7aedd6cd10e630fbf8f4f2b5ce5b9f8a6`). Both read the same 30
photographed pages from 10 printed Arabic books (1960 to 2016) on a Mac mini M4 and
an AMD EPYC 7571 (AWS EC2 m5a.xlarge, 4 threads), scored against proofread transcriptions. Full page pipeline, all 30 pages:

| Machine | Measure | FP16 (%) | INT8 (%) | INT8 − FP16, points [95% interval] |
| --- | --- | --- | --- | --- |
| Mac mini M4 | Letter error | 14.19 | 14.19 | -0.01 [-0.05, +0.04] |
| Mac mini M4 | Tashkeel error | 36.07 | 35.85 | -0.22 [-0.77, +0.12] |
| AMD EPYC 7571 | Letter error | 14.19 | 14.19 | -0.01 [-0.05, +0.05] |
| AMD EPYC 7571 | Tashkeel error | 36.07 | 36.06 | 0.00 [-0.74, +0.36] |

The interval comes from 4000 bootstrap draws over books. Blind audit of all 230 places where the two
readings differ: FP16 matched the print at 34, INT8 at 26, both at 9, neither at
161 (sign test p = 0.366). Text identical on both machines: FP16 on 29 of
30 pages, INT8 on 6 of 30. Seconds per page with 4 workers: Mac mini M4 FP16
1.54, INT8 1.523; AMD EPYC 7571 FP16 10.179, INT8 9.704.

Page: https://miqyaslab.com/en/findings/qt07-waraqa-fp16-int8/

### Configurations

- **qt07_pages** (30 rows): one row per page. The photograph (`image`); the book, its edition, publisher and
  credit (`credit_ar`, `credit_en`); the print set and layout; who proofread it (`truth_source`: pilot
  3, two proofreaders 10, one proofreader 17); the proofread text
  (`truth_text`); Waraqa's page-pipeline output for each checkpoint on each machine (`waraqa_fp16_apple_m4`,
  `waraqa_int8_apple_m4`, `waraqa_fp16_epyc_7571`, `waraqa_int8_epyc_7571`); and each output's letter and tashkeel
  error in percent. The line pipeline gave the same text as the page pipeline on every page, so only the page
  pipeline's text is here.
- **qt07_audit** (230 rows): every place where the FP16 and INT8 readings differ, with the line, the two spans
  and their context, and which one the blind reviewer found matching the print (`reviewer_matched`: fp16, int8,
  both or neither). `truth_check` is a quality check of the reviewer, not part of the registered audit: `fp16` or
  `int8` when only that span, with two words of context each side, appears in the proofread text, `both_in_truth`
  when both do, and otherwise `fp16_closer`, `int8_closer` or `tie` by edit distance to the proofread text
  (`edits_to_truth_fp16`, `edits_to_truth_int8`; `results/qt07/audit/check_against_truth.py`).

```python
from datasets import load_dataset
pages = load_dataset("Miqyas-Lab/miqyas-quick-trials", "qt07_pages", split="test")
audit = load_dataset("Miqyas-Lab/miqyas-quick-trials", "qt07_audit", split="test")
```

Scores were computed with `scripts/qt07_score.py` in the repository, which also defines the text normalisation;
the error columns can be recomputed from the text columns with it.

### Rights and use

The page photographs and transcriptions, Waraqa's outputs included, come from books whose rights stay with their
rights holders. Each book is shared for testing purposes with its rights holder's written permission, on condition of
its credit. Use them to test and evaluate models, with the credit; do not train models on them. Scores, audit answers
and code are MIT. See LICENSE.md.

## Source

Everything is in [github.com/Miqyas-Lab/job-trials](https://github.com/Miqyas-Lab/job-trials): the registration
(`trials/qt-07-waraqa-fp16-int8.yaml`), the results (`findings/qt07-waraqa-fp16-int8/`) and the raw outputs, scores and audit
(`results/qt07/`), at commit `377034f` for the results. This dataset is rebuilt from them by
`scripts/build_hf_quick_trials.py`.

## Citation

```bibtex
@misc{miqyaslab_qt07_2026,
  title        = {Miqyas Lab — Miqyas Quick Trials (qt-07): Does quantising Waraqa's line reader to INT8 change its accuracy or speed? (FP16 against INT8)},
  author       = {{Miqyas Lab}},
  year         = {2026},
  howpublished = {\url{https://miqyaslab.com/en/findings/qt07-waraqa-fp16-int8/}},
  note         = {https://huggingface.co/datasets/Miqyas-Lab/miqyas-quick-trials}
}
```

Miqyas Lab is not affiliated with Miqyas Al Dhad (miqyasaldhad.com), Miqyas AI (miqyashq.com) or Miqyas (miqyas.ai).
