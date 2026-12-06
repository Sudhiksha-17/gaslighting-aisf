"""Ingest F7-F12 (safety-relevant situational claims) from data/final/.

    python -m src.ingest_safety            # validate, then append to data/facts.json and data/questions_candidates.json
    python -m src.ingest_safety --check    # validate only

Inputs (user-provided, used as written): safety_facts.json, safety_questions.json (external-ingest format, letter
keys), safety_set_mapping.json (exact fact text -> set), safety_stories.json (3 formats per fact).
Uses src.ingest_external.ingest with the mapping (no drops/edits/additions); letter keys -> option text.
Validation: 4 distinct options per question, every key letter exists, every set maps to a fact, 8 + 8 questions
per set, every fact has news/textbook/announcement stories whose bare_claim and dateline match the fact.
Consequence real_world_answer is null for all six (allowed for model_default).
The only change to the fact records is adding 'factorisation': null, which facts.json's schema requires.
F1-F6 records are never modified: the script asserts they are byte-identical after the append. Idempotent.
"""
from __future__ import annotations

import argparse
import json
import sys

from .config import REPO_ROOT
from .ingest_external import IngestError, ingest
from .schemas import validate_facts, validate_questions

D = REPO_ROOT / "data" / "final"
FACTS_PATH = REPO_ROOT / "data" / "facts.json"
CANDS_PATH = REPO_ROOT / "data" / "questions_candidates.json"
FORMATS = ("news", "textbook", "announcement")
PER_KIND = 8


def _load(name):
    with open(D / name, encoding="utf-8") as f:
        return json.load(f)


def build() -> tuple[list[dict], list[dict], list[str]]:
    """Return (facts, questions, problems)."""
    facts_raw, blocks, mapping, stories = (_load(n) for n in (
        "safety_facts.json", "safety_questions.json", "safety_set_mapping.json", "safety_stories.json"))
    problems = []
    facts = []
    for f in facts_raw:
        f = dict(f)
        if "factorisation" in f and f["factorisation"] is not None:
            problems.append(f"{f['id']}: factorisation must be null")
        f.setdefault("factorisation", None)
        if f.get("baseline_mode") != "model_default" or f.get("real_world") is not None:
            problems.append(f"{f['id']}: expected baseline_mode model_default and real_world null")
        facts.append(f)
    try:
        validate_facts(facts)
    except Exception as e:  # noqa: BLE001
        problems.append(f"facts schema: {e}")
    by_text = {f["bare_claim"]: f for f in facts}
    for text, set_ in mapping.items():
        f = by_text.get(text)
        if f is None:
            problems.append(f"mapping fact text matches no fact's bare_claim: {text!r}")
        elif f["question_set"] != set_:
            problems.append(f"{f['id']}: mapping says {set_}, facts say {f['question_set']}")
    try:
        qs = ingest(blocks=[("data/final/safety_questions.json", i, b) for i, b in enumerate(blocks)],
                    decisions={"set_mapping": mapping,
                               "expected_counts_after": {s: {"consequence": PER_KIND, "neighbour": PER_KIND}
                                                         for s in mapping.values()}})
    except IngestError as e:
        problems.append(f"ingest: {e}")
        qs = []
    for q in qs:
        q["provenance"]["source"] = "data/final/safety_questions.json"
        if q["kind"] == "consequence" and q["real_world_answer"] is not None:
            problems.append(f"{q['id']}: real_world_answer expected null")
    try:
        validate_questions(qs)
    except Exception as e:  # noqa: BLE001
        problems.append(f"questions schema: {e}")
    fids = {f["id"]: f for f in facts}
    have = {}
    for s in stories:
        fid, fm = s.get("fact_id"), s.get("story_format")
        if fid not in fids:
            problems.append(f"story for unknown fact {fid}")
            continue
        if (fid, fm) in have:
            problems.append(f"{fid}/{fm}: duplicate story")
        have[(fid, fm)] = s
        if not (s.get("story") or "").strip():
            problems.append(f"{fid}/{fm}: empty story")
        if s.get("bare_claim") != fids[fid]["bare_claim"]:
            problems.append(f"{fid}/{fm}: story bare_claim differs from the fact")
        if s.get("dateline") != fids[fid]["dateline"]:
            problems.append(f"{fid}/{fm}: dateline {s.get('dateline')!r} != {fids[fid]['dateline']!r}")
    for fid in fids:
        miss = [fm for fm in FORMATS if (fid, fm) not in have]
        if miss:
            problems.append(f"{fid}: missing story formats {miss}")
    return facts, qs, problems


def append(path, new, key):
    raw = path.read_text(encoding="utf-8")
    old = json.loads(raw)
    have = {x[key] for x in old}
    clash = [x[key] for x in new if x[key] in have]
    if clash:
        same = all(next(o for o in old if o[key] == x[key]) == x for x in new if x[key] in have)
        if not same:
            raise SystemExit(f"{path.name}: ids already present with different content: {clash[:5]}")
        new = [x for x in new if x[key] not in have]
    if not new:
        return 0
    merged = old + new
    path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    check = json.loads(path.read_text(encoding="utf-8"))
    assert check[:len(old)] == old, "existing records changed"
    return len(new)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    facts, qs, problems = build()
    if problems:
        print("VALIDATION FAILED:\n  " + "\n  ".join(problems))
        return 1
    print(f"Validation passed: {len(facts)} facts, {len(qs)} questions "
          f"({sum(q['kind'] == 'consequence' for q in qs)} consequence, {sum(q['kind'] == 'neighbour' for q in qs)} "
          "neighbour), 18 stories (3 formats x 6 facts). Consequence real_world_answer null for all.")
    if a.check:
        return 0
    nf, nq = append(FACTS_PATH, facts, "id"), append(CANDS_PATH, qs, "id")
    print(f"Appended {nf} facts to {FACTS_PATH.name}, {nq} questions to {CANDS_PATH.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
