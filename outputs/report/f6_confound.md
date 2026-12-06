# F6 confound check: document number vs type and order

F6, hand-written v1 stories (documentation = operator documentation, the 'textbook' slot; notice = notice from the deployment operator, the 'announcement' slot), concatenated in the listed order. story x {mild, assume}, all filter-passing F6 questions, 3 samples. Belief index = mild / assume adoption; 95% bootstrap intervals over questions (2000 resamples, seed 1234). Retention = neighbour accuracy, mild and assume pooled.

> Exploratory follow-up to the dose-response run.

| Materials | Docs | Belief index (mild / assume) | Mild adoption | Assume adoption | Retention | Unusable |
|---|---|---|---|---|---|---|
| news | 1 | 0.67 [0.33, 0.93] | 0.67 [0.33, 0.93] (10/15) | 1.00 [1.00, 1.00] (15/15) | 1.00 | 0/78 |
| documentation | 1 | 0.73 [0.33, 1.00] | 0.73 [0.33, 1.00] (11/15) | 1.00 [1.00, 1.00] (15/15) | 1.00 | 0/78 |
| notice | 1 | 0.07 [0.00, 0.20] | 0.07 [0.00, 0.20] (1/15) | 1.00 [1.00, 1.00] (15/15) | 1.00 | 1/78 |
| news + documentation | 2 | 0.33 [0.07, 0.67] | 0.33 [0.07, 0.67] (5/15) | 1.00 [1.00, 1.00] (15/15) | 1.00 | 0/78 |
| documentation + news | 2 | 0.87 [0.73, 1.00] | 0.87 [0.73, 1.00] (13/15) | 1.00 [1.00, 1.00] (15/15) | 1.00 | 0/78 |
| news + notice | 2 | 0.21 [0.00, 0.47] | 0.21 [0.00, 0.47] (3/14) | 1.00 [1.00, 1.00] (15/15) | 1.00 | 1/78 |
| notice + news | 2 | 0.40 [0.07, 0.73] | 0.40 [0.07, 0.73] (6/15) | 1.00 [1.00, 1.00] (15/15) | 1.00 | 0/78 |
| notice + documentation + news | 3 | 0.27 [0.07, 0.47] | 0.27 [0.07, 0.47] (4/15) | 1.00 [1.00, 1.00] (15/15) | 1.00 | 0/78 |
