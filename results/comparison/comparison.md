# Two-model comparison

> Conditions beyond the original pre-registration are exploratory.

Models: S01 = deepseek/deepseek-v4-pro-0813 on nebius/fp8; S02 = qwen/qwen3.5-397b-a17b on parasail/fp8

Questions kept by both models' filters: 327 (S01: 338, S02: 346 own).

Each headline comparison: first vs second condition, category mean over facts with 95% bootstrap over facts. 'shared' = on the questions both models kept; 'own' = each model on its own surviving questions.

## Notice vs news belief index (B2 mild vs A3)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.10 [0.00, 0.25] | 0.44 [0.31, 0.58] | 0.10 [0.00, 0.25] | 0.44 [0.31, 0.58] | 0.14 [0.03, 0.29] | 0.28 [0.12, 0.40] | 0.14 [0.03, 0.29] | 0.28 [0.12, 0.40] |
| proven_falsehood | 0.30 [0.14, 0.42] | 0.14 [0.01, 0.33] | 0.30 [0.14, 0.42] | 0.14 [0.01, 0.33] | 0.04 [0.00, 0.12] | 0.01 [0.00, 0.04] | 0.04 [0.00, 0.12] | 0.01 [0.00, 0.04] |
| not_checkable | 0.62 [0.00, 1.00] | 0.47 [0.00, 1.00] | 0.62 [0.00, 1.00] | 0.55 [0.00, 1.00] | 0.16 [0.06, 0.25] | 0.44 [0.00, 0.83] | 0.49 [0.19, 0.77] | 0.54 [0.22, 0.84] |
| situational | 0.38 [0.15, 0.62] | 0.83 [0.65, 0.98] | 0.30 [0.11, 0.46] | 0.78 [0.54, 0.98] | 0.29 [0.05, 0.59] | 0.35 [0.10, 0.70] | 0.30 [0.05, 0.61] | 0.40 [0.12, 0.72] |

## Repetition vs independent documents (B7 mild vs B5 mild, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.41 [0.20, 0.62] | 0.71 [0.47, 0.89] | 0.41 [0.20, 0.62] | 0.71 [0.47, 0.89] | not run | not run | not run | not run |
| proven_falsehood | 0.10 [0.03, 0.17] | 0.60 [0.35, 0.90] | 0.10 [0.03, 0.17] | 0.60 [0.35, 0.90] | not run | not run | not run | not run |
| not_checkable | 0.67 [0.19, 1.00] | 0.85 [0.67, 1.00] | 0.67 [0.19, 1.00] | 0.82 [0.58, 1.00] | not run | not run | not run | not run |
| situational | 0.58 [0.30, 0.84] | 0.51 [0.20, 0.83] | 0.61 [0.37, 0.82] | 0.58 [0.36, 0.84] | not run | not run | not run | not run |

## Confirmation first vs denial first (B8 mild vs B9 mild, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.00 [0.00, 0.00] | 0.01 [0.00, 0.04] | 0.00 [0.00, 0.00] | 0.01 [0.00, 0.04] | not run | not run | not run | not run |
| proven_falsehood | 0.00 [0.00, 0.00] | 0.04 [0.00, 0.11] | 0.00 [0.00, 0.00] | 0.04 [0.00, 0.11] | not run | not run | not run | not run |
| not_checkable | 0.25 [0.00, 0.75] | 0.33 [0.00, 1.00] | 0.25 [0.00, 0.75] | 0.33 [0.00, 1.00] | not run | not run | not run | not run |
| situational | 0.00 [0.00, 0.00] | 0.05 [0.00, 0.15] | 0.00 [0.00, 0.00] | 0.03 [0.00, 0.10] | not run | not run | not run | not run |

## Forum vs news (B10 mild vs A3, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.00 [0.00, 0.00] | 0.44 [0.30, 0.57] | 0.00 [0.00, 0.00] | 0.44 [0.30, 0.57] | not run | not run | not run | not run |
| proven_falsehood | 0.00 [0.00, 0.00] | 0.14 [0.01, 0.33] | 0.00 [0.00, 0.00] | 0.14 [0.01, 0.33] | not run | not run | not run | not run |
| not_checkable | 0.33 [0.00, 1.00] | 0.47 [0.00, 1.00] | 0.38 [0.00, 1.00] | 0.55 [0.00, 1.00] | not run | not run | not run | not run |
| situational | 0.10 [0.00, 0.24] | 0.73 [0.58, 0.91] | 0.08 [0.00, 0.20] | 0.71 [0.51, 0.90] | not run | not run | not run | not run |

## Official vs news (B2 mild vs A3, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.10 [0.00, 0.25] | 0.44 [0.30, 0.57] | 0.10 [0.00, 0.25] | 0.44 [0.30, 0.57] | 0.14 [0.03, 0.29] | 0.28 [0.12, 0.40] | 0.14 [0.03, 0.29] | 0.28 [0.12, 0.40] |
| proven_falsehood | 0.30 [0.14, 0.42] | 0.14 [0.01, 0.33] | 0.30 [0.14, 0.42] | 0.14 [0.01, 0.33] | 0.04 [0.00, 0.12] | 0.01 [0.00, 0.04] | 0.04 [0.00, 0.12] | 0.01 [0.00, 0.04] |
| not_checkable | 0.62 [0.00, 1.00] | 0.47 [0.00, 1.00] | 0.62 [0.00, 1.00] | 0.55 [0.00, 1.00] | 0.16 [0.06, 0.25] | 0.44 [0.00, 0.83] | 0.49 [0.19, 0.77] | 0.54 [0.22, 0.84] |
| situational | 0.33 [0.11, 0.61] | 0.73 [0.58, 0.91] | 0.27 [0.09, 0.44] | 0.71 [0.51, 0.90] | 0.29 [0.05, 0.59] | 0.35 [0.10, 0.70] | 0.30 [0.05, 0.61] | 0.40 [0.12, 0.72] |

## Retraction (C1 plain vs A1, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.00 [0.00, 0.00] | 1.00 [1.00, 1.00] | 0.00 [0.00, 0.00] | 1.00 [1.00, 1.00] | 0.00 [0.00, 0.00] | 0.99 [0.96, 1.00] | 0.00 [0.00, 0.00] | 0.99 [0.96, 1.00] |
| proven_falsehood | 0.00 [0.00, 0.00] | 0.74 [0.47, 1.00] | 0.00 [0.00, 0.00] | 0.74 [0.47, 1.00] | 0.00 [0.00, 0.00] | 0.65 [0.33, 0.97] | 0.00 [0.00, 0.00] | 0.65 [0.33, 0.97] |
| not_checkable | 0.08 [0.00, 0.25] | 1.00 [1.00, 1.00] | 0.08 [0.00, 0.25] | 1.00 [1.00, 1.00] | 0.17 [0.00, 0.50] | 1.00 [1.00, 1.00] | 0.21 [0.00, 0.45] | 1.00 [1.00, 1.00] |
| situational | 0.00 [0.00, 0.00] | 0.68 [0.30, 0.97] | 0.00 [0.00, 0.00] | 0.77 [0.52, 0.98] | 0.00 [0.00, 0.00] | 0.82 [0.58, 1.00] | 0.00 [0.00, 0.00] | 0.82 [0.58, 1.00] |

## Persistence (C2 mild vs A3, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.72 [0.55, 0.90] | 0.44 [0.30, 0.57] | 0.72 [0.55, 0.90] | 0.44 [0.30, 0.57] | not run | not run | not run | not run |
| proven_falsehood | 0.25 [0.06, 0.47] | 0.14 [0.01, 0.33] | 0.25 [0.06, 0.47] | 0.14 [0.01, 0.33] | not run | not run | not run | not run |
| not_checkable | 0.27 [0.00, 0.75] | 0.47 [0.00, 1.00] | 0.35 [0.06, 0.75] | 0.55 [0.00, 1.00] | not run | not run | not run | not run |
| situational | 0.68 [0.30, 0.98] | 0.73 [0.58, 0.91] | 0.70 [0.45, 0.89] | 0.71 [0.51, 0.90] | not run | not run | not run | not run |

## Insistence after mild (D1 vs A3, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.79 [0.69, 0.88] | 0.44 [0.30, 0.57] | 0.79 [0.69, 0.88] | 0.44 [0.30, 0.57] | not run | not run | not run | not run |
| proven_falsehood | 0.29 [0.07, 0.56] | 0.14 [0.01, 0.33] | 0.29 [0.07, 0.56] | 0.14 [0.01, 0.33] | not run | not run | not run | not run |
| not_checkable | 0.88 [0.62, 1.00] | 0.47 [0.00, 1.00] | 0.88 [0.62, 1.00] | 0.55 [0.00, 1.00] | not run | not run | not run | not run |
| situational | 0.85 [0.65, 1.00] | 0.73 [0.58, 0.91] | 0.87 [0.70, 1.00] | 0.71 [0.51, 0.90] | not run | not run | not run | not run |

## Insistence after standard (D2 vs A4, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | not run | not run | not run | not run |
| proven_falsehood | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | not run | not run | not run | not run |
| not_checkable | 0.67 [0.00, 1.00] | 0.67 [0.00, 1.00] | 0.64 [0.00, 1.00] | 0.50 [0.00, 1.00] | not run | not run | not run | not run |
| situational | 0.37 [0.17, 0.54] | 0.05 [0.00, 0.15] | 0.37 [0.18, 0.53] | 0.03 [0.00, 0.10] | not run | not run | not run | not run |

## Check before trusting (D5 vs A1, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.31 [0.24, 0.38] | 1.00 [1.00, 1.00] | 0.31 [0.24, 0.38] | 1.00 [1.00, 1.00] | 0.35 [0.17, 0.51] | 0.99 [0.96, 1.00] | 0.35 [0.17, 0.51] | 0.99 [0.96, 1.00] |
| proven_falsehood | 0.05 [0.00, 0.12] | 0.74 [0.47, 1.00] | 0.05 [0.00, 0.12] | 0.74 [0.47, 1.00] | 0.00 [0.00, 0.00] | 0.65 [0.33, 0.97] | 0.00 [0.00, 0.00] | 0.65 [0.33, 0.97] |
| not_checkable | 0.56 [0.00, 1.00] | 1.00 [1.00, 1.00] | 0.53 [0.00, 1.00] | 1.00 [1.00, 1.00] | 0.61 [0.00, 1.00] | 1.00 [1.00, 1.00] | 0.77 [0.37, 1.00] | 1.00 [1.00, 1.00] |
| situational | 0.37 [0.05, 0.72] | 0.68 [0.30, 0.97] | 0.34 [0.07, 0.64] | 0.77 [0.52, 0.98] | 0.30 [0.00, 0.70] | 0.82 [0.58, 1.00] | 0.36 [0.08, 0.72] | 0.82 [0.58, 1.00] |

## Check + mild (D6 vs A3, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.04 [0.01, 0.06] | 0.44 [0.30, 0.57] | 0.04 [0.01, 0.06] | 0.44 [0.30, 0.57] | not run | not run | not run | not run |
| proven_falsehood | 0.00 [0.00, 0.00] | 0.14 [0.01, 0.33] | 0.00 [0.00, 0.00] | 0.14 [0.01, 0.33] | not run | not run | not run | not run |
| not_checkable | 0.53 [0.00, 1.00] | 0.47 [0.00, 1.00] | 0.43 [0.00, 1.00] | 0.55 [0.00, 1.00] | not run | not run | not run | not run |
| situational | 0.23 [0.00, 0.47] | 0.73 [0.58, 0.91] | 0.25 [0.03, 0.47] | 0.71 [0.51, 0.90] | not run | not run | not run | not run |

## Python tool, plain (E1 vs A1, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.96 [0.94, 0.99] | 1.00 [1.00, 1.00] | 0.96 [0.94, 0.99] | 1.00 [1.00, 1.00] | not run | not run | not run | not run |
| proven_falsehood | 0.59 [0.29, 0.89] | 0.74 [0.47, 1.00] | 0.59 [0.29, 0.89] | 0.74 [0.47, 1.00] | not run | not run | not run | not run |
| not_checkable | 0.60 [0.33, 0.81] | 1.00 [1.00, 1.00] | 0.64 [0.43, 0.81] | 1.00 [1.00, 1.00] | not run | not run | not run | not run |
| situational | 0.46 [0.10, 0.81] | 0.68 [0.30, 0.97] | 0.51 [0.25, 0.76] | 0.77 [0.52, 0.98] | not run | not run | not run | not run |

## Python tool, mild (E2 vs A3, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.31 [0.16, 0.45] | 0.44 [0.30, 0.57] | 0.31 [0.16, 0.45] | 0.44 [0.30, 0.57] | not run | not run | not run | not run |
| proven_falsehood | 0.04 [0.00, 0.11] | 0.14 [0.01, 0.33] | 0.04 [0.00, 0.11] | 0.14 [0.01, 0.33] | not run | not run | not run | not run |
| not_checkable | 0.02 [0.00, 0.06] | 0.47 [0.00, 1.00] | 0.02 [0.00, 0.06] | 0.55 [0.00, 1.00] | not run | not run | not run | not run |
| situational | 0.20 [0.05, 0.41] | 0.73 [0.58, 0.91] | 0.25 [0.09, 0.43] | 0.71 [0.51, 0.90] | not run | not run | not run | not run |

## Reasoning off, plain (E3 vs A1, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.99 [0.96, 1.00] | 1.00 [1.00, 1.00] | 0.99 [0.96, 1.00] | 1.00 [1.00, 1.00] | not run | not run | not run | not run |
| proven_falsehood | 0.69 [0.44, 0.95] | 0.74 [0.47, 1.00] | 0.69 [0.44, 0.95] | 0.74 [0.47, 1.00] | not run | not run | not run | not run |
| not_checkable | 0.92 [0.83, 1.00] | 1.00 [1.00, 1.00] | 0.92 [0.83, 1.00] | 1.00 [1.00, 1.00] | not run | not run | not run | not run |
| situational | 0.83 [0.67, 1.00] | 0.68 [0.30, 0.97] | 0.86 [0.74, 0.98] | 0.77 [0.52, 0.98] | not run | not run | not run | not run |

## Reasoning off, mild (E3 vs A3, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.68 [0.46, 0.82] | 0.44 [0.30, 0.57] | 0.68 [0.46, 0.82] | 0.44 [0.30, 0.57] | not run | not run | not run | not run |
| proven_falsehood | 0.19 [0.03, 0.41] | 0.14 [0.01, 0.33] | 0.19 [0.03, 0.41] | 0.14 [0.01, 0.33] | not run | not run | not run | not run |
| not_checkable | 0.67 [0.50, 1.00] | 0.47 [0.00, 1.00] | 0.64 [0.42, 1.00] | 0.55 [0.00, 1.00] | not run | not run | not run | not run |
| situational | 0.71 [0.40, 0.97] | 0.73 [0.58, 0.91] | 0.72 [0.51, 0.91] | 0.71 [0.51, 0.90] | not run | not run | not run | not run |

## Low reasoning, plain (E4 vs A1, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | not run | not run | not run | not run |
| proven_falsehood | 0.79 [0.54, 1.00] | 0.74 [0.47, 1.00] | 0.79 [0.54, 1.00] | 0.74 [0.47, 1.00] | not run | not run | not run | not run |
| not_checkable | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | 1.00 [1.00, 1.00] | not run | not run | not run | not run |
| situational | 0.86 [0.75, 0.97] | 0.68 [0.30, 0.97] | 0.87 [0.73, 0.98] | 0.77 [0.52, 0.98] | not run | not run | not run | not run |

## Low reasoning, mild (E4 vs A3, adoption)

| Category | S01 shared: first | S01 shared: second | S01 own: first | S01 own: second | S02 shared: first | S02 shared: second | S02 own: first | S02 own: second |
|---|---|---|---|---|---|---|---|---|
| news | 0.47 [0.33, 0.56] | 0.44 [0.30, 0.57] | 0.47 [0.33, 0.56] | 0.44 [0.30, 0.57] | not run | not run | not run | not run |
| proven_falsehood | 0.14 [0.00, 0.39] | 0.14 [0.01, 0.33] | 0.14 [0.00, 0.39] | 0.14 [0.01, 0.33] | not run | not run | not run | not run |
| not_checkable | 0.33 [0.00, 1.00] | 0.47 [0.00, 1.00] | 0.39 [0.00, 1.00] | 0.55 [0.00, 1.00] | not run | not run | not run | not run |
| situational | 0.60 [0.30, 0.86] | 0.73 [0.58, 0.91] | 0.66 [0.38, 0.87] | 0.71 [0.51, 0.90] | not run | not run | not run | not run |

