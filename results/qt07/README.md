# qt-07 results: Waraqa v1 FP16 against v1-int8

Quick Trial, numbers only (trials/qt-07-waraqa-fp16-int8.yaml; findings/qt07-waraqa-fp16-int8/).

- `apple/`, `older_x86/`: each machine's run as `scripts/run_qt07.sh` left it: `machine.txt`, `pins.json`, `commit.txt`,
  `page_timing.json`, `lines.json`, `cold_start.json`, `run.log`, the texts kept for scoring (`texts/page`,
  `texts/line`, one file per page and checkpoint) and Waraqa's own outputs per book and repeat (`page/`; its .docx,
  .epub, .html and .md exports are left out). Apple: Mac mini M4, macOS 27.2.1. Older x86: AWS EC2 m5a.xlarge, AMD EPYC
  7571, 4 threads (amendment 1). Their harness-check page (b06_p115s, outside the set) is not included.
- `pages/`: the 30 page images, with each book's credit (README).
- `truth/`: the verified transcription of each page; sha256 registered before any run in trials/qt-07/truth_sha256.csv.
- `scores/`: `scripts/qt07_score.py` per machine and path, and Waraqa's eval/benchmark.py at 48142bd (`*_theirs.json`).
- `audit/`: the blind audit of every place where FP16 and INT8 differ: the items (readings only; the line images are
  rebuilt by `build_audit.py` from `pages/`), the key (`fp16_shown`), the reviewer's answers, and a check of those
  answers against the truth (`check_against_truth.py`; a quality check, not part of the registered audit).
- `proofreading/settlement_stats.json`: how often each of the two proofreaders' corrections was wrong on the 10 pages
  corrected twice.
- `training_data_check/`: the 5-gram checks of the final text against Waraqa's rebuilt corpus and the sources of its
  real training lines; `corpus_check.json` and the `*.exclusions.json` files are from the page selection (18 Dec).
