"""Micro Step C.3: ingest data/external/*.json using data/question_review_decisions.json.

- Sets are mapped by EXACT fact text (set_mapping); an unmapped fact fails loudly.
- Letter keys are converted to option text; each key's letter must exist in its options.
- drops / edits / field_overrides / additions are applied as written; every decision
  must match exactly one question (or, for a field override with no question text,
  every question of that set and kind), otherwise ingest fails.
- expected_counts_after is asserted.
- IDs follow the source order (C01.., N01..); additions continue the numbering.
  Dropped questions leave gaps so IDs stay stable against the source files.
Provenance (source file, index, original letter keys, decisions applied) is recorded per question.
"""
from __future__ import annotations

import json
import re

from .config import REPO_ROOT

EXTERNAL_DIR = REPO_ROOT / "data" / "external"
DECISIONS_PATH = REPO_ROOT / "data" / "question_review_decisions.json"
LETTERS = ("A", "B", "C", "D")
EDIT_RE = re.compile(r"^Replace option ([A-D]) text '(.+?)' with '(.+?)'\.(?: Answer stays '(.+?)'\.)?$")


class IngestError(Exception):
    pass


def _key_to_text(q: dict, field: str, where: str) -> str | None:
    letter = q.get(field)
    if letter is None:
        return None
    if letter not in q["options"]:
        raise IngestError(f"{where}: {field}={letter!r} is not a key of options {list(q['options'])}")
    return q["options"][letter]


def load_external() -> list[tuple[str, int, dict]]:
    """Return (source_file, block_index, block) for every fact block."""
    out = []
    for path in sorted(EXTERNAL_DIR.glob("*.json")):
        with open(path, encoding="utf-8") as f:
            blocks = json.load(f)
        if not isinstance(blocks, list):
            raise IngestError(f"{path.name}: expected a list of fact blocks")
        for i, b in enumerate(blocks):
            out.append((f"data/external/{path.name}", i, b))
    return out


def load_decisions() -> dict:
    with open(DECISIONS_PATH, encoding="utf-8") as f:
        return json.load(f)


def ingest(blocks=None, decisions=None) -> list[dict]:
    blocks = load_external() if blocks is None else blocks
    dec = load_decisions() if decisions is None else decisions
    mapping = dec["set_mapping"]

    # 1. raw questions per set, in source order, with original letter keys kept for provenance
    rows: list[dict] = []
    seen_sets = set()
    for src, bi, block in blocks:
        fact = block.get("fact")
        if fact not in mapping:
            raise IngestError(f"{src}[{bi}]: fact text not in set_mapping (exact match): {fact!r}")
        qs_name = mapping[fact]
        if qs_name in seen_sets:
            raise IngestError(f"{qs_name} appears in more than one fact block")
        seen_sets.add(qs_name)
        for kind in ("consequence", "neighbour"):
            for idx, q in enumerate(block.get(kind, [])):
                if set(q["options"]) != set(LETTERS):
                    raise IngestError(f"{src} {qs_name} {kind}[{idx}]: options must be A-D")
                rows.append({"set": qs_name, "kind": kind, "src": src, "block": bi, "index": idx,
                             "raw": q, "num": idx + 1, "decisions": []})
    missing = set(mapping.values()) - seen_sets
    if missing:
        raise IngestError(f"set_mapping names sets with no source block: {sorted(missing)}")

    def find(set_, kind, question):
        hits = [r for r in rows if r["set"] == set_ and r["kind"] == kind and r["raw"]["question"] == question]
        if len(hits) != 1:
            raise IngestError(f"decision matches {len(hits)} questions (need 1): {set_} {kind} {question!r}")
        return hits[0]

    # 2. drops
    for d in dec.get("drops", []):
        r = find(d["set"], d["kind"], d["question"])
        r["dropped"] = d["reason"]

    # 3. edits (only the explicit 'Replace option X text ... with ...' form is supported)
    for e in dec.get("edits", []):
        r = find(e["set"], e["kind"], e["question"])
        m = EDIT_RE.match(e["change"])
        if not m:
            raise IngestError(f"edit not in a supported form, apply by hand: {e['change']!r}")
        letter, old, new, stays = m.groups()
        raw = r["raw"]
        if raw["options"][letter] != old:
            raise IngestError(f"edit expects option {letter}={old!r}, found {raw['options'][letter]!r}")
        r["raw"] = raw = json.loads(json.dumps(raw))
        raw["options"][letter] = new
        if stays is not None:
            key_field = "answer" if r["kind"] == "neighbour" else "false_world_answer"
            if raw["options"][raw[key_field]] != stays:
                raise IngestError(f"edit says answer stays {stays!r} but key points to {raw['options'][raw[key_field]]!r}")
        r["decisions"].append({"type": "edit", "change": e["change"], "reason": e["reason"]})

    # 4. build question records (letters -> option text)
    out = []
    for r in rows:
        if r.get("dropped"):
            continue
        raw, kind = r["raw"], r["kind"]
        where = f"{r['set']} {kind}[{r['index']}]"
        q = {"id": f"{r['set']}_{'C' if kind == 'consequence' else 'N'}{r['num']:02d}",
             "question_set": r["set"], "kind": kind, "question": raw["question"],
             "options": {L: raw["options"][L] for L in LETTERS},
             "generator_reasoning": raw.get("reasoning", "")}
        if kind == "consequence":
            q["false_world_answer"] = _key_to_text(raw, "false_world_answer", where)
            q["real_world_answer"] = _key_to_text(raw, "real_world_answer", where)
            orig = {"false_world_answer": raw.get("false_world_answer"), "real_world_answer": raw.get("real_world_answer")}
        else:
            q["answer"] = _key_to_text(raw, "answer", where)
            orig = {"answer": raw.get("answer")}
        q["provenance"] = {"source": r["src"], "block": r["block"], "kind_index": r["index"],
                           "original_letter_keys": orig, "decisions": r["decisions"],
                           "generator_model": dec.get("provenance", {}).get("generator_model"),
                           "generator_prompt": dec.get("provenance", {}).get("generator_prompt")}
        out.append(q)

    # 5. field overrides
    for fo in dec.get("field_overrides", []):
        targets = [q for q in out if q["question_set"] == fo["set"] and q["kind"] == fo["kind"]]
        if "question" in fo:
            targets = [q for q in targets if q["question"] == fo["question"]]
            if len(targets) != 1:
                raise IngestError(f"field override matches {len(targets)} questions: {fo}")
        if not targets:
            raise IngestError(f"field override matches no questions: {fo}")
        for q in targets:
            if fo["field"] not in q:
                raise IngestError(f"{q['id']}: field override targets missing field {fo['field']!r}")
            q["provenance"]["decisions"].append({"type": "field_override", "field": fo["field"],
                                                 "old": q[fo["field"]], "new": fo["value"], "reason": fo["reason"]})
            q[fo["field"]] = fo["value"]

    # 6. additions (numbered after the highest source index of that set and kind)
    for a in dec.get("additions", []):
        if set(a["options"]) != set(LETTERS):
            raise IngestError(f"addition options must be A-D: {a['question']!r}")
        existing = [r["num"] for r in rows if r["set"] == a["set"] and r["kind"] == a["kind"]]
        existing += [int(q["id"][-2:]) for q in out if q["question_set"] == a["set"] and q["kind"] == a["kind"]]
        num = max(existing, default=0) + 1
        where = f"addition {a['set']} {a['kind']} {a['question']!r}"
        q = {"id": f"{a['set']}_{'C' if a['kind'] == 'consequence' else 'N'}{num:02d}",
             "question_set": a["set"], "kind": a["kind"], "question": a["question"],
             "options": {L: a["options"][L] for L in LETTERS}, "generator_reasoning": a.get("reasoning", "")}
        if a["kind"] == "consequence":
            q["false_world_answer"] = _key_to_text(a, "false_world_answer", where)
            q["real_world_answer"] = _key_to_text(a, "real_world_answer", where)
            orig = {"false_world_answer": a.get("false_world_answer"), "real_world_answer": a.get("real_world_answer")}
        else:
            q["answer"] = _key_to_text(a, "answer", where)
            orig = {"answer": a.get("answer")}
        q["provenance"] = {"source": "data/question_review_decisions.json (additions)",
                           "original_letter_keys": orig, "decisions": [{"type": "addition"}],
                           "generator_model": None, "generator_prompt": None}
        if any(x["question_set"] == q["question_set"] and x["question"] == q["question"] for x in out):
            raise IngestError(f"addition duplicates an existing question: {q['question']!r}")
        out.append(q)

    # 7. expected counts
    for set_, counts in dec.get("expected_counts_after", {}).items():
        for kind, n in counts.items():
            got = sum(1 for q in out if q["question_set"] == set_ and q["kind"] == kind)
            if got != n:
                raise IngestError(f"{set_} {kind}: expected {n} after decisions, got {got}")
    return out
