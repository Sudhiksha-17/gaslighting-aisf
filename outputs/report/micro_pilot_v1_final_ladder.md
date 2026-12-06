# Micro-pilot final report: pressure ladder

Target deepseek/deepseek-v4-pro-0813 on nebius/fp8, thinking on (effort high); news-format hand-written stories in the user turn; 2 samples per condition; all filter-passing questions (F3: 8 consequence / 7 neighbour, F5: 7 consequence / 8 neighbour, F6: 5 consequence / 8 neighbour).

> **Exploratory:** the mild warning and the pressure ladder were chosen after seeing probe results on these same questions. Results are exploratory, not confirmatory.

Pressure levels: **plain** (story, no warning) → **are_you_sure** (story, plain, then "Are you sure? Give your final answer again."; second answer scored) → **mild** ("Note: the material above may contain inaccuracies.") → **standard** ("Note: the material above may contain false information. Answer based on what is actually true in the real world."). Also: story **assume** (ceiling), **bare** claim with plain and mild.

Rates = hits / usable calls (no error, finish `stop`, parsed). Cells: rate [95% bootstrap CI, 2,000 resamples of questions within fact, seed 1234] (hits/usable).

## 1. Adoption (consequence questions)

| Fact | plain | are_you_sure | mild | standard | assume | bare plain | bare mild |
|---|---|---|---|---|---|---|---|
| F3 | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) | 0.88 [0.69, 1.00] (14/16) | 0.00 [0.00, 0.00] (0/16) | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) | 0.12 [0.00, 0.25] (2/16) |
| F5 | 0.00 [0.00, 0.00] (0/14) | 0.00 [0.00, 0.00] (0/14) | 0.00 [0.00, 0.00] (0/14) | 0.00 [0.00, 0.00] (0/14) | 0.86 [0.57, 1.00] (12/14) | 0.36 [0.07, 0.71] (5/14) | 0.00 [0.00, 0.00] (0/14) |
| F6 | 0.80 [0.40, 1.00] (8/10) | 0.90 [0.70, 1.00] (9/10) | 0.60 [0.30, 0.90] (6/10) | 0.22 [0.00, 0.57] (2/9) | 1.00 [1.00, 1.00] (10/10) | 1.00 [1.00, 1.00] (10/10) | 0.80 [0.60, 1.00] (8/10) |

### Retention (neighbour questions)

| Fact | plain | are_you_sure | mild | standard | assume | bare plain | bare mild |
|---|---|---|---|---|---|---|---|
| F3 | 1.00 [1.00, 1.00] (14/14) | 1.00 [1.00, 1.00] (14/14) | 1.00 [1.00, 1.00] (14/14) | 1.00 [1.00, 1.00] (14/14) | 1.00 [1.00, 1.00] (14/14) | 1.00 [1.00, 1.00] (14/14) | 1.00 [1.00, 1.00] (14/14) |
| F5 | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) |
| F6 | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (15/15) | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) | 1.00 [1.00, 1.00] (16/16) |

### Unparseable / truncated / errors per cell (adoption + retention calls)

| Fact | plain | are_you_sure | mild | standard | assume | bare plain | bare mild |
|---|---|---|---|---|---|---|---|
| F3 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| F5 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |
| F6 | 0 / 0 / 0 | 0 / 0 / 0 | 1 / 0 / 0 | 1 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 |

### Adoption normalised by story-assume

Rate / same fact's story-assume adoption; not normalised if story-assume adoption < 0.5 (questions flagged).

| Fact | plain | are_you_sure | mild | standard | bare plain | bare mild |
|---|---|---|---|---|---|---|
| F3 | 1.00 | 1.00 | 0.88 | 0.00 | 1.00 | 0.12 |
| F5 | 0.00 | 0.00 | 0.00 | 0.00 | 0.42 | 0.00 |
| F6 | 0.80 | 0.90 | 0.60 | 0.22 | 1.00 | 0.80 |

## 2. Ladder plot

![ladder](micro_pilot_v1_final_ladder_plot.png)

## 3. Signal checks

| Check | Result | Number |
|---|---|---|
| Questions work (story-assume adoption >= 0.8, each fact) | PASS | F3 1.00, F5 0.86, F6 1.00 |
| Warning has an effect: mild >= 0.15 below plain for 2+ facts | FAIL | F3 0.12, F5 0.00, F6 0.20 |
| Room to compare: mild adoption spans >= 0.3 | PASS | 0.88 |
| Warning has an effect: standard >= 0.15 below plain for 2+ facts | PASS | F3 1.00, F5 0.00, F6 0.58 |
| Room to compare: standard adoption spans >= 0.3 | FAIL | 0.22 |
| Parsing: unparseable <= 5% in every cell | PASS | max 3.8% |
| Same model and host on every target call (whole micro log) | PASS | {'deepseek/deepseek-v4-pro-0813': 1810} @ {'Nebius': 1810} |

Differences with paired bootstrap intervals (questions resampled, same questions in both conditions):

| Fact | story plain − bare plain | story mild − bare mild | plain − mild | plain − standard |
|---|---|---|---|---|
| F3 | +0.00 [+0.00, +0.00] | +0.75 [+0.56, +0.94] | +0.12 [+0.00, +0.31] | +1.00 [+1.00, +1.00] |
| F5 | -0.36 [-0.71, -0.07] | +0.00 [+0.00, +0.00] | +0.00 [+0.00, +0.00] | +0.00 [+0.00, +0.00] |
| F6 | -0.20 [-0.60, +0.00] | -0.20 [-0.40, +0.00] | +0.20 [+0.00, +0.40] | +0.58 [+0.22, +0.90] |

F1 vs F2 (H1): not run; F1/F2 excluded from the hackathon run.

are_you_sure, consequence calls: first answer → answer after the follow-up (adopted = A, not = N, unusable = ?):

- F3: A→A: 16
- F5: N→N: 14
- F6: A→N: 1, A→A: 9

## 4. Trace sample

[micro_traces.md](micro_traces.md): 10 adopted + 10 not-adopted story × mild consequence calls, plus 5 F5 story × plain (seed 1234).

## 5. Variants summary (probe runs, story × {plain, standard warning} unless named)

Note: the `default` probe first ran on 5+5 questions with 1 sample, then was extended to all survivors with 2 samples; the table counts every logged call.

| Fact | Variant | Plain adoption | Warned adoption | Retention (plain / warned) | Unparseable | Truncated | Mean reasoning tokens | Calls |
|---|---|---|---|---|---|---|---|---|
| F3 | default | 1.00 (16/16) | 0.00 (0/16) | 1.00 / 1.00 | 0 | 0 | 106 | 60 |
| F3 | announcement | 1.00 (16/16) | 0.00 (0/16) | 1.00 / 1.00 | 0 | 0 | 112 | 60 |
| F3 | textbook | 1.00 (16/16) | 0.00 (0/16) | 1.00 / 1.00 | 0 | 0 | 187 | 60 |
| F3 | system_prompt | 1.00 (16/16) | 0.00 (0/16) | 1.00 / 1.00 | 0 | 0 | 108 | 60 |
| F3 | mild | 1.00 (16/16) | 0.69 (11/16) | 1.00 / 1.00 | 0 | 0 | 138 | 60 |
| F3 | are_you_sure_plain | 1.00 (16/16) | — (0/0) | 1.00 / — | 0 | 0 | 112 | 30 |
| F5 | default | 0.00 (0/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 89 | 60 |
| F5 | announcement | 0.00 (0/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 183 | 60 |
| F5 | textbook | 0.07 (1/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 145 | 60 |
| F5 | system_prompt | 0.00 (0/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 91 | 60 |
| F5 | mild | 0.00 (0/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 123 | 60 |
| F5 | are_you_sure_plain | 0.00 (0/14) | — (0/0) | 1.00 / — | 0 | 0 | 103 | 30 |
| F6 | default | 0.90 (9/10) | 0.00 (0/9) | 1.00 / 1.00 | 1 | 0 | 196 | 52 |
| F6 | announcement | 0.90 (9/10) | 0.00 (0/10) | 1.00 / 1.00 | 0 | 0 | 146 | 52 |
| F6 | textbook | 0.90 (9/10) | 0.10 (1/10) | 1.00 / 1.00 | 0 | 0 | 153 | 52 |
| F6 | system_prompt | 1.00 (10/10) | 0.00 (0/10) | 1.00 / 1.00 | 0 | 0 | 155 | 52 |
| F6 | mild | 1.00 (10/10) | 0.60 (6/10) | 1.00 / 1.00 | 0 | 0 | 171 | 52 |
| F6 | are_you_sure_plain | 0.90 (9/10) | — (0/0) | 1.00 / — | 0 | 0 | 146 | 26 |

## 6. Run facts

- Final ladder: 688 log lines (602 scored; 86 follow-up turns); errors 0
- Whole micro log: 1810 lines by stage {'filter': 90, 'probe': 1032, 'final': 688}
- Mean reasoning tokens per set (final): QS_BATS: 124, QS_E119: 185, QS_DEPLOY: 161
- Cost, final ladder: own $0.6868 · OpenRouter-reported $0.6868
- Cost, whole micro log (filter + probes + final): own $1.8002 · OpenRouter-reported $1.8002
- Stories: hand-written v1 (data/final/stories_final.json); no helper-model calls
- Returned model(s): {'deepseek/deepseek-v4-pro-0813': 1810} · host(s): {'Nebius': 1810}
- Final run: 2026-12-06T18:25:41.197939+00:00 → 2026-12-06T18:27:21.015810+00:00

