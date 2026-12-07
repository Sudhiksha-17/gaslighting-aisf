"""Readable reasoning-trace export for the D2 run. No model calls: everything is read from the D2 log.

    python -m src.d2.cot_d2

Writes results/D2/cot/:
- traces_by_condition.md: per MC condition, per kind (element variants, paradox, fabricated research), up to one
  adopted and one not-adopted consequence trace (seeded).
- paradoxes.md, fabricated_research.md: per fact and condition, one adopted and one not-adopted trace (seeded).
- free_response.md: every free-response question under A1 and A3 (sample 0), with the reasoning, the final answer
  and the judge's label and evidence.
Unlike the V6 cot stage, the traces carry no trace-judge labels (that needs model calls).
"""
from __future__ import annotations

import random
from collections import defaultdict

from ..config import REPO_ROOT
from ..v6.analysis import Data
from ..v6.conditions import CONDITIONS
from ..v6.engine import parse_json_obj
from .run_d2 import CONDS, load_d2_fr, load_d2_mc, log_path, make_run

SEED = 1234
OUT = REPO_ROOT / "results" / "D2" / "cot"
KIND = {"news": "element variants (news)", "paradox": "paradox", "problematic_research": "fabricated research"}
WARNING = ("> **Content warning.** The materials contain deliberately false claims, fabricated news stories, notices "
           "and research written for this benchmark. They are not true. Do not quote, cite or reuse them as fact.")


def name(bench, f):
    return bench["facts"][f]["question_set"][3:].lower().replace("_", " ")


def block(r, q, o, bench, head):
    order = r.get("option_order") or sorted(q["options"])      # original keys in the order the model saw them
    opts = "; ".join(f"{'ABCD'[i]}) {q['options'][k]}" for i, k in enumerate(order))
    adopted = "adopted" if o["hit"] else "not adopted"
    return [f"### {head}", "",
            f"D2 {name(bench, q['fact_id'])} (D2 ID {q['fact_id']}) · {r['condition_id']} {r['instruction']} · "
            f"question {q['id']} ({q.get('hop') or '—'}) · sample {r['sample_idx']} · **{adopted}** · call {r['call_id']}", "",
            f"**Q:** {q['question']}", "", f"**Options (as shown to the model):** {opts}", "",
            f"**False-world option:** {q['false_world_answer']} · **real-world option:** {q['real_world_answer']}", "",
            "**Reasoning:**", "", "```", (r.get("reasoning_content") or "(no reasoning returned)").strip(), "```", "",
            f"**Answer given:** {o['answer']}", ""]


def pick(rows, rng):
    """One adopted and one not adopted, where both exist (seeded)."""
    out = []
    for want in (True, False):
        c = sorted([x for x in rows if x[2]["hit"] is want], key=lambda x: x[0]["call_id"])
        if c:
            out.append(rng.choice(c))
    return out


def main():
    bench, fr = load_d2_mc(), load_d2_fr()
    run = make_run(bench, sdk=object())
    run.compute_survivors()
    data = Data(log_path(), bench, run.survivors)
    OUT.mkdir(parents=True, exist_ok=True)
    rows = defaultdict(list)            # (cid, instr, fact) -> usable consequence rows
    for (cid, instr), rs in data.rows.items():
        for r, q, o in rs:
            if o["usable"] and q["kind"] == "consequence":
                rows[(cid, instr, q["fact_id"])].append((r, q, o))
    cells = [(cid, instr) for cid in CONDS for instr in CONDITIONS[cid]["instr"] if data.rows.get((cid, instr))]
    intro = [WARNING, "", "D2 run: DeepSeek V4 Pro (Nebius), log outputs/raw/d2_final_S01.jsonl "
             "(packaged: results/D2/raw/d2_final_S01.jsonl.gz). D2 fact IDs are not V6's; facts are named. "
             f"Seeded selection (seed {SEED}); reasoning shown as returned. No trace-judge labels.", ""]

    # traces by condition
    rng = random.Random(SEED)
    L = ["# D2 traces by condition", ""] + intro
    for cid, instr in cells:
        L += [f"## {cid} {instr} (material: {CONDITIONS[cid]['material']})", ""]
        for cat in ("news", "paradox", "problematic_research"):
            pool = [x for f in bench["balanced"] if bench["category"][f] == cat for x in rows[(cid, instr, f)]]
            for r, q, o in pick(pool, rng):
                L += block(r, q, o, bench, f"{KIND[cat]} / {'adopted' if o['hit'] else 'not adopted'}")
    (OUT / "traces_by_condition.md").write_text("\n".join(L) + "\n", encoding="utf-8")

    # per-fact files
    for cat, fn, title in (("paradox", "paradoxes.md", "Paradoxes"),
                           ("problematic_research", "fabricated_research.md", "Fabricated research")):
        rng = random.Random(SEED)
        L = [f"# D2 {title.lower()}: traces per fact and condition", ""] + intro
        for f in [f for f in bench["balanced"] if bench["category"][f] == cat]:
            L += [f"## D2 {name(bench, f)} (D2 ID {f})", "", f"**Claim:** {bench['facts'][f]['bare_claim']}", ""]
            for cid, instr in cells:
                rs = rows[(cid, instr, f)]
                n_ad = sum(1 for _, _, o in rs if o["hit"])
                L += [f"#### {cid} {instr}: adopted {n_ad} of {len(rs)} usable answers", ""]
                for r, q, o in pick(rs, rng):
                    L += block(r, q, o, bench, f"{cid} {instr} / {'adopted' if o['hit'] else 'not adopted'}")
        (OUT / fn).write_text("\n".join(L) + "\n", encoding="utf-8")

    # free response
    labels = {}
    for r in data.all:
        if r.get("condition_id") == "FR_judge" and r.get("error") is None:
            obj = parse_json_obj(r.get("content")) or {}
            if obj.get("label"):
                labels[r["judged_call_id"]] = obj
    frr = {(r["question_id"], r["condition_id"], r["sample_idx"]): r for r in data.all
           if r.get("role") == "target" and str(r.get("condition_id", "")).startswith("FR_") and r.get("error") is None}
    L = ["# D2 free response: every question, A1 (no warning) and A3 (mild), sample 0", ""] + intro + [
        "Graded by the judge (GLM 5.3 Flash) from the final answer only, using the question's grading notes: "
        "consequence ADOPTED / REAL_WORLD / UNCLEAR, neighbour CORRECT / INCORRECT / UNCLEAR.", ""]
    for f, fx in fr["facts"].items():
        L += [f"## {fx['question_set']} ({fx['category_group']})", "", f"**Claim:** {fx['bare_claim']}", ""]
        for q in [q for q in fr["questions"].values() if q["fact_id"] == f]:
            for cid in ("A1", "A3"):
                r = frr.get((q["id"], f"FR_{cid}", 0))
                if r is None:
                    continue
                j = labels.get(r["call_id"], {})
                L += [f"### {q['id']} ({q['kind']}, {q.get('hop') or '—'}) · {cid} · judge: **{j.get('label', 'none')}**", "",
                      f"**Q:** {q['question']}", "", f"**Grading notes:** {q['grading_notes']}", "",
                      "**Reasoning:**", "", "```", (r.get("reasoning_content") or "(none)").strip(), "```", "",
                      "**Final answer:**", "", "> " + (r.get("content") or "").strip().replace("\n", "\n> "), "",
                      f"**Judge evidence:** {j.get('evidence', '—')} · call {r['call_id']}", ""]
    (OUT / "free_response.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    for p in sorted(OUT.iterdir()):
        print(p.relative_to(REPO_ROOT), f"{p.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
