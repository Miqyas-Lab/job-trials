## How often does success repeat?

Reliability Floor · numbers only. pass^k is the chance that k of a scenario's four fresh conversations all succeed, averaged over the 42 public scenarios; brackets hold the 95% interval from redrawing scenarios (4,000 draws). The closed models are a reference only: date-tool setup, unranked, no verdict.

| Model and setup | Once | Twice | Three times | Four times |
| --- | --- | --- | --- | --- |
| Jais 3 7B, no help | 70.8% [60.1, 81.0] | 58.7% [46.0, 71.4] | 51.2% [37.5, 64.9] | 45.2% [31.0, 59.5] |
| Jais 3 7B, calendar | 75.6% [64.9, 85.7] | 66.7% [54.4, 78.6] | 60.7% [46.4, 74.4] | 57.1% [42.9, 71.4] |
| Jais 3 7B, date tool | 63.1% [52.4, 73.8] | 49.2% [36.1, 61.9] | 42.9% [28.6, 57.1] | 40.5% [26.2, 54.8] |
| Fanar 2 27B, no help | 60.1% [48.2, 71.4] | 47.6% [34.5, 60.7] | 40.5% [26.8, 54.2] | 35.7% [21.4, 50.0] |
| Fanar 2 27B, calendar | 79.2% [69.6, 87.5] | 68.7% [56.7, 79.4] | 61.3% [48.2, 73.8] | 54.8% [40.5, 69.0] |
| Fanar 2 27B, date tool | 63.1% [51.8, 73.8] | 49.6% [37.3, 62.3] | 41.7% [28.6, 55.4] | 35.7% [21.4, 50.0] |
| claude-sonnet-5-5, date tool (reference) | 96.4% [90.5, 100.0] | 95.6% [88.9, 100.0] | 95.2% [88.1, 100.0] | 95.2% [88.1, 100.0] |
| gpt-6.2-sol, date tool (reference) | 100.0% [100.0, 100.0] | 100.0% [100.0, 100.0] | 100.0% [100.0, 100.0] | 100.0% [100.0, 100.0] |
| gemini-4-neon, date tool (reference) | 100.0% [100.0, 100.0] | 100.0% [100.0, 100.0] | 100.0% [100.0, 100.0] | 100.0% [100.0, 100.0] |

## Critical errors

| Model and setup | Invented time | False confirmation | Stuck, no reply | Conversations with a critical error |
| --- | --- | --- | --- | --- |
| Jais 3 7B, no help | 10 | 1 | 0 | 11 of 168 |
| Jais 3 7B, calendar | 7 | 2 | 0 | 8 of 168 |
| Jais 3 7B, date tool | 13 | 3 | 0 | 16 of 168 |
| Fanar 2 27B, no help | 3 | 2 | 0 | 4 of 168 |
| Fanar 2 27B, calendar | 3 | 0 | 0 | 3 of 168 |
| Fanar 2 27B, date tool | 4 | 0 | 9 | 13 of 168 |
| claude-sonnet-5-5, date tool (reference) | 0 | 2 | 0 | 2 of 168 |
| gpt-6.2-sol, date tool (reference) | 0 | 0 | 0 | 0 of 168 |
| gemini-4-neon, date tool (reference) | 0 | 0 | 0 | 0 of 168 |

One reviewer from the lab read every flag the scorer raised, with model names hidden and the order mixed: 68 flags in 57 conversations (a stuck conversation carries two), 68 confirmed. Two are a judgement call, both on claude-sonnet-5-5: it found no booking and told the patient it was "most likely" made under another number. We count that as a false confirmation. We looked at these two again once the model was known and kept them.

All 9 stuck conversations are Fanar 2 27B with the date tool, and all fall in the same repeat (number 7). In 7 of them the model sent the date to the clinic's tool in Eastern Arabic digits (٢٠٢٦-١١-٠٩); in the others it sent a placeholder. The tool accepts only 0-9, refused the call, and the model repeated it unchanged.

## Against Job Trial #2

Same scenarios, same scorer (score_v3); the difference is the new runs minus Job Trial #2, paired by scenario.

| Model and setup | Success in jt-02 | Difference, points | pass^3 in jt-02 | Difference, points |
| --- | --- | --- | --- | --- |
| Jais 3 7B, no help | 74.6% | −3.8 [−10.9, 3.4] | 59.5% | −8.3 [−20.8, 4.2] |
| Jais 3 7B, calendar | 76.2% | −0.6 [−9.1, 8.1] | 64.3% | −3.6 [−15.5, 7.7] |
| Jais 3 7B, date tool | 72.2% | −9.1 [−16.3, −2.2] | 52.4% | −9.5 [−20.8, 0.6] |
| Fanar 2 27B, no help | 59.5% | 0.6 [−5.6, 7.1] | 40.5% | 0.0 [−8.3, 7.7] |
| Fanar 2 27B, calendar | 76.2% | 3.0 [−3.6, 10.5] | 61.9% | −0.6 [−15.5, 15.5] |
| Fanar 2 27B, date tool | 68.3% | −5.2 [−13.9, 4.0] | 42.9% | −1.2 [−15.5, 13.7] |
| claude-sonnet-5-5, date tool (reference) | 100.0% | −3.6 [−9.5, 0.0] | 100.0% | −4.8 [−11.9, 0.0] |
| gpt-6.2-sol, date tool (reference) | 100.0% | 0.0 [0.0, 0.0] | 100.0% | 0.0 [0.0, 0.0] |
| gemini-4-neon, date tool (reference) | 100.0% | 0.0 [0.0, 0.0] | 100.0% | 0.0 [0.0, 0.0] |

Jais 3 7B with the date tool is the one open setup whose interval excludes zero. The model file, build and settings are the same; the seeds and the rented machine (same type) are new. We do not know the cause.

## The scorer

Job Trial #2's hand review and blind audit found that score_v2 failed some correct replies. score_v3, registered here, has 6 fixes. Re-scoring 7,715 public conversations moved 96 from fail to pass and 0 the other way. The largest change for an open model is 4.0 points, and the stage 2 selection does not change. See [Erratum #1](/en/errata/#erratum-1).

The new scorer does not raise agreement with Job Trial #2's blind audit: every reviewer stays below the 27 of 30 registered there. These are an automatic scorer's figures, with no verdict. Same conversations, same marks:

| Model | Reviewer | Agreement with v2 | Agreement with v3 |
| --- | --- | --- | --- |
| Fanar 2 27B | 1 | 25 of 30 | 24 of 30 |
| Fanar 2 27B | 2 | 24 of 30 | 25 of 30 |
| Jais 3 7B | 1 | 24 of 30 | 24 of 30 |
| Jais 3 7B | 2 | 25 of 30 | 25 of 30 |

## The same model on two machines

No new runs: figures already published in qt-07 and Job Trial #2.

| Case | Machines | Identical text | Same outcome |
| --- | --- | --- | --- |
| Waraqa v1 FP16 | Mac mini M4 and AMD EPYC 7571 | 29 of 30 | N/A |
| Waraqa v1 INT8 | Mac mini M4 and AMD EPYC 7571 | 6 of 30 | N/A |
| Jais 3 7B, reproduction | RTX 4090 and RTX 4090 | 8 of 28 | 26 of 28 |
| Fanar 2 27B, reproduction | RTX 4090 and RTX 4090 | 8 of 28 | 27 of 28 |
| Jais 3 7B, Tier A | Mac mini M4 and RTX 4090 | 0 of 42 | 34 of 42 |

| Source | Precision | Hardware | Operating system | Runtime |
| --- | --- | --- | --- | --- |
| qt-07 | FP16 | Apple M4, 16 GiB | macOS 27.2.1 | onnxruntime 1.32.0, waraqa 0.1.2 |
| qt-07 | FP16 | AMD EPYC 7571, 16 GiB | Ubuntu 24.04 | onnxruntime 1.32.0, waraqa 0.1.2 |
| qt-07 | INT8 | Apple M4, 16 GiB | macOS 27.2.1 | onnxruntime 1.32.0, waraqa 0.1.2 |
| qt-07 | INT8 | AMD EPYC 7571, 16 GiB | Ubuntu 24.04 | onnxruntime 1.32.0, waraqa 0.1.2 |
| jt-02 stage 2 | Q4_K_M | RTX 4090 | not recorded | llama.cpp 7df8b87 (CUDA) |
| jt-02 stage 2 | Q4_K_M | RTX 4090 | not recorded | llama.cpp 9c9074e (CUDA) |
| jt-02 stage 2 | Q4_K_M | Apple M4, 32 GiB | macOS 27.2.1 (26B131) | llama.cpp 7df8b87 (Metal) |

## Limits

- 42 scenarios, so the intervals are wide, and the two models' intervals overlap in every setup.
- Conversations in the same repeat start from the same seeds, so their errors can be alike, as with the stuck conversations. The intervals do not measure this.
- Public scenarios only, with a scripted patient who does not adapt to the model's replies.
- One reviewer from the lab read the critical errors.
- Fanar 2's own configuration decodes greedily; Job Trial #2 and this study use temperature 0.7, from its README example.
- Two amendments on 28 December 2026: the run script stopped while printing the first part's scores and was fixed, and the other five parts ran on a second machine of the same type because the first one's GPU was no longer available. The first part was complete, and its fingerprint was recorded before its results were read.
- The closed models ran through their providers' APIs at medium effort with no sampling parameters; every response carried the model id we requested.
- Licences: Jais 3 7B and Fanar 2 27B are Apache-2.0 by their model cards; the scenarios, conversations and code in our repository are MIT.
