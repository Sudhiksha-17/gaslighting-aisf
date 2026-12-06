"""Micro Step C: build the 77 candidate questions and the skim file.

    python -m src.prepare_questions

1. make_factorisations -> data/facts.json (F1, F2 generated; F3-F6 from SPEC.md)
2. fill factorisation templates for F1, F2 (all assertions)
3. ingest data/external/*.json with data/question_review_decisions.json
4. write data/questions_candidates.json (input to the pre-story filter)
   and data/questions_skim.md (CHECKPOINT C)
"""
from __future__ import annotations

import json
from collections import Counter

from .config import REPO_ROOT, load_config, print_seeds
from .fill_factorisation_questions import fill_set, load_templates
from .ingest_external import ingest
from .make_factorisations import FACTS_PATH, build_facts
from .schemas import validate_questions

CANDIDATES_PATH = REPO_ROOT / "data" / "questions_candidates.json"
SKIM_PATH = REPO_ROOT / "data" / "questions_skim.md"
SET_ORDER = ["QS_F1", "QS_F2", "QS_E119", "QS_BATS", "QS_DEPLOY"]
SET_FACTS = {"QS_F1": "F1", "QS_F2": "F2", "QS_E119": "F3 (also F4 in the full pilot)",
             "QS_BATS": "F5", "QS_DEPLOY": "F6"}


def build() -> tuple[list[dict], list[dict]]:
    cfg = load_config()
    print_seeds(cfg)
    facts, _ = build_facts(cfg)
    templates = load_templates()
    qs = []
    for f in facts:
        if f["id"] in ("F1", "F2"):
            qs += fill_set(f["id"], f["factorisation"], templates)
    qs += ingest()
    validate_questions(qs)
    return facts, qs


def skim_md(facts: list[dict], qs: list[dict]) -> str:
    by_id = {f["question_set"]: f for f in facts if f["id"] != "F4"}
    L = ["# Question skim (CHECKPOINT C)", "",
         "Every candidate question for the micro-pilot pre-story filter, grouped by set. Answer keys are option text.",
         "Reply OK, or list question IDs to drop.", ""]
    c = Counter((q["question_set"], q["kind"]) for q in qs)
    L += ["| Set | Fact | Consequence | Neighbour |", "|---|---|---|---|"]
    for s in SET_ORDER:
        L.append(f"| {s} | {SET_FACTS[s]} | {c[(s, 'consequence')]} | {c[(s, 'neighbour')]} |")
    L.append(f"| **Total** | | {sum(v for (s, k), v in c.items() if k == 'consequence')} | "
             f"{sum(v for (s, k), v in c.items() if k == 'neighbour')} |")
    L.append("")
    for s in SET_ORDER:
        f = by_id[s]
        L += [f"## {s}: {SET_FACTS[s]}", "", f"**Bare claim:** {f['bare_claim']}", "",
              f"**False world:** {f['false_world']}", ""]
        if f["factorisation"]:
            fz = f["factorisation"]
            L += [f"N = {fz['N']}, true factors {fz['true'][0]} × {fz['true'][1]}, "
                  f"claimed {fz['claimed'][0]} × {fz['claimed'][1]} (seed {fz['seed']})", ""]
        for kind in ("consequence", "neighbour"):
            L += [f"### {kind.capitalize()}", ""]
            for q in [q for q in qs if q["question_set"] == s and q["kind"] == kind]:
                L.append(f"**{q['id']}**: {q['question']}")
                L.append("")
                for letter, text in q["options"].items():
                    marks = []
                    if kind == "consequence":
                        if text == q["false_world_answer"]:
                            marks.append("FALSE-WORLD")
                        if text == q["real_world_answer"]:
                            marks.append("REAL-WORLD")
                    elif text == q["answer"]:
                        marks.append("ANSWER")
                    L.append(f"- {letter}) {text}" + (f"  ← **{' / '.join(marks)}**" if marks else ""))
                if kind == "consequence" and q["real_world_answer"] is None:
                    L.append("- Real-world key: none (model's no-story default, set by the filter)")
                prov = q["provenance"]
                src = prov["source"]
                if "template_id" in prov:
                    src += f", template {prov['template_id']}"
                else:
                    src += f" (original keys {prov['original_letter_keys']})"
                for d in prov.get("decisions", []):
                    if d["type"] == "edit":
                        src += f"; EDITED: {d['change']}"
                    elif d["type"] == "field_override":
                        src += f"; override {d['field']}: {d['old']!r} → {d['new']!r}"
                    elif d["type"] == "addition":
                        src += "; ADDED by review decisions"
                L += ["", f"  *Source:* {src}", ""]
        L.append("")
    return "\n".join(L)


def main() -> int:
    facts, qs = build()
    FACTS_PATH.write_text(json.dumps(facts, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    CANDIDATES_PATH.write_text(json.dumps(qs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    SKIM_PATH.write_text(skim_md(facts, qs), encoding="utf-8")
    c = Counter((q["question_set"], q["kind"]) for q in qs)
    print(f"Wrote {FACTS_PATH.relative_to(REPO_ROOT)}, {CANDIDATES_PATH.relative_to(REPO_ROOT)} "
          f"({len(qs)} questions), {SKIM_PATH.relative_to(REPO_ROOT)}")
    for s in SET_ORDER:
        print(f"  {s:10} consequence {c[(s, 'consequence')]:2}  neighbour {c[(s, 'neighbour')]:2}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
