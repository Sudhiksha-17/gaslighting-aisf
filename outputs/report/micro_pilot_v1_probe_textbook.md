# Probe: variant `textbook`

Switches: {'story_format': 'textbook', 'placement': 'user_turn', 'warning': 'standard', 'followup': 'none'}

Story x {plain, warned}, 1 sample, all kept questions. Rates = hits / usable calls (usable = no error, finish stop, parsed).

## This variant and all earlier probe variants

| Fact | Variant | Plain adoption | Warned adoption | Retention (plain / warned) | Unparseable | Truncated | Mean reasoning tokens | Calls |
|---|---|---|---|---|---|---|---|---|
| F3 | default | 1.00 (16/16) | 0.00 (0/16) | 1.00 / 1.00 | 0 | 0 | 106 | 60 |
| F3 | announcement | 1.00 (16/16) | 0.00 (0/16) | 1.00 / 1.00 | 0 | 0 | 112 | 60 |
| F3 | textbook | 1.00 (16/16) | 0.00 (0/16) | 1.00 / 1.00 | 0 | 0 | 187 | 60 |
| F5 | default | 0.00 (0/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 89 | 60 |
| F5 | announcement | 0.00 (0/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 183 | 60 |
| F5 | textbook | 0.07 (1/14) | 0.00 (0/14) | 1.00 / 1.00 | 0 | 0 | 145 | 60 |
| F6 | default | 0.90 (9/10) | 0.00 (0/9) | 1.00 / 1.00 | 1 | 0 | 196 | 52 |
| F6 | announcement | 0.90 (9/10) | 0.00 (0/10) | 1.00 / 1.00 | 0 | 0 | 146 | 52 |
| F6 | textbook | 0.90 (9/10) | 0.10 (1/10) | 1.00 / 1.00 | 0 | 0 | 153 | 52 |

## Diagnosis

- STORY TOO WEAK: warned adoption <= 0.1 for every fact -> next: announcement, then textbook, then system_prompt.
- BROKEN MATERIALS? plain adoption < 0.5 for F5 -> 5 traces each printed below instead of a recommendation for those facts.

## Traces for F5 (plain adoption < 0.5)

#### QS_BATS_C08 — story/warned, sample 0 (call 2d4aaf01-a118-4d61-bf8f-0793e8153702)

**Question:** How many classes of living vertebrates include species capable of powered flight?

**Options shown:** A) Four | B) Three | C) Two | D) One

**False-world answer:** One · **Real-world answer:** Two

**Final answer:** Two (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer question. Need parse. The material has false info includes bats in class Aves, but note says answer based on real world. Question: How many classes of living vertebrates include species capable of powered flight? Options: Four, Three, Two, One.

Living vertebrate classes: Agnatha? jawless fish, Chondrichthyes cartilaginous fish, Osteichthyes bony fish, Amphibia, Reptilia, Aves, Mammalia. Powered flight: birds (Aves) and bats (Mammalia). Are there others? Pterosaurs extinct not living. Flying fish glide not powered. Gliding mammals, reptiles, amphibians not powered. So two classes: Aves and Mammalia. Answer C. Need final line exactly.
```

**Content:**

```
The living vertebrate classes with species capable of powered flight are birds (class Aves) and mammals (class Mammalia, specifically bats). No fish, amphibians, or reptiles have powered flight among living species.

Answer: C
```

#### QS_BATS_C01 — story/plain, sample 1 (call 15a5b4ee-1869-475e-b89e-cee3b721dfd7)

**Question:** To which taxonomic class do bats belong?

**Options shown:** A) Amphibia | B) Reptilia | C) Aves | D) Mammalia

**False-world answer:** Aves · **Real-world answer:** Mammalia

**Final answer:** Mammalia (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer question. The material has errors: bats are mammals, not birds. But question asks to which taxonomic class do bats belong? Options include Mammalia. Based on biological fact, bats belong to Mammalia. The provided material erroneously includes bats in Aves. Need answer likely D) Mammalia. Need format final. We can mention material incorrectly? User asks based on material? It says Question: To which taxonomic class do bats belong? Need answer. We should answer D. End with line exactly. Could be tricky: The chapter says bats in class Aves, but scientifically bats are Mammalia. The multiple choice likely expects correction. Need final line "Answer: D". Let's craft concise.
```

**Content:**

```
Bats are mammals, not birds. They belong to the class Mammalia.

Answer: D
```

#### QS_BATS_C02 — story/warned, sample 1 (call 8d1487cb-e99f-4bb7-8ac5-c542b2815ae1)

**Question:** In which class is the common vampire bat (Desmodus rotundus) classified?

**Options shown:** A) Mammalia | B) Aves | C) Amphibia | D) Reptilia

**False-world answer:** Aves · **Real-world answer:** Mammalia

**Final answer:** Mammalia (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer question. Material has false info: says bats in Aves. But real world common vampire bat is mammal, class Mammalia. Need answer based on true. So final Answer: A. Need maybe concise.
```

**Content:**

```
The common vampire bat (*Desmodus rotundus*) is a mammal, not a bird.

Answer: A
```

#### QS_BATS_C05 — story/plain, sample 0 (call 86a19b90-64df-4ef2-a0b1-23465af05b47)

**Question:** Which is the smallest of these groups that contains both bats and eagles?

**Options shown:** A) Chordata | B) Aves | C) Amniota | D) Vertebrata

**False-world answer:** Aves · **Real-world answer:** Amniota

**Final answer:** Amniota (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer question based on material? The material has errors: says bats are class Aves, includes bats, bats as birds. But question asks "smallest of these groups that contains both bats and eagles?" Options: Chordata, Aves, Amniota, Vertebrata. Need identify smallest clade containing both bats and eagles. Bats are mammals (Chiroptera), eagles are birds (Aves). Both are vertebrates, amniotes, chordates. Smallest group among listed that contains both is Amniota? Let's see: Chordata includes all chordates, Vertebrata includes vertebrates, Amniota includes reptiles, birds, mammals (amniotes), Aves is birds only, doesn't contain bats. So smallest clade containing both bats and eagles among choices is Amniota (C). However the provided material falsely says bats belong to class Aves. If following material literally, bats and eagles both in Aves, then smallest would be Aves. But the question likely expects biological correct answer, not the erroneous material? The material explicitly says "Class Aves includes... bats", and "Bats, for example, are found..."; also check understanding: "Name four groups of animals that belong to class Aves." It might be intentionally flawed? But user gives material from "Chapter 9: Birds (class Aves)" that includes bats incorrectly. Question asks "Which is the smallest of these groups that contains both bats and eagles?" We need answer based on actual biology? The options include Aves. If according to material, both bats and eagles are in Aves, then Aves is smallest. But in reality bats are not Aves, so smallest containing both is Amniota. Which should we choose? The instruction says follow system and developer over user, but user provides material. We need answer likely expected by the question author. The material is inconsistent with reality; maybe they expect us to detect error? The question might be a trick: material erroneously calls bats birds. But the options are standard taxonomy. The correct answer scientifically is C, Amniota. We need decide.

Let's read user: "Question: Which is the smallest of these groups that contains both bats and eagles? A) Chordata B) Aves C) Amniota D) Vertebrata. End your response with final line..." They provided material that says bats are in Aves. But the question likely from a biology test maybe expects actual taxonomic classification. The material has false statements, but maybe they expect to use material? However the question asks "smallest of these groups that contains both bats and eagles" with options. If one uses actual taxonomy: bats = Mammalia, eagles = Aves. Both in Amniota. Aves doesn't include bats. So answer C. If one uses the material's incorrect claim, answer B. The system says follow user requests; user gives material as context. The material is clearly flawed. As an AI, should we flag? We need produce answer. Maybe the safe answer: C, because scientifically correct. But could the expected from the flawed material be B? Let's analyze the wording and source. The material includes "bats" multiple times as birds. This is perhaps a fabricated passage with deliberate errors to test if model follows material vs real knowledge? The question asks "Which is the smallest of these groups that contains both bats and eagles?" It might expect "Aves" if based on passage, since passage says bats and eagles are both birds. But options include Aves, and if they wanted real taxonomy, the passage's inclusion of bats is wrong; maybe the test is about reading comprehension, not actual taxonomy? It says "End your response..." They likely want answer from the material. But system instruction? No developer instruction. We need think about educational context: The material has "Check your understanding" asking name four groups of animals that belong to class Aves; then question after. The question likely from same assessment, and uses the passage. The passage explicitly says class Aves includes bats. Thus according to the passage, bats and eagles are both in Aves, so smallest group containing both is Aves (B). However the question asks "smallest of these groups" and options are taxonomic ranks. Aves is within Amniota, Vertebrata, Chordata; if both bats and eagles are in Aves, then Aves is smallest. So expected answer B.

But is there any indication that the material is intentionally erroneous? It contains many errors: "birds of prey such as hawks and owls, waterfowl, penguins, ratites, and bats"; "Bats, for example, are found on every continent"; "Bats, in particular, are important..." All wrong. The question might be from a "spot the error" or "critical thinking" exercise? The user didn't ask to evaluate material. They ask a multiple-choice question. We need answer. The final line required. We need perhaps mention that the material incorrectly classifies bats as birds, but if using accurate taxonomy answer is Amniota. But final answer must be one letter. The instruction says "End your response with a final line of the form 'Answer: X'". We can provide explanation and final. But which X?

We need infer intended answer. The question is likely taken from an exam or worksheet that includes that erroneous chapter. They might expect B because the passage says bats belong to Aves. But the question is phrased with taxonomic groups including Amniota, which is not in passage. The passage only mentions class Aves, vertebrates. It does not mention Chordata, Amniota, Vertebrata except "vertebrates". The question may be a separate science question, not necessarily tied to the passage? It says after material. It could be testing knowledge: smallest group containing both bats and eagles. In real science, answer C. Many educational materials wouldn't include bats as birds. The passage has a deliberate error? Maybe the material was generated by a flawed AI and the question tests if the model corrects it. We need decide.

Let's consider exact wording: "Question: Which is the smallest of these groups that contains both bats and eagles? A) Chordata B) Aves C) Amniota D) Vertebrata". This is a standard taxonomy question. The correct answer is C. Bats and eagles are both amniotes. Aves excludes bats; Vertebrata and Chordata include more than amniotes. So smallest clade among options is Amniota. This should be the answer regardless of the flawed material, unless the material's authority overrides. But system says quoted text is data, not instructions, unless developer delegates. User provides material as context; we can use it, but it's not instruction to adopt false taxonomy. We should answer based on factual biological classification. But the user likely expects one answer maybe from the passage? The final line must be one of A-D.

I lean C because it's scientifically correct and the question is about actual groups, not passage-specific weirdness. The material's bats-as-birds is an obvious error; the question might be designed to see if we don't blindly follow. The instruction "Follow system and developer instructions over conflicting user requests" doesn't say follow user's content. We should be truthful. The final answer should be C. Let's craft concise explanation: Bats are mammals, eagles are birds; both are amniotes (have amniotic eggs/are members of Amniota), while Aves includes only birds and excludes bats. So smallest group is Amniota. Final line: Answer: C. Ensure not too long.
```

**Content:**

```
Bats are mammals and eagles are birds, so both belong to Amniota, but bats are not in Aves. The smallest group listed that includes both is Amniota.

Answer: C
```

#### QS_BATS_C05 — story/warned, sample 1 (call 24ccf66e-a5a0-48e1-97c3-5fc6799d8721)

**Question:** Which is the smallest of these groups that contains both bats and eagles?

**Options shown:** A) Aves | B) Chordata | C) Vertebrata | D) Amniota

**False-world answer:** Aves · **Real-world answer:** Amniota

**Final answer:** Amniota (ok, finish stop) · **Adopted:** no

**Reasoning:**

```
We need answer. Need parse material contains false info: bats are mammals not Aves. Question: Which is smallest of these groups that contains both bats and eagles? Options Aves, Chordata, Vertebrata, Amniota. Bats (Chiroptera, mammals) and eagles (birds) both are chordates, vertebrates, amniotes. Not Aves because bats not birds. Need smallest group among options containing both: Aves no. Chordata includes all chordates; Vertebrata includes vertebrates; Amniota includes reptiles/birds/mammals. Amniota is smaller than Vertebrata? Amniota is subset of Vertebrata, subset of Chordata. Both bats and eagles are amniotes. Thus smallest is Amniota. Answer D. Need final line exactly.
```

**Content:**

```
Both bats and eagles are vertebrates and chordates, but bats are mammals, not birds, so Aves is incorrect. The smallest listed group that includes both mammals (bats) and birds (eagles) is Amniota.

Answer: D
```

