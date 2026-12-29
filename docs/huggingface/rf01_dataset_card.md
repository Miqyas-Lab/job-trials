---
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

We ran every conversation at the Riyadh clinic four times. With a calendar in the prompt, Jais 3 7B completed 75.6% of the conversations and succeeded all four times in 57.1% of the scenarios; Fanar 2 27B completed 79.2% and succeeded all four times in 54.8%. A hand review confirmed every critical error the scorer flagged, 68 of 68.

## Results

Success in one conversation and in all four, over 42 public scenarios (%), with 95% intervals from redrawing scenarios:

| Model | Setup | Once | All four times | Conversations with a critical error |
| --- | --- | --- | --- | --- |
| Jais 3 7B | no help | 70.8 [60.1, 81.0] | 45.2 [31.0, 59.5] | 11 of 168 |
| Jais 3 7B | calendar | 75.6 [64.9, 85.7] | 57.1 [42.9, 71.4] | 8 of 168 |
| Jais 3 7B | date tool | 63.1 [52.4, 73.8] | 40.5 [26.2, 54.8] | 16 of 168 |
| Fanar 2 27B | no help | 60.1 [48.2, 71.4] | 35.7 [21.4, 50.0] | 4 of 168 |
| Fanar 2 27B | calendar | 79.2 [69.6, 87.5] | 54.8 [40.5, 69.0] | 3 of 168 |
| Fanar 2 27B | date tool | 63.1 [51.8, 73.8] | 35.7 [21.4, 50.0] | 13 of 168 |
| claude-sonnet-5-5 (reference) | date tool | 96.4 [90.5, 100.0] | 95.2 [88.1, 100.0] | 2 of 168 |
| gpt-6.2-sol (reference) | date tool | 100.0 [100.0, 100.0] | 100.0 [100.0, 100.0] | 0 of 168 |
| gemini-4-neon (reference) | date tool | 100.0 [100.0, 100.0] | 100.0 [100.0, 100.0] | 0 of 168 |

The closed models are a reference only: date-tool setup, unranked, no verdict.

## What is in it

- `conversations`: 1,512 conversations, one per row: model, setup, scenario, repeat (5 to 8), the patient's and the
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
(`scripts/score_v3.py`) are in [github.com/Miqyas-Lab/job-trials](https://github.com/Miqyas-Lab/job-trials). Page: https://miqyaslab.com/en/findings/rf01-reliability-floor/

## Citation

```bibtex
@misc{miqyaslab_rf01_reliability_floor_2026,
  title        = {Miqyas Lab — Miqyas Job Trials (rf-01): If each conversation is run four times, how often does a model succeed all four times?},
  author       = {{Miqyas Lab}},
  year         = {2026},
  howpublished = {\url{https://miqyaslab.com/findings/rf01-reliability-floor/}},
  note         = {https://github.com/Miqyas-Lab/job-trials}
}
```

Miqyas Lab is not affiliated with Miqyas Al Dhad or with Miqyas, the Saudi clothing-sizing company.
