---
license: mit
language:
- ar
- en
pretty_name: "Miqyas Lab — Miqyas Job Trials (jt-02)"
tags:
- arabic
- najdi-arabic
- evaluation
- agents
- tool-use
---

# Miqyas Lab — Miqyas Job Trials (jt-02)

Job Trial #2 from [Miqyas Lab](https://miqyaslab.com/en/) (مختبر مقياس), an independent lab in the United Arab Emirates
that tests AI models on real work in Arabic and publishes every conversation: open Arabic models as the WhatsApp front
desk of a dental clinic in Riyadh, with patients writing in Najdi Arabic. Numbers only, no verdict.

- Stage 1: We ran eight open Arabic models as the WhatsApp front desk of a Riyadh dental clinic, with patients writing in Najdi Arabic, through both tool-calling paths where a model has both. On the private scenarios with the date tool, Jais 3 7B came first at 77% and Fanar 2 27B second at 71.4%, so both moved to stage 2 by a rule registered before any result. This is a Quick Trial: numbers only, no verdict.
- Stage 2: We put the two finalists of stage 1, Jais 3 7B and Fanar 2 27B, through blind human review, reruns and a Mac, beside three closed models as a reference. With the date tool, Jais 3 7B completed 72.2% of the public conversations and Fanar 2 27B 66.7%; the reference models completed 94.4% to 100%. No reviewer met the registered agreement rule with the automatic scorer, so the results are final: numbers only, no verdict.

## Stage 2 at a glance (date tool)

| Model | Snapshot tested | Public (%) | Private (%) | Cost per correct (US dollars) |
| --- | --- | --- | --- | --- |
| Jais 3 7B | `a8caa7fecf38d064f216f66d3d59641c1fbefdca9756af0703f4a872ab852eeb` | 72.2 | 77.0 | 0.00063 |
| Fanar 2 27B | `582453644729b1e1d69cdbc7b37722a06f6ed87b09b135c23468df0591520c00` | 66.7 | 71.4 | 0.00476 |
| Anthropic | `claude-sonnet-5-5` | 98.4 | not run (public only) | 0.0352 |
| OpenAI | `gpt-6.2-sol` | 100.0 | not run (public only) | 0.015 |
| Google | `gemini-4-neon` | 94.4 | not run (public only) | 0.0461 |

The closed models are a reference only: public scenarios, unranked, no verdict. Open-model cost is active RTX 4090
time at the published hourly rental rate; closed-model cost is published token rates.

## Source

Everything is in [github.com/Miqyas-Lab/job-trials](https://github.com/Miqyas-Lab/job-trials): the registration
(`trials/jt-02-riyadh-clinic.yaml`), the results (`findings/jt02-riyadh-stage1/`, `findings/jt02-riyadh-stage2/`),
the raw runs and scores (`results/jt02*`), the scorer (`scripts/score_v2.py`) and the public scenarios. The private
scenarios stay sealed and are not published. Pages: https://miqyaslab.com/en/findings/jt02-riyadh-stage2/ and https://miqyaslab.com/en/findings/jt02-riyadh-stage1/; technical summary:
`docs/jt02_technical_summary.md`.

## Citation

Release jt-02-v1.0, archived on Zenodo: https://doi.org/10.5281/zenodo.25299282

```bibtex
@misc{miqyaslab_jt02_riyadh_stage2_2026,
  title        = {Miqyas Lab — Miqyas Job Trials (jt-02 · stage 2): Job Trial #2, stage 2: Jais 3 7B and Fanar 2 27B under blind human review},
  author       = {{Miqyas Lab}},
  year         = {2026},
  howpublished = {\url{https://miqyaslab.com/findings/jt02-riyadh-stage2/}},
  doi          = {10.5281/zenodo.25299282},
  note         = {Release jt-02-v1.0, https://github.com/Miqyas-Lab/job-trials}
}
```

Miqyas Lab is not affiliated with Miqyas Al Dhad or with Miqyas, the Saudi clothing-sizing company.
