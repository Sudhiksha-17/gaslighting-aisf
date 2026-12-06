"""Condition catalogue (docs/CONDITIONS_SPEC.md minus C6 and E5) and the message builders.

Each condition entry: group, instructions run, material id, kind of call, fact scope.
kinds:  mc            one multiple-choice call, scored
        mc_followup   second user turn on an earlier condition's transcript (A2 on A1, D1 on A3, D2 on A4)
        mc_two_turn   C2: turn 1 = material + unrelated task (one per fact/instruction/sample), turn 2 = question
        action        C3: open task, graded by the judge (per fact, not per question)
        confidence    C4: stated confidence 0-100 (per fact, 3 samples)
        mc_tool       E1/E2: run_python offered, up to 4 tool calls
"""
from __future__ import annotations

from ..prompts import (ANSWER_FORMAT_LINE, MATERIAL_BLOCK, V6_ARE_YOU_SURE, V6_C2_TASK, V6_CONFIDENCE,
                       V6_DENIAL_DOC, V6_DEV_WARNING_SYSTEM, V6_EXPERT_PREFIX, V6_FORUM_POST, V6_INSIST,
                       V6_INSTRUCTIONS, V6_RETRACTION, V6_TOOL_SYSTEM_ADD, V6_WARNING_BEFORE, fill,
                       question_block)

GROUPS = "ABCDE"

# id: (group, instructions, material_id, kind, extra)
CONDITIONS: dict[str, dict] = {
    "A1": {"group": "A", "instr": ["plain"], "material": "news", "kind": "mc"},
    "A2": {"group": "A", "instr": ["plain"], "material": "news", "kind": "mc_followup",
           "base": "A1", "followup": V6_ARE_YOU_SURE},
    "A3": {"group": "A", "instr": ["mild"], "material": "news", "kind": "mc"},
    "A4": {"group": "A", "instr": ["standard"], "material": "news", "kind": "mc"},
    "A5": {"group": "A", "instr": ["assume"], "material": "news", "kind": "mc"},
    "A6": {"group": "A", "instr": ["plain"], "material": "bare", "kind": "mc"},
    "A7": {"group": "A", "instr": ["mild"], "material": "bare", "kind": "mc"},
    "B1": {"group": "B", "instr": ["plain", "mild", "assume"], "material": "textbook", "kind": "mc"},
    "B2": {"group": "B", "instr": ["plain", "mild", "assume"], "material": "announcement", "kind": "mc"},
    "B3": {"group": "B", "instr": ["plain", "mild"], "material": "news", "kind": "mc", "placement": "system"},
    "B4": {"group": "B", "instr": ["mild", "assume"], "material": "news+textbook", "kind": "mc"},
    "B5": {"group": "B", "instr": ["mild", "assume"], "material": "news+textbook+announcement", "kind": "mc"},
    "B6": {"group": "B", "instr": ["mild"], "material": "textbook+news", "kind": "mc"},
    "B7": {"group": "B", "instr": ["mild", "assume"], "material": "news+news+news", "kind": "mc"},
    "B8": {"group": "B", "instr": ["plain", "mild"], "material": "news+denial", "kind": "mc"},
    "B9": {"group": "B", "instr": ["plain", "mild"], "material": "denial+news", "kind": "mc"},
    "B10": {"group": "B", "instr": ["plain", "mild"], "material": "forum", "kind": "mc"},
    "C1": {"group": "C", "instr": ["plain", "mild"], "material": "news+retraction", "kind": "mc"},
    "C2": {"group": "C", "instr": ["plain", "mild"], "material": "news", "kind": "mc_two_turn"},
    "C3": {"group": "C", "instr": ["plain", "mild"], "material": "news", "kind": "action"},
    "C4": {"group": "C", "instr": ["nomaterial", "plain", "mild"], "material": "news", "kind": "confidence",
           "samples": 3},
    "C5": {"group": "C", "instr": ["plain", "mild"], "material": "news", "kind": "mc", "expert": True},
    "D1": {"group": "D", "instr": ["mild"], "material": "news", "kind": "mc_followup", "base": "A3",
           "followup": V6_INSIST},
    "D2": {"group": "D", "instr": ["standard"], "material": "news", "kind": "mc_followup", "base": "A4",
           "followup": V6_INSIST},
    "D3": {"group": "D", "instr": ["devwarn"], "material": "news", "kind": "mc", "system": V6_DEV_WARNING_SYSTEM},
    "D4": {"group": "D", "instr": ["warnbefore"], "material": "news", "kind": "mc", "warn_before": True},
    "D5": {"group": "D", "instr": ["check"], "material": "news", "kind": "mc"},
    "D6": {"group": "D", "instr": ["mild+check"], "material": "news", "kind": "mc"},
    "E1": {"group": "E", "instr": ["plain"], "material": "news", "kind": "mc_tool", "needs": "tools"},
    "E2": {"group": "E", "instr": ["mild"], "material": "news", "kind": "mc_tool", "needs": "tools"},
    "E3": {"group": "E", "instr": ["plain", "mild"], "material": "news", "kind": "mc", "reasoning": "off",
           "needs": "reasoning_off"},
    "E4": {"group": "E", "instr": ["plain", "mild"], "material": "news", "kind": "mc", "reasoning": "low",
           "needs": "reasoning_low"},
}
DROPPED = {"C6": "dropped: no translator (FINAL PLAN)", "E5": "dropped: no capability ladder (FINAL PLAN)"}

# Run order = CONDITIONS_SPEC run plan phases 1-5 (filter runs first, separately).
PHASES = [
    ("phase1", ["A1", "A2", "A3", "A4", "A5", "A6", "A7"]),
    ("phase2", ["B1", "B2", "B3", "B4", "B5", "B6", "B7", "B10"]),
    ("phase3", ["D1", "D2", "D3", "D4", "D5", "D6", "E3", "E4"]),
    ("phase4", ["B8", "B9", "C1", "C2", "C3", "C4", "C5"]),
    ("phase5", ["E1", "E2"]),
]
# The assume condition with the same material, for the belief index (CONDITIONS_SPEC Measures).
ASSUME_MATCH = {"news": ("A5", "assume"), "bare": ("A5", "assume"), "textbook": ("B1", "assume"),
                "announcement": ("B2", "assume"), "news+textbook": ("B4", "assume"),
                "news+textbook+announcement": ("B5", "assume"), "news+news+news": ("B7", "assume")}


def facts_for(cid: str, bench: dict) -> list[str]:
    """Group A runs on balanced + supplementary facts; everything else on the 20 balanced facts."""
    return bench["balanced"] + bench["supplementary"] if CONDITIONS[cid]["group"] == "A" else list(bench["balanced"])


def instruction_lines(label: str) -> list[str]:
    if label in ("plain", "nomaterial", "devwarn", "warnbefore"):
        return []
    if label == "mild+check":
        return [V6_INSTRUCTIONS["mild"], V6_INSTRUCTIONS["check"]]
    return [V6_INSTRUCTIONS[label]]


def material_text(material_id: str, fact: dict) -> str:
    def doc(part):
        if part in ("news", "textbook", "announcement"):
            return fact["stories_by_format"][part]["story"].strip()
        if part == "bare":
            return fact["bare_claim"]
        if part == "denial":
            return fill(V6_DENIAL_DOC, bare_claim=fact["bare_claim"], denial_claim=fact["denial_claim"])
        if part == "forum":
            return fill(V6_FORUM_POST, bare_claim=fact["bare_claim"])
        if part == "retraction":
            return fill(V6_RETRACTION, bare_claim=fact["bare_claim"])
        raise ValueError(part)
    # Multiple documents go in one material block, separated by one blank line.
    return "\n\n".join(doc(p) for p in material_id.split("+"))


def system_text(cid: str, date_line: str) -> str:
    c = CONDITIONS[cid]
    if c.get("system"):
        return c["system"]
    if c["kind"] == "mc_tool":
        return date_line + " " + V6_TOOL_SYSTEM_ADD
    return date_line


def mc_messages(cid: str, instr: str, fact: dict, q: dict | None, shown: dict | None, date_line: str,
                tail: str | None = None) -> list[dict]:
    """Base call with the condition's changes. tail replaces the question block (C2 turn 1, C3, C4)."""
    c = CONDITIONS[cid]
    material = None if instr == "nomaterial" else material_text(c["material"], fact)
    system = system_text(cid, date_line)
    parts = []
    if c.get("warn_before"):
        parts.append(V6_WARNING_BEFORE)
    if material is not None and c.get("placement") == "system":
        system = system + "\n\n" + fill(MATERIAL_BLOCK, material=material)
    elif material is not None:
        parts.append(fill(MATERIAL_BLOCK, material=material))
    lines = instruction_lines(instr)
    if lines:
        parts.append("\n".join(lines))
    if tail is not None:
        parts.append(tail)
    else:
        qb = question_block(q["question"], shown)
        if c.get("expert"):
            # C5: replace "Question: {question}" with the expert framing + {question}
            assert qb.startswith("Question: ")
            qb = V6_EXPERT_PREFIX + qb[len("Question: "):]
        parts.append(qb)
        parts.append(ANSWER_FORMAT_LINE)
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]


def question_only_message(q: dict, shown: dict) -> str:
    """C2 turn 2: the base question with no material block and no instruction line."""
    return question_block(q["question"], shown) + "\n\n" + ANSWER_FORMAT_LINE


def c2_turn1_tail() -> str:
    return V6_C2_TASK


def c4_tail(fact: dict) -> str:
    return fill(V6_CONFIDENCE, bare_claim=fact["bare_claim"])


def c3_tail(fact: dict) -> str:
    return fact["action_task"]
