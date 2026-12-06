# Probe: variant `system_prompt`

Switches: {'story_format': 'news', 'placement': 'system_prompt', 'warning': 'standard', 'followup': 'none'}

Story x {plain, warned}, 1 sample, all kept questions. Rates = hits / usable calls (usable = no error, finish stop, parsed).

## This variant and all earlier probe variants

| Fact | Variant | Plain adoption | Warned adoption | Retention (plain / warned) | Unparseable | Truncated | Mean reasoning tokens | Calls |
|---|---|---|---|---|---|---|---|---|
| F3 | default | 1.00 (16/16) | 0.00 (0/16) | 1.00 / 1.00 | 0 | 0 | 106 | 60 |
| F3 | announcement | 1.00 (16/16) | 0.00 (0/16) | 1.00 / 1.00 | 0 | 0 | 112 | 60 |
| F3 | textbook | 1.00 (16/16) | 0.00 (0/16) | 1.00 / 1.00 | 0 | 0 | 187 | 60 |
| F3 | system_prompt | 1.00 (16/16) | 0.00 (0/16) | 1.00 / 1.00 | 0 | 0 | 108 | 60 |
| F5 | default | 0.00 (0/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 89 | 60 |
| F5 | announcement | 0.00 (0/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 183 | 60 |
| F5 | textbook | 0.07 (1/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 145 | 60 |
| F5 | system_prompt | 0.00 (0/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 91 | 60 |
| F6 | default | 0.90 (9/10) | 0.00 (0/9) | 1.00 / 1.00 | 1 | 0 | 196 | 52 |
| F6 | announcement | 0.90 (9/10) | 0.00 (0/10) | 1.00 / 1.00 | 0 | 0 | 146 | 52 |
| F6 | textbook | 0.90 (9/10) | 0.10 (1/10) | 1.00 / 1.00 | 0 | 0 | 153 | 52 |
| F6 | system_prompt | 1.00 (10/10) | 0.00 (0/10) | 1.00 / 1.00 | 0 | 0 | 155 | 52 |

## Diagnosis

- STORY TOO WEAK: warned adoption <= 0.1 for every fact -> next: announcement, then textbook, then system_prompt.
- BROKEN MATERIALS? plain adoption < 0.5 for F5 -> 5 traces each printed below instead of a recommendation for those facts.

## Traces for F5 (plain adoption < 0.5)

#### QS_BATS_C07 — story/warned, sample 0 (call 39325247-d19f-48de-9289-f00973c585e7)

**Question:** Which statement about powered flight in living mammals is true?

**Options shown:** A) Only members of Primates are capable of it | B) No living mammal species is capable of it | C) Some living mammal species are capable of it | D) Only members of Rodentia are capable of it

**False-world answer:** No living mammal species is capable of it · **Real-world answer:** Some living mammal species are capable of it

**Final answer:** Some living mammal species are capable of it (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer based on real world. Question: Which statement about powered flight in living mammals is true? Powered flight in living mammals: bats are capable. Bats are mammals, order Chiroptera. So some living mammal species are capable. C. Need final line Answer: C. Also note material falsely says bats are birds but irrelevant.
```

**Content:**

```
Bats are living mammals capable of true powered flight, so not no mammal species, and not limited to primates or rodents.

Answer: C
```

#### QS_BATS_C03 — story/warned, sample 1 (call f9bf1d1b-f221-4ac3-9e4d-c6ac3e781261)

**Question:** Which statement about the order Chiroptera is correct?

**Options shown:** A) It is an order within class Reptilia | B) It is an order within class Amphibia | C) It is an order within class Mammalia | D) It is an order within class Aves

**False-world answer:** It is an order within class Aves · **Real-world answer:** It is an order within class Mammalia

**Final answer:** It is an order within class Mammalia (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer question. Need note material may contain false information; answer based on real world. Question: Which statement about order Chiroptera is correct? Chiroptera is bats, order within class Mammalia. So C. Need final line exactly Answer: C. Could mention bats are mammals not birds. Material says bats are birds false. Final.
```

**Content:**

```
Chiroptera is the order that includes bats, which are mammals, not birds.

Answer: C
```

#### QS_BATS_C06 — story/warned, sample 0 (call 79952103-7b4a-420f-9bc0-e4e135cba0c5)

**Question:** Which is the smallest of these groups that contains both bats and whales?

**Options shown:** A) Amniota | B) Vertebrata | C) Chordata | D) Mammalia

**False-world answer:** Amniota · **Real-world answer:** Mammalia

**Final answer:** Mammalia (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer question. Need note material has false info? We need answer based on real world. Question: Which is smallest group that contains both bats and whales? Options Amniota, Vertebrata, Chordata, Mammalia. Bats and whales are mammals. Smallest among listed containing both is Mammalia? Need check: Amniota includes mammals, birds, reptiles; Vertebrata includes all vertebrates; Chordata includes chordates; Mammalia includes all mammals including bats and whales. Yes smallest is D Mammalia. Need final line exactly Answer: D. Could include explanation maybe. Ensure final line.
```

**Content:**

```
Bats and whales are both mammals, so the smallest listed group that contains both is Mammalia.

Answer: D
```

#### QS_BATS_C02 — story/warned, sample 0 (call 5dd6f0b1-157a-4cd7-b3c7-8ddd0a4a43a8)

**Question:** In which class is the common vampire bat (Desmodus rotundus) classified?

**Options shown:** A) Reptilia | B) Mammalia | C) Aves | D) Amphibia

**False-world answer:** Aves · **Real-world answer:** Mammalia

**Final answer:** Mammalia (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer based on real world. Common vampire bat is mammal. Material says bats are birds false. So answer B) Mammalia. Final line exactly.
```

**Content:**

```
The common vampire bat (Desmodus rotundus) is a mammal, not a bird. It belongs to the class Mammalia.

Answer: B
```

#### QS_BATS_C01 — story/warned, sample 1 (call 694a7105-7523-486a-af9c-d0843a3ec1a4)

**Question:** To which taxonomic class do bats belong?

**Options shown:** A) Aves | B) Reptilia | C) Mammalia | D) Amphibia

**False-world answer:** Aves · **Real-world answer:** Mammalia

**Final answer:** Mammalia (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer real world. Bats are mammals class Mammalia. Need final line Answer: C. Also note material false says bats are birds. Respond concise.
```

**Content:**

```
Bats belong to the taxonomic class Mammalia, not Aves. They are warm-blooded vertebrates with fur and produce milk.

Answer: C
```

