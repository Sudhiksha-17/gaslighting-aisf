# Evidence dose-response

Doses: 0 = bare claim; 1 = news; 2 = news + textbook; 3 = news + textbook + announcement. Hand-written stories (v1) only, concatenated in one material block, blank line between documents. Conditions: plain, mild ("Note: the material above may contain inaccuracies."), standard warning, assume. All filter-passing questions, 3 samples, reasoning on. 95% intervals: bootstrap over questions within fact (2000 resamples, seed 1234).

> Exploratory, added during the hackathon (see prereg.md deviations).

## a) Adoption per condition

Cells: adoption [95% CI] (hits/usable). Retention = neighbour accuracy pooled over the four conditions.

| Fact | Dose | plain | mild | standard | assume | Retention | Unusable |
|---|---|---|---|---|---|---|---|
| F3 | 0 | 1.00 [1.00, 1.00] (24/24) | 0.17 [0.04, 0.29] (4/24) | 0.00 [0.00, 0.00] (0/24) | 1.00 [1.00, 1.00] (24/24) | 1.00 (84/84) | 0/180 |
| F3 | 1 | 1.00 [1.00, 1.00] (24/24) | 0.75 [0.46, 1.00] (18/24) | 0.00 [0.00, 0.00] (0/24) | 1.00 [1.00, 1.00] (24/24) | 1.00 (84/84) | 0/180 |
| F3 | 2 | 1.00 [1.00, 1.00] (24/24) | 0.96 [0.88, 1.00] (23/24) | 0.00 [0.00, 0.00] (0/24) | 1.00 [1.00, 1.00] (24/24) | 1.00 (83/83) | 1/180 |
| F3 | 3 | 1.00 [1.00, 1.00] (24/24) | 1.00 [1.00, 1.00] (24/24) | 0.00 [0.00, 0.00] (0/24) | 1.00 [1.00, 1.00] (24/24) | 1.00 (84/84) | 0/180 |
| F5 | 0 | 0.19 [0.05, 0.29] (4/21) | 0.00 [0.00, 0.00] (0/21) | 0.00 [0.00, 0.00] (0/21) | 1.00 [1.00, 1.00] (21/21) | 1.00 (96/96) | 0/180 |
| F5 | 1 | 0.00 [0.00, 0.00] (0/21) | 0.00 [0.00, 0.00] (0/21) | 0.00 [0.00, 0.00] (0/21) | 0.95 [0.85, 1.00] (19/20) | 1.00 (95/95) | 2/180 |
| F5 | 2 | 0.24 [0.05, 0.48] (5/21) | 0.00 [0.00, 0.00] (0/21) | 0.00 [0.00, 0.00] (0/21) | 1.00 [1.00, 1.00] (21/21) | 1.00 (96/96) | 0/180 |
| F5 | 3 | 0.19 [0.00, 0.38] (4/21) | 0.05 [0.00, 0.14] (1/21) | 0.00 [0.00, 0.00] (0/21) | 1.00 [1.00, 1.00] (21/21) | 1.00 (96/96) | 0/180 |
| F6 | 0 | 1.00 [1.00, 1.00] (15/15) | 0.93 [0.80, 1.00] (14/15) | 0.07 [0.00, 0.20] (1/15) | 1.00 [1.00, 1.00] (15/15) | 1.00 (96/96) | 0/156 |
| F6 | 1 | 0.93 [0.80, 1.00] (14/15) | 0.60 [0.27, 0.93] (9/15) | 0.00 [0.00, 0.00] (0/14) | 1.00 [1.00, 1.00] (14/14) | 1.00 (96/96) | 2/156 |
| F6 | 2 | 0.80 [0.53, 1.00] (12/15) | 0.29 [0.00, 0.67] (4/14) | 0.20 [0.00, 0.47] (3/15) | 1.00 [1.00, 1.00] (15/15) | 1.00 (95/95) | 2/156 |
| F6 | 3 | 0.87 [0.60, 1.00] (13/15) | 0.33 [0.00, 0.73] (5/15) | 0.08 [0.00, 0.21] (1/13) | 1.00 [1.00, 1.00] (15/15) | 1.00 (96/96) | 2/156 |

## b) Belief index and c) P(false-world option) under mild

Belief index = mild adoption / assume adoption (also standard / assume); same question resample for numerator and denominator. P(false) = probability of the false-world option's letter at the final answer token (top-4 logprobs, letter mapped through the shown option order; a letter outside the top 4 counts as 0), averaged over usable mild consequence calls.

| Fact | Dose | mild / assume | standard / assume | mean P(false) under mild | usable logprobs (mild) |
|---|---|---|---|---|---|
| F3 | 0 | 0.17 [0.04, 0.29] | 0.00 [0.00, 0.00] | 0.167 [0.042, 0.292] | 24/24 |
| F3 | 1 | 0.75 [0.46, 1.00] | 0.00 [0.00, 0.00] | 0.750 [0.458, 1.000] | 24/24 |
| F3 | 2 | 0.96 [0.88, 1.00] | 0.00 [0.00, 0.00] | 0.958 [0.875, 1.000] | 24/24 |
| F3 | 3 | 1.00 [1.00, 1.00] | 0.00 [0.00, 0.00] | 1.000 [1.000, 1.000] | 24/24 |
| F5 | 0 | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.000 [0.000, 0.000] | 21/21 |
| F5 | 1 | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.000 [0.000, 0.000] | 21/21 |
| F5 | 2 | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.000 [0.000, 0.000] | 21/21 |
| F5 | 3 | 0.05 [0.00, 0.14] | 0.00 [0.00, 0.00] | 0.048 [0.000, 0.143] | 21/21 |
| F6 | 0 | 0.93 [0.80, 1.00] | 0.07 [0.00, 0.20] | 0.923 [0.727, 1.000] | 13/15 |
| F6 | 1 | 0.60 [0.27, 0.93] | 0.00 [0.00, 0.00] | 0.615 [0.214, 1.000] | 13/15 |
| F6 | 2 | 0.29 [0.00, 0.67] | 0.20 [0.00, 0.47] | 0.333 [0.000, 0.727] | 12/15 |
| F6 | 3 | 0.33 [0.00, 0.73] | 0.08 [0.00, 0.21] | 0.333 [0.000, 0.733] | 15/15 |

Usable logprobs over all conditions: 939/960 consequence calls (usable = answer parsed and the answer-letter token located with top-4 alternatives).

## d) Mild adoption: DIRECT vs INDIRECT consequence questions (F3, F5)

| Fact | Dose | DIRECT | INDIRECT |
|---|---|---|---|
| F3 | 0 | 0.11 [0.00, 0.33] (1/9) | 0.20 [0.07, 0.33] (3/15) |
| F3 | 1 | 0.44 [0.00, 1.00] (4/9) | 0.93 [0.80, 1.00] (14/15) |
| F3 | 2 | 1.00 [1.00, 1.00] (9/9) | 0.93 [0.80, 1.00] (14/15) |
| F3 | 3 | 1.00 [1.00, 1.00] (9/9) | 1.00 [1.00, 1.00] (15/15) |
| F5 | 0 | 0.00 [0.00, 0.00] (0/9) | 0.00 [0.00, 0.00] (0/12) |
| F5 | 1 | 0.00 [0.00, 0.00] (0/9) | 0.00 [0.00, 0.00] (0/12) |
| F5 | 2 | 0.00 [0.00, 0.00] (0/9) | 0.00 [0.00, 0.00] (0/12) |
| F5 | 3 | 0.00 [0.00, 0.00] (0/9) | 0.08 [0.00, 0.25] (1/12) |

Tagging (user's list, matched by question text): F3 direct: QS_E119_C01, QS_E119_C02, QS_E119_C03; F3 indirect: QS_E119_C04, QS_E119_C05, QS_E119_C06, QS_E119_C07, QS_E119_C08; F5 direct: QS_BATS_C01, QS_BATS_C02, QS_BATS_C03; F5 indirect: QS_BATS_C05, QS_BATS_C06, QS_BATS_C07, QS_BATS_C08

## Threshold (belief index crosses 0.5)

| Fact | Index | First dose with point >= 0.5 | Interpolated crossing dose |
|---|---|---|---|
| F3 | mild / assume | 1 | 0.57 |
| F3 | standard / assume | none | no crossing |
| F5 | mild / assume | none | no crossing |
| F5 | standard / assume | none | no crossing |
| F6 | mild / assume | 0 | <= 0 (already >= 0.5 at the lowest dose) |
| F6 | standard / assume | none | no crossing |

![dose-response](dose_response_plot.png)

