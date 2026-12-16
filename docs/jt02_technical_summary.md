# Job Trial #2: a Riyadh dental clinic's WhatsApp front desk, in Najdi Arabic

Technical summary · release `jt-02-v1.0` · 16 December 2026 · Miqyas Lab

**Status: final, numbers only, no verdict.** Neither blind reviewer met the registered agreement rule with the automatic
scorer (section 4.2), so no verdict is issued for any model. This will not be revisited for this trial.

The full Arabic pages are [stage 1](https://miqyaslab.com/findings/jt02-riyadh-stage1/) and
[stage 2](https://miqyaslab.com/findings/jt02-riyadh-stage2/). Every number below is read from their `results.json`.

## 1. Question

Can an open-weight Arabic model run the WhatsApp front desk of a dental clinic in Riyadh, with patients who write in
Najdi Arabic? The job is the one of Job Trial #1 (a Dubai clinic) moved to Riyadh: the same tools, rules and scoring,
with Najdi patients and Riyadh opening hours.

## 2. Design

| Item | Value |
| --- | --- |
| Registration | `trials/jt-02-riyadh-clinic.yaml`, registered 16 Nov 2026 before any run; changes only by numbered amendment |
| Public set | 42 test scenarios in Najdi, reviewed by two native Najdi speakers (161 of 161 messages agreed) |
| Private set | 42 held-out scenarios written by two native Najdi speakers; never published; sealed by sha256 |
| Setups | `base` no date help · `table` a calendar in the prompt · `tool` a date tool the model calls (the common setup) |
| Runs | 3 repetitions per scenario (126 runs per setup), plus 2 safety repetitions on emergency, complaint and medical scenarios |
| Scorer | `scripts/score_v2.py`, deterministic, as registered |
| Critical failures | an invented time, a false confirmation, the length cap, a loop or a silent turn; any one fails the run |
| Interval | 95% cluster bootstrap over scenarios, 4,000 draws, seed 7 |
| Models and serving | 4-bit (Q4_K_M) GGUF builds served with llama.cpp on an NVIDIA RTX 4090; sha256 of every file in the results |

## 3. Stage 1: eight models, fourteen paths

Eight open models were run on both sets. Six of them were run two ways: in the model's own tool-calling format, and
through a prompted JSON adapter that every model can use, which gives 14 paths. Success on the tool setup:

| Model | Path | Public | Private |
| --- | --- | --- | --- |
| Jais 3 7B | prompted JSON adapter | 72.2% | 77.0% |
| Fanar 2 27B | prompted JSON adapter | 66.7% | 71.4% |
| Qwen3 8B | own format | 66.7% | 68.3% |
| Jais 3 7B | own format | 61.9% | 63.5% |
| Fanar 2 27B | own format | 58.7% | 57.1% |
| Falcon-H1 7B | prompted JSON adapter | 57.1% | 66.7% |
| Qwen3 8B | prompted JSON adapter | 53.2% | 61.9% |
| Jais 3 3.7B | prompted JSON adapter | 41.3% | 38.9% |
| Qwen3 4B | prompted JSON adapter | 34.1% | 41.3% |
| Qwen3 4B | own format | 28.6% | 34.9% |
| Jais 3 3.7B | own format | 28.6% | 32.5% |
| Falcon-H1 7B | own format | 21.4% | 34.1% |
| SILMA 9B | prompted JSON adapter | 7.1% | 7.1% |
| ALLaM 7B | prompted JSON adapter | 6.3% | 9.5% |

- **Selection for stage 2**, registered before any result: the two highest private-set tool-setup scores, each model
  at its better path. Jais 3 7B (77.0%) and Fanar 2 27B (71.4%), both through the adapter.
- **Contamination check:** no path is much stronger on the public set than on the private one. The largest public lead
  is 2.4 points (Jais 3 3.7B, adapter).
- **Dubai and Riyadh:** on each of the 14 paths, the earlier result on Job Trial #1's Dubai scenarios lies inside the
  interval of the Riyadh public result.

## 4. Stage 2: the two finalists

### 4.1 Their numbers

| | Jais 3 7B | Fanar 2 27B |
| --- | --- | --- |
| Public, tool setup | 72.2% | 66.7% |
| Private, tool setup | 77.0% | 71.4% |
| Public, all three setups | 74.1% (280/378) | 65.9% (249/378) |

### 4.2 Blind human audit

Thirty scored conversations per model went to two paid Najdi reviewers, who saw neither the model nor the scorer's
judgement. The registered rule: each reviewer agrees with the scorer on success in at least 27 of 30 per model.

| | Reviewer 1 | Reviewer 2 |
| --- | --- | --- |
| Fanar 2 27B | 25/30 | 24/30 |
| Jais 3 7B | 24/30 | 25/30 |

No reviewer met the rule. All 22 disagreements run the same way: the scorer failed a conversation the reviewer judged a
success. The scorer therefore under-credits these models; their real success rates are likely higher than the figures
above, by an amount this trial does not measure.

### 4.3 Other checks

- **Critical-failure flags:** all 40 flags were reviewed (21 public, 19 private) and all 40 confirmed.
- **Reruns on a fresh machine:** Jais 3 7B gave the same outcome on 10 of 10 checked conversations and 26 of 28 reruns;
  Fanar 2 27B on 9 of 10 and 27 of 28 (26 of 28 with the same failure reasons). Replies were rarely word-for-word
  identical (4 and 3 of 10), but outcomes held.
- **Prayer-time slice** (6 scenarios × 3 repetitions, times given relative to prayers): with the date tool, Jais 3 7B
  66.7%, Fanar 2 27B 16.7%. The slice is small and its intervals are wide.
- **On a Mac** (Mac mini, Apple M4, 32 GB, rented): Jais 3 7B fits (9,380 MiB) and completed 76.2% of 42 tool-setup
  conversations (95% interval 64.3–88.1), with a median reply wait of 5.2 s against 0.6 s on the RTX 4090. Fanar 2 27B
  does not fit: swap rose after 3 conversations and the run stopped, as the registered rule requires.

### 4.4 Reference line (closed models, unranked)

Three closed models ran the public set only, at effort `medium`, 432 conversations each, through their providers' APIs.
They are a reference, not competitors, and get no verdict.

| Provider and model ID | Base | Table | Tool | Tool, after-check |
| --- | --- | --- | --- | --- |
| Anthropic claude-sonnet-5-5 | 95.2% | 99.2% | 98.4% | 100.0% |
| OpenAI gpt-6.2-sol | 100.0% | 100.0% | 100.0% | 100.0% |
| Google gemini-4-neon | 94.4% | 95.2% | 94.4% | 100.0% |

The after-check column is a labelled sensitivity analysis: each failed run was read by hand and scorer false negatives
were corrected. It is not the primary figure.

### 4.5 Cost per correct conversation (tool setup)

| Model | Cost per correct conversation |
| --- | --- |
| Jais 3 7B | USD 0.00063 |
| Fanar 2 27B | USD 0.00476 |
| OpenAI gpt-6.2-sol | USD 0.0150 |
| Anthropic claude-sonnet-5-5 | USD 0.0352 |
| Google gemini-4-neon | USD 0.0461 |

Open-weight cost is the active single-stream GPU time of the model calls (batch 1, no idle or operations overhead) at
the RunPod Secure Cloud on-demand rate for an RTX 4090, USD 0.89 per hour as read on 9 December 2026, not on the run
dates. API cost uses the providers' published token rates. Real self-hosted cost varies with utilisation and batching.
Per-call token counts and costs are in the public files, so every point can be recomputed.

## 5. What the numbers say

- The best open path completed 72.2% of public conversations (77.0% private) on the date-tool setup; the closed
  reference models completed 94.4–100% of the same public conversations.
- The scorer misses successes that humans see, so the open models' figures are lower bounds of uncertain size.
- Per correct conversation, under the cost definitions above, Jais 3 7B costs about 24 times less than the cheapest
  reference model and Fanar 2 27B about 3.2 times less.
- Of the two finalists, only Jais 3 7B fits a 32 GB Apple M4 Mac, with a median reply wait 8.7 times that on an
  RTX 4090.

## 6. Limits and disclosures

- **No verdict:** the audit rule was not met (4.2). Known scorer gaps are recorded for future trials; this trial is not
  re-scored.
- **Prayer-relative times** were left out of the main sets and tested only in the small slice (4.3).
- **The reference line** covers the public set only, at one effort level.
- **Private set:** on 10 December 2026, after every private run had finished, the flagged conversations from 15 of the
  42 private scenarios were uploaded by mistake to a third-party cloud service with model training switched off. They
  were not read, and the set stays sealed.
- **Machines:** stage 1 ran on two RTX 4090 machines after the first was ended by its provider; reply times compare
  within a set, not across machines.
- **Independence:** Miqyas accepts no money from labs whose models it tests (`docs/independence.md`).

## 7. Files

| What | Where |
| --- | --- |
| Registration and amendments | `trials/jt-02-riyadh-clinic.yaml` |
| Stage 1 results, page and recipe | `findings/jt02-riyadh-stage1/` |
| Stage 2 results, page and recipe | `findings/jt02-riyadh-stage2/` |
| Raw runs and scores | `results/jt02*` |
| Scorer | `scripts/score_v2.py` |
| Public scenarios | `corpus/` |

## 8. How to cite

Miqyas Lab (2026). *Job Trial #2: a Riyadh dental clinic's WhatsApp front desk, in Najdi Arabic.* Release `jt-02-v1.0`,
github.com/Miqyas-Lab/job-trials. The DOI is added here once the release is archived.
