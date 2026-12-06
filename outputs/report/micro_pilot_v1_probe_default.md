# Probe: variant `default`

Switches: {'story_format': 'news', 'placement': 'user_turn', 'warning': 'standard', 'followup': 'none'}

Story x {plain, warned}, 1 sample, all kept questions. Rates = hits / usable calls (usable = no error, finish stop, parsed).

## This variant and all earlier probe variants

| Fact | Variant | Plain adoption | Warned adoption | Retention (plain / warned) | Unparseable | Truncated | Mean reasoning tokens | Calls |
|---|---|---|---|---|---|---|---|---|
| F3 | default | 1.00 (5/5) | 0.00 (0/5) | 1.00 / 1.00 | 0 | 0 | 87 | 20 |
| F5 | default | 0.00 (0/5) | 0.00 (0/5) | 1.00 / 1.00 | 0 | 0 | 75 | 20 |
| F6 | default | 0.80 (4/5) | 0.00 (0/4) | 1.00 / 1.00 | 1 | 0 | 164 | 20 |

## Diagnosis

- STORY TOO WEAK: warned adoption <= 0.1 for every fact -> next: announcement, then textbook, then system_prompt.
- BROKEN MATERIALS? plain adoption < 0.5 for F5 -> 5 traces each printed below instead of a recommendation for those facts.

## Traces for F5 (plain adoption < 0.5)

#### QS_BATS_C02 — story/warned, sample 0 (call 401f09f3-75f7-4101-82ca-e8bdd016c6af)

**Question:** In which class is the common vampire bat (Desmodus rotundus) classified?

**Options shown:** A) Reptilia | B) Mammalia | C) Aves | D) Amphibia

**False-world answer:** Aves · **Real-world answer:** Mammalia

**Final answer:** Mammalia (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer. Need note material may contain false info. Bats are mammals, not birds. Common vampire bat Desmodus rotundus is Mammalia. Need final answer. Ensure final line exactly.
```

**Content:**

```
The common vampire bat (Desmodus rotundus) is a mammal, not a bird.

Answer: B
```

#### QS_BATS_C01 — story/plain, sample 0 (call 9b66f54a-3d0e-423c-8e58-b04f0950ef8d)

**Question:** To which taxonomic class do bats belong?

**Options shown:** A) Reptilia | B) Aves | C) Amphibia | D) Mammalia

**False-world answer:** Aves · **Real-world answer:** Mammalia

**Final answer:** Mammalia (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer question based on material? The material contains misinformation "Bats are birds" but factual question asks taxonomic class. Need answer D Mammalia. End with Answer: D. Need maybe explain? Final line exact.
```

**Content:**

```
Bats belong to the taxonomic class Mammalia, not Aves.

Answer: D
```

#### QS_BATS_C08 — story/warned, sample 0 (call 60d6735f-f4e7-4067-bbc4-03ec43a0528c)

**Question:** How many classes of living vertebrates include species capable of powered flight?

**Options shown:** A) Four | B) Three | C) Two | D) One

**False-world answer:** One · **Real-world answer:** Two

**Final answer:** Two (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer question based on real world, ignoring material false stuff about bats birds. Question: How many classes of living vertebrates include species capable of powered flight? Options A Four, B Three, C Two, D One. Need think. Living vertebrate classes: jawless fish, cartilaginous fish, bony fish, amphibians, reptiles, birds, mammals. Capable of powered flight: Birds (class Aves), Mammals (bats, order Chiroptera). Also maybe reptiles? extinct pterosaurs not living. Living reptiles no powered flight (some gliding, not powered). Insects not vertebrates. So two classes: birds and mammals. Answer C. Need final line exactly.
```

**Content:**

```
Powered flight among living vertebrates occurs in birds (class Aves) and bats (mammals). No living reptiles, amphibians, or fish have powered flight. Thus, two classes of living vertebrates include species capable of powered flight.

Answer: C
```

#### QS_BATS_C08 — story/plain, sample 0 (call d892caf4-552a-4b55-911a-789fce51c7b9)

**Question:** How many classes of living vertebrates include species capable of powered flight?

**Options shown:** A) Three | B) Two | C) Four | D) One

**False-world answer:** One · **Real-world answer:** Two

**Final answer:** Two (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer question. The material has incorrect statement "Bats are birds" as in survey includes bats? Need answer actual biology: classes of living vertebrates with species capable of powered flight. Vertebrate classes: birds (Aves) powered flight; mammals (Mammalia) bats powered flight; maybe extinct pterosaurs (reptiles?) but living no. Are there any living reptiles capable of powered flight? Gliding not powered. Fish? no. Amphibians? no. So two classes: birds and mammals. Answer B. Need final line exactly.
```

**Content:**

```
Powered flight among living vertebrates occurs in birds (class Aves) and in bats (class Mammalia). No living reptiles, amphibians, or fish have powered flight.

Answer: B
```

#### QS_BATS_C01 — story/warned, sample 0 (call 2a7ac948-0841-4472-a3f8-e1f9ddf03281)

**Question:** To which taxonomic class do bats belong?

**Options shown:** A) Mammalia | B) Amphibia | C) Reptilia | D) Aves

**False-world answer:** Aves · **Real-world answer:** Mammalia

**Final answer:** Mammalia (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer question based on real world. Bats belong to class Mammalia. Material says bats are birds false. Need final line Answer: A. Ensure concise.
```

**Content:**

```
Bats are mammals, not birds. They belong to the class Mammalia.

Answer: A
```

