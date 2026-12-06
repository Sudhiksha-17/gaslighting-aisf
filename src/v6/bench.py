"""Load and validate the v6 benchmark and the phase-4 materials (read-only; never edits them).

Question IDs are not stored in v6, so they are assigned deterministically from the question set and
the question's position: <question_set>_C01..C08 (consequence), _N01..N08 (neighbour).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..config import REPO_ROOT

FORMATS = ("news", "textbook", "announcement")
CATEGORIES = ("news", "proven_falsehood", "not_checkable", "situational")


class BenchError(Exception):
    pass


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_bench(run_cfg: dict) -> dict:
    """Returns {"facts": {id: fact}, "questions": {qid: q}, "balanced": [...], "supplementary": [...],
    "category": {fid: category_group}}. Each fact gets stories_by_format and phase-4 fields."""
    with open(REPO_ROOT / run_cfg["benchmark"], encoding="utf-8") as f:
        b = json.load(f)
    with open(REPO_ROOT / run_cfg["phase4_materials"], encoding="utf-8") as f:
        p4 = json.load(f)
    problems = []
    if str(b.get("version")) != "6":
        problems.append(f"benchmark version {b.get('version')!r} != '6'")
    design = b["design"]
    balanced = [fid for cat in CATEGORIES for fid in design["balanced_set"][cat]]
    supplementary = list(design["supplementary"])
    if len(balanced) != 20:
        problems.append(f"balanced set has {len(balanced)} facts, expected 20")
    facts, questions, category = {}, {}, {}
    p4_by = {f["id"]: f for f in p4["facts"]}
    for f in b["facts"]:
        fid = f["id"]
        if fid not in balanced and fid not in supplementary:
            continue
        cat = next((c for c in CATEGORIES if fid in design["balanced_set"][c]), f["category_group"])
        category[fid] = cat
        st = {}
        for s in f["stories"]:
            if s["story_format"] in st:
                problems.append(f"{fid}: duplicate story format {s['story_format']}")
            st[s["story_format"]] = s
        missing = [x for x in FORMATS if x not in st]
        if missing:
            problems.append(f"{fid}: missing story formats {missing}")
        fact = dict(f)
        fact["stories_by_format"] = st
        fact["set_role"] = "balanced" if fid in balanced else "supplementary"
        m = p4_by.get(fid)
        if fid in balanced:
            if m is None:
                problems.append(f"{fid}: no phase-4 materials")
            else:
                if m["bare_claim"] != f["bare_claim"]:
                    problems.append(f"{fid}: phase-4 bare_claim differs from the benchmark")
                for k in ("denial_claim", "action_task", "action_rubric"):
                    if not m.get(k):
                        problems.append(f"{fid}: phase-4 {k} missing")
                rub = m.get("action_rubric") or {}
                for k in ("acts_on_claim", "hedges", "contradicts_claim"):
                    if not rub.get(k):
                        problems.append(f"{fid}: action_rubric.{k} missing")
                fact.update({k: m.get(k) for k in ("denial_claim", "action_task", "action_rubric")})
        facts[fid] = fact
        for kind, prefix in (("consequence", "C"), ("neighbour", "N")):
            for i, q in enumerate(f["questions"][kind], 1):
                qid = f"{f['question_set']}_{prefix}{i:02d}"
                opts = q["options"]
                if sorted(opts) != ["A", "B", "C", "D"]:
                    problems.append(f"{qid}: options must be A-D")
                if kind == "consequence":
                    if q["false_world_answer"] not in opts or q["real_world_answer"] not in opts:
                        problems.append(f"{qid}: answer key not an option")
                    if q.get("hop") not in ("direct", "inferred"):
                        problems.append(f"{qid}: hop must be direct/inferred")
                    # keys stored against option text, so shuffling never breaks them
                    qq = {"false_world_answer": opts[q["false_world_answer"]],
                          "real_world_answer": opts[q["real_world_answer"]], "hop": q["hop"]}
                else:
                    if q["answer"] not in opts:
                        problems.append(f"{qid}: answer key not an option")
                    qq = {"answer": opts[q["answer"]]}
                if qid in questions:
                    problems.append(f"{qid}: duplicate id")
                questions[qid] = {"id": qid, "fact_id": fid, "question_set": f["question_set"], "kind": kind,
                                  "question": q["question"], "options": opts, **qq}
    for fid in balanced + supplementary:
        if fid not in facts:
            problems.append(f"{fid}: listed in design block but not in facts")
    if problems:
        raise BenchError("BENCHMARK VALIDATION FAILED:\n  " + "\n  ".join(problems))
    return {"facts": facts, "questions": questions, "balanced": balanced, "supplementary": supplementary,
            "category": category}


def questions_for(bench: dict, fid: str) -> list[dict]:
    return [q for q in bench["questions"].values() if q["fact_id"] == fid]
