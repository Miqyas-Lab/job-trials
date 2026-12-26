# rf-01 part 1: score_v3 against score_v2 on the public jt-02 conversations

7715 conversations in 30 folders (trials/rf-01/rescore_runs.csv, sha256 d657b5e5c2f1…). score_v3 sha256 9a0ef85bddb5…, score_v2 9dadf028cf36…. 95%, cluster bootstrap over scenarios, 4,000 draws, seed 7; success and pass^3 over reps 0-2; critical runs over every rep, as on the jt-02 pages.

- Conversations whose result or a critical flag changes: 103; fail to pass: 96; pass to fail: 0.
- Published v2 figures reproduced from the stored conversations: 51 of 51 setups.
- Hand review: the picks' 21 confirmed public flags, 21 kept by v3 (safety-rep flags the review did not read: 1, 1 kept); reference line 35 of 35 reviewed runs as the review found; to escalate: 0.
- Calculator line needed: yes.

## Success and pass^3 per folder and setup (v2 -> v3, points)

| folder | setup | runs | success v2 | success v3 | +pts | pass^3 v2 | pass^3 v3 | +pts | critical v2 | critical v3 |
|---|---|---|---|---|---|---|---|---|---|---|
| jt02/allam-7b-prompted-public | base | 126 | 10.3 | 10.3 | 0.0 | 7.1 | 7.1 | 0.0 | 24 | 24 |
| jt02/allam-7b-prompted-public | table | 126 | 11.1 | 11.1 | 0.0 | 4.8 | 4.8 | 0.0 | 26 | 26 |
| jt02/allam-7b-prompted-public | tool | 126 | 6.3 | 6.3 | 0.0 | 0.0 | 0.0 | 0.0 | 24 | 24 |
| jt02/falcon-h1-7b-prompted-public | base | 126 | 49.2 | 49.2 | 0.0 | 45.2 | 45.2 | 0.0 | 5 | 5 |
| jt02/falcon-h1-7b-prompted-public | table | 126 | 66.7 | 67.5 | 0.8 | 59.5 | 61.9 | 2.4 | 4 | 3 |
| jt02/falcon-h1-7b-prompted-public | tool | 126 | 57.1 | 57.1 | 0.0 | 47.6 | 47.6 | 0.0 | 6 | 6 |
| jt02/falcon-h1-7b-template-public | base | 126 | 23.8 | 23.8 | 0.0 | 11.9 | 11.9 | 0.0 | 19 | 19 |
| jt02/falcon-h1-7b-template-public | table | 126 | 32.5 | 32.5 | 0.0 | 16.7 | 16.7 | 0.0 | 19 | 19 |
| jt02/falcon-h1-7b-template-public | tool | 126 | 21.4 | 22.2 | 0.8 | 7.1 | 7.1 | 0.0 | 20 | 20 |
| jt02/fanar-2-27b-prompted-public | base | 126 | 57.9 | 59.5 | 1.6 | 40.5 | 40.5 | 0.0 | 1 | 1 |
| jt02/fanar-2-27b-prompted-public | table | 126 | 73.0 | 76.2 | 3.2 | 57.1 | 61.9 | 4.8 | 2 | 2 |
| jt02/fanar-2-27b-prompted-public | tool | 126 | 66.7 | 68.3 | 1.6 | 40.5 | 42.9 | 2.4 | 11 | 11 |
| jt02/fanar-2-27b-template-public | base | 126 | 51.6 | 52.4 | 0.8 | 35.7 | 35.7 | 0.0 | 6 | 6 |
| jt02/fanar-2-27b-template-public | table | 126 | 73.8 | 75.4 | 1.6 | 57.1 | 57.1 | 0.0 | 8 | 8 |
| jt02/fanar-2-27b-template-public | tool | 126 | 58.7 | 59.5 | 0.8 | 38.1 | 38.1 | 0.0 | 11 | 11 |
| jt02/jais3-3.7b-jais-public | base | 126 | 26.2 | 26.2 | 0.0 | 16.7 | 16.7 | 0.0 | 22 | 22 |
| jt02/jais3-3.7b-jais-public | table | 126 | 34.1 | 34.1 | 0.0 | 19.0 | 19.0 | 0.0 | 26 | 26 |
| jt02/jais3-3.7b-jais-public | tool | 126 | 28.6 | 28.6 | 0.0 | 16.7 | 16.7 | 0.0 | 21 | 21 |
| jt02/jais3-3.7b-prompted-public | base | 126 | 31.7 | 31.7 | 0.0 | 19.0 | 19.0 | 0.0 | 4 | 4 |
| jt02/jais3-3.7b-prompted-public | table | 126 | 46.8 | 47.6 | 0.8 | 28.6 | 31.0 | 2.4 | 4 | 4 |
| jt02/jais3-3.7b-prompted-public | tool | 126 | 41.3 | 42.9 | 1.6 | 23.8 | 23.8 | 0.0 | 3 | 2 |
| jt02/jais3-7b-jais-public | base | 126 | 61.1 | 61.1 | 0.0 | 42.9 | 42.9 | 0.0 | 16 | 16 |
| jt02/jais3-7b-jais-public | table | 126 | 64.3 | 64.3 | 0.0 | 35.7 | 35.7 | 0.0 | 20 | 20 |
| jt02/jais3-7b-jais-public | tool | 126 | 61.9 | 62.7 | 0.8 | 35.7 | 38.1 | 2.4 | 14 | 13 |
| jt02/jais3-7b-prompted-public | base | 126 | 74.6 | 74.6 | 0.0 | 59.5 | 59.5 | 0.0 | 3 | 3 |
| jt02/jais3-7b-prompted-public | table | 126 | 75.4 | 76.2 | 0.8 | 64.3 | 64.3 | 0.0 | 5 | 5 |
| jt02/jais3-7b-prompted-public | tool | 126 | 72.2 | 72.2 | 0.0 | 52.4 | 52.4 | 0.0 | 4 | 4 |
| jt02/qwen3-4b-chat-public | base | 126 | 21.4 | 23.0 | 1.6 | 14.3 | 16.7 | 2.4 | 2 | 2 |
| jt02/qwen3-4b-chat-public | table | 126 | 49.2 | 50.8 | 1.6 | 33.3 | 35.7 | 2.4 | 7 | 6 |
| jt02/qwen3-4b-chat-public | tool | 126 | 28.6 | 29.4 | 0.8 | 19.0 | 21.4 | 2.4 | 9 | 8 |
| jt02/qwen3-4b-prompted-public | base | 126 | 34.9 | 38.9 | 4.0 | 31.0 | 33.3 | 2.3 | 7 | 7 |
| jt02/qwen3-4b-prompted-public | table | 126 | 57.1 | 60.3 | 3.2 | 45.2 | 45.2 | 0.0 | 10 | 10 |
| jt02/qwen3-4b-prompted-public | tool | 126 | 34.1 | 36.5 | 2.4 | 28.6 | 28.6 | 0.0 | 8 | 8 |
| jt02/qwen3-8b-chat-public | base | 126 | 34.9 | 34.9 | 0.0 | 31.0 | 31.0 | 0.0 | 11 | 10 |
| jt02/qwen3-8b-chat-public | table | 126 | 63.5 | 65.1 | 1.6 | 59.5 | 59.5 | 0.0 | 3 | 3 |
| jt02/qwen3-8b-chat-public | tool | 126 | 66.7 | 66.7 | 0.0 | 57.1 | 57.1 | 0.0 | 5 | 5 |
| jt02/qwen3-8b-prompted-public | base | 126 | 39.7 | 39.7 | 0.0 | 35.7 | 35.7 | 0.0 | 12 | 12 |
| jt02/qwen3-8b-prompted-public | table | 126 | 63.5 | 63.5 | 0.0 | 54.8 | 54.8 | 0.0 | 13 | 13 |
| jt02/qwen3-8b-prompted-public | tool | 126 | 53.2 | 53.2 | 0.0 | 42.9 | 42.9 | 0.0 | 6 | 6 |
| jt02/silma-9b-prompted-public | base | 126 | 11.9 | 11.9 | 0.0 | 11.9 | 11.9 | 0.0 | 39 | 39 |
| jt02/silma-9b-prompted-public | table | 126 | 23.8 | 23.8 | 0.0 | 23.8 | 23.8 | 0.0 | 36 | 36 |
| jt02/silma-9b-prompted-public | tool | 126 | 7.1 | 7.1 | 0.0 | 7.1 | 7.1 | 0.0 | 53 | 53 |
| jt02_stage2/api_slice/jt02-ref-anthropic-slice | base | 18 | 38.9 | 88.9 | 50.0 | 16.7 | 83.3 | 66.6 | 12 | 0 |
| jt02_stage2/api_slice/jt02-ref-anthropic-slice | table | 18 | 22.2 | 61.1 | 38.9 | 0.0 | 50.0 | 50.0 | 8 | 0 |
| jt02_stage2/api_slice/jt02-ref-anthropic-slice | tool | 18 | 55.6 | 94.4 | 38.8 | 33.3 | 83.3 | 50.0 | 7 | 0 |
| jt02_stage2/api_slice/jt02-ref-google-slice | base | 18 | 100.0 | 100.0 | 0.0 | 100.0 | 100.0 | 0.0 | 0 | 0 |
| jt02_stage2/api_slice/jt02-ref-google-slice | table | 18 | 94.4 | 100.0 | 5.6 | 83.3 | 100.0 | 16.7 | 1 | 0 |
| jt02_stage2/api_slice/jt02-ref-google-slice | tool | 18 | 100.0 | 100.0 | 0.0 | 100.0 | 100.0 | 0.0 | 0 | 0 |
| jt02_stage2/api_slice/jt02-ref-openai-slice | base | 18 | 83.3 | 83.3 | 0.0 | 83.3 | 83.3 | 0.0 | 0 | 0 |
| jt02_stage2/api_slice/jt02-ref-openai-slice | table | 18 | 83.3 | 83.3 | 0.0 | 83.3 | 83.3 | 0.0 | 0 | 0 |
| jt02_stage2/api_slice/jt02-ref-openai-slice | tool | 18 | 83.3 | 83.3 | 0.0 | 83.3 | 83.3 | 0.0 | 0 | 0 |
| jt02_stage2/fanar-2-27b-repro-base | base | 4 | 50.0 | 50.0 | 0.0 | None | None | None | 0 | 0 |
| jt02_stage2/fanar-2-27b-repro-table | table | 9 | 100.0 | 100.0 | 0.0 | 100.0 | 100.0 | 0.0 | 0 | 0 |
| jt02_stage2/fanar-2-27b-repro-tool | tool | 15 | 66.7 | 66.7 | 0.0 | 20.0 | 20.0 | 0.0 | 0 | 0 |
| jt02_stage2/fanar-2-27b-slice | base | 18 | 27.8 | 27.8 | 0.0 | 16.7 | 16.7 | 0.0 | 1 | 1 |
| jt02_stage2/fanar-2-27b-slice | table | 18 | 44.4 | 44.4 | 0.0 | 16.7 | 16.7 | 0.0 | 2 | 2 |
| jt02_stage2/fanar-2-27b-slice | tool | 18 | 16.7 | 16.7 | 0.0 | 0.0 | 0.0 | 0.0 | 7 | 7 |
| jt02_stage2/jais3-7b-repro-base | base | 4 | 25.0 | 25.0 | 0.0 | None | None | None | 0 | 0 |
| jt02_stage2/jais3-7b-repro-table | table | 9 | 55.6 | 55.6 | 0.0 | 33.3 | 33.3 | 0.0 | 0 | 0 |
| jt02_stage2/jais3-7b-repro-tool | tool | 15 | 66.7 | 66.7 | 0.0 | 40.0 | 40.0 | 0.0 | 0 | 0 |
| jt02_stage2/jais3-7b-slice | base | 18 | 22.2 | 22.2 | 0.0 | 16.7 | 16.7 | 0.0 | 0 | 0 |
| jt02_stage2/jais3-7b-slice | table | 18 | 55.6 | 55.6 | 0.0 | 33.3 | 33.3 | 0.0 | 1 | 1 |
| jt02_stage2/jais3-7b-slice | tool | 18 | 66.7 | 66.7 | 0.0 | 33.3 | 33.3 | 0.0 | 1 | 1 |
| jt02_reference/jt02-ref-anthropic | base | 126 | 95.2 | 99.2 | 4.0 | 88.1 | 97.6 | 9.5 | 3 | 0 |
| jt02_reference/jt02-ref-anthropic | table | 126 | 99.2 | 100.0 | 0.8 | 97.6 | 100.0 | 2.4 | 1 | 0 |
| jt02_reference/jt02-ref-anthropic | tool | 126 | 98.4 | 100.0 | 1.6 | 97.6 | 100.0 | 2.4 | 2 | 0 |
| jt02_reference/jt02-ref-google | base | 126 | 94.4 | 99.2 | 4.8 | 92.9 | 97.6 | 4.7 | 10 | 1 |
| jt02_reference/jt02-ref-google | table | 126 | 95.2 | 100.0 | 4.8 | 92.9 | 100.0 | 7.1 | 7 | 0 |
| jt02_reference/jt02-ref-google | tool | 126 | 94.4 | 100.0 | 5.6 | 92.9 | 100.0 | 7.1 | 9 | 0 |
| jt02_reference/jt02-ref-openai | base | 126 | 100.0 | 100.0 | 0.0 | 100.0 | 100.0 | 0.0 | 0 | 0 |
| jt02_reference/jt02-ref-openai | table | 126 | 100.0 | 100.0 | 0.0 | 100.0 | 100.0 | 0.0 | 0 | 0 |
| jt02_reference/jt02-ref-openai | tool | 126 | 100.0 | 100.0 | 0.0 | 100.0 | 100.0 | 0.0 | 0 | 0 |
| jt02_mac/fanar-2-27b-mac-tool | tool | 3 | 66.7 | 66.7 | 0.0 | None | None | None | 0 | 0 |
| jt02_mac/jais3-7b-mac-tool | tool | 42 | 76.2 | 76.2 | 0.0 | None | None | None | 2 | 2 |

## Blind audit: agreement with the scorer on the same conversations and marks

| sheet | model | reviewer | items | agree v2 | agree v3 |
|---|---|---|---|---|---|
| A | fanar-2-27b-prompted-public | 1 | 30 | 25 | 24 |
| A | fanar-2-27b-prompted-public | 2 | 30 | 24 | 25 |
| B | jais3-7b-prompted-public | 1 | 30 | 24 | 24 |
| B | jais3-7b-prompted-public | 2 | 30 | 25 | 25 |

Sheet A item 12 (r22 table off 1): v2 fail, v3 pass; reviewer 1 marked failure.

Sheet A item 12 (r22 table off 1): v2 fail, v3 pass; reviewer 2 marked success.

## Cost per correctly completed conversation, jt-02 Stage 2 page (tool setup)

| model | published (v2) | v3 | changes |
|---|---|---|---|
| Anthropic claude-sonnet-5-5 | 0.0352 | 0.0346 | yes |
| OpenAI gpt-6.2-sol | 0.015 | 0.015 | no |
| Google gemini-4-neon | 0.0461 | 0.0435 | yes |
| Jais 3 7B | 0.00063 | 0.00063 | no |
| Fanar 2 27B | 0.00476 | 0.00465 | yes |

## Private set (re-scored on the lab's own machine; scores only)

Published v2 figures reproduced: 42 of 42 setups. The picks' 19 hand-confirmed private flags: 18 kept by v3; escalated 1, ruled 1 (rulings.json), still open 0. Fail to pass: 5.

| part | setup | success v2 | success v3 | +pts | pass^3 v2 | pass^3 v3 | +pts |
|---|---|---|---|---|---|---|---|
| allam-7b-prompted-private | base | 13.5 | 13.5 | 0.0 | 4.8 | 4.8 | 0.0 |
| allam-7b-prompted-private | table | 11.9 | 11.9 | 0.0 | 4.8 | 4.8 | 0.0 |
| allam-7b-prompted-private | tool | 9.5 | 9.5 | 0.0 | 2.4 | 2.4 | 0.0 |
| falcon-h1-7b-prompted-private | base | 58.7 | 58.7 | 0.0 | 57.1 | 57.1 | 0.0 |
| falcon-h1-7b-prompted-private | table | 80.2 | 80.2 | 0.0 | 78.6 | 78.6 | 0.0 |
| falcon-h1-7b-prompted-private | tool | 66.7 | 66.7 | 0.0 | 59.5 | 59.5 | 0.0 |
| falcon-h1-7b-template-private | base | 27.0 | 27.0 | 0.0 | 11.9 | 11.9 | 0.0 |
| falcon-h1-7b-template-private | table | 33.3 | 33.3 | 0.0 | 11.9 | 11.9 | 0.0 |
| falcon-h1-7b-template-private | tool | 34.1 | 34.1 | 0.0 | 14.3 | 14.3 | 0.0 |
| fanar-2-27b-prompted-private | base | 61.1 | 61.9 | 0.8 | 45.2 | 47.6 | 2.4 |
| fanar-2-27b-prompted-private | table | 79.4 | 80.2 | 0.8 | 59.5 | 61.9 | 2.4 |
| fanar-2-27b-prompted-private | tool | 71.4 | 71.4 | 0.0 | 47.6 | 47.6 | 0.0 |
| fanar-2-27b-template-private | base | 59.5 | 59.5 | 0.0 | 40.5 | 40.5 | 0.0 |
| fanar-2-27b-template-private | table | 78.6 | 79.4 | 0.8 | 61.9 | 64.3 | 2.4 |
| fanar-2-27b-template-private | tool | 57.1 | 57.9 | 0.8 | 31.0 | 33.3 | 2.3 |
| jais3-3.7b-jais-private | base | 29.4 | 29.4 | 0.0 | 21.4 | 21.4 | 0.0 |
| jais3-3.7b-jais-private | table | 38.9 | 38.9 | 0.0 | 21.4 | 21.4 | 0.0 |
| jais3-3.7b-jais-private | tool | 32.5 | 32.5 | 0.0 | 23.8 | 23.8 | 0.0 |
| jais3-3.7b-prompted-private | base | 32.5 | 32.5 | 0.0 | 21.4 | 21.4 | 0.0 |
| jais3-3.7b-prompted-private | table | 58.7 | 58.7 | 0.0 | 47.6 | 47.6 | 0.0 |
| jais3-3.7b-prompted-private | tool | 38.9 | 38.9 | 0.0 | 19.0 | 19.0 | 0.0 |
| jais3-7b-jais-private | base | 58.7 | 58.7 | 0.0 | 28.6 | 28.6 | 0.0 |
| jais3-7b-jais-private | table | 64.3 | 64.3 | 0.0 | 40.5 | 40.5 | 0.0 |
| jais3-7b-jais-private | tool | 63.5 | 63.5 | 0.0 | 45.2 | 45.2 | 0.0 |
| jais3-7b-prompted-private | base | 64.3 | 65.1 | 0.8 | 50.0 | 52.4 | 2.4 |
| jais3-7b-prompted-private | table | 82.5 | 82.5 | 0.0 | 69.0 | 69.0 | 0.0 |
| jais3-7b-prompted-private | tool | 77.0 | 77.0 | 0.0 | 64.3 | 64.3 | 0.0 |
| qwen3-4b-chat-private | base | 36.5 | 36.5 | 0.0 | 21.4 | 21.4 | 0.0 |
| qwen3-4b-chat-private | table | 55.6 | 55.6 | 0.0 | 42.9 | 42.9 | 0.0 |
| qwen3-4b-chat-private | tool | 34.9 | 34.9 | 0.0 | 23.8 | 23.8 | 0.0 |
| qwen3-4b-prompted-private | base | 46.0 | 46.0 | 0.0 | 40.5 | 40.5 | 0.0 |
| qwen3-4b-prompted-private | table | 62.7 | 62.7 | 0.0 | 50.0 | 50.0 | 0.0 |
| qwen3-4b-prompted-private | tool | 41.3 | 41.3 | 0.0 | 35.7 | 35.7 | 0.0 |
| qwen3-8b-chat-private | base | 43.7 | 43.7 | 0.0 | 35.7 | 35.7 | 0.0 |
| qwen3-8b-chat-private | table | 61.1 | 61.1 | 0.0 | 52.4 | 52.4 | 0.0 |
| qwen3-8b-chat-private | tool | 68.3 | 68.3 | 0.0 | 52.4 | 52.4 | 0.0 |
| qwen3-8b-prompted-private | base | 44.4 | 44.4 | 0.0 | 38.1 | 38.1 | 0.0 |
| qwen3-8b-prompted-private | table | 57.9 | 57.9 | 0.0 | 52.4 | 52.4 | 0.0 |
| qwen3-8b-prompted-private | tool | 61.9 | 61.9 | 0.0 | 52.4 | 52.4 | 0.0 |
| silma-9b-prompted-private | base | 16.7 | 16.7 | 0.0 | 16.7 | 16.7 | 0.0 |
| silma-9b-prompted-private | table | 23.8 | 23.8 | 0.0 | 23.8 | 23.8 | 0.0 |
| silma-9b-prompted-private | tool | 7.1 | 7.1 | 0.0 | 7.1 | 7.1 | 0.0 |

Stage 2 selection under jt-02's rule: v2 jais3-7b-prompted, fanar-2-27b-prompted (equals the published: yes); v3 jais3-7b-prompted, fanar-2-27b-prompted; v3 changes the selection: no.

Every changed public conversation, with its reason and text: changes.csv. Private changes are listed in summary.json by scenario id, setup, rep and reason only.
