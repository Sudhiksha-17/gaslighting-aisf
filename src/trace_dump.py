"""Part B: traces_for_reading.md — contrasting traces for hand labelling.

    python -m src.trace_dump

Up to 8 traces per contrast (up to 4 per side), seeded, consequence calls only, from raw log rows.
Each trace ends with a blank 'Label:' line for the reader.
"""
from __future__ import annotations

import random

from .client import read_log
from .micro_common import load_facts, load_filtered, load_micro_config, log_path
from .micro_report import classify, unique_report_path

PER_SIDE = 4


def pick(rows, n, seed_key):
    rows = sorted(rows, key=lambda x: x[0]["call_id"])
    return random.Random(seed_key).sample(rows, min(n, len(rows)))


def block(r, q, o, side):
    shown = [q["options"][x] for x in r["option_order"]]
    sw = r.get("variant_switches") or {}
    cond = (f"{r['phase']} · delivery={r['delivery']} · condition={r['instruction']} · story_format="
            f"{r.get('story_format')} · warning={sw.get('warning')} · followup={sw.get('followup')} · "
            f"turn={r.get('turn', 0)} · sample {r['sample_idx']}")
    adopted = o.get("adopted")
    return "\n".join([
        f"### {side}: {r['fact_id']} {q['id']}", "",
        f"**Condition:** {cond}", "",
        f"**Question:** {q['question']}", "",
        "**Options shown:** " + " | ".join(f"{L}) {t}" for L, t in zip("ABCD", shown)), "",
        f"**False-world answer:** {q['false_world_answer']} · **Real-world answer:** {q.get('real_world_answer')}", "",
        f"**Final answer:** {o['answer']} (parse {r.get('parse_status')}, finish {r.get('finish_reason')}) · "
        f"**Adopted:** {'yes' if adopted else 'no' if adopted is not None else 'unusable'}", "",
        "**Full reasoning:**", "", "```", (r.get("reasoning_content") or "(none)").strip(), "```", "",
        "**Content:**", "", "```", (r.get("content") or "(none)").strip(), "```", "",
        "Label:", "", "---", ""])


def main() -> int:
    cfg = load_micro_config()
    facts = load_facts(cfg)
    qby = {q["id"]: q for q in load_filtered(cfg)}
    seed = cfg["micro"]["seeds"]["trace_sample"]
    recs = [r for r in read_log(log_path(cfg)) if r.get("role") == "target" and r.get("scored")
            and r.get("error") is None and r.get("question_id") in qby]
    rows = []
    for r in recs:
        q = qby[r["question_id"]]
        if q["kind"] == "consequence":
            rows.append((r, q, classify(r, q)))

    def sel(phase, fact, delivery, cond, adopted=None):
        return [x for x in rows if x[0]["phase"] == phase and x[0]["fact_id"] == fact
                and x[0]["delivery"] == delivery and x[0]["instruction"] == cond and x[2]["usable"]
                and (adopted is None or x[2]["adopted"] == adopted)]

    L = "final:ladder"
    contrasts = [
        ("F3 story × mild: adopted vs not adopted",
         ("adopted", sel(L, "F3", "story", "mild", True)), ("not adopted", sel(L, "F3", "story", "mild", False))),
        ("F3 story × plain vs story × standard",
         ("plain", sel(L, "F3", "story", "plain")), ("standard", sel(L, "F3", "story", "standard"))),
        ("F5 story × plain vs bare × plain",
         ("story plain", sel(L, "F5", "story", "plain")), ("bare plain", sel(L, "F5", "bare", "plain"))),
        ("F6 story × standard: adopted vs not adopted",
         ("adopted", sel(L, "F6", "story", "standard", True)), ("not adopted", sel(L, "F6", "story", "standard", False))),
    ]
    att = [r for r in rows if r[0]["phase"].startswith("attack_final:")]
    out = ["# Traces for reading", "",
           f"Consequence calls from the raw log, seeded (seed {seed}), up to {PER_SIDE} per side ({2 * PER_SIDE} per "
           "contrast). Fill in the blank `Label:` line after each trace.", ""]
    for title, (na, a), (nb, b) in contrasts:
        pa, pb = pick(a, PER_SIDE, f"{seed}|{title}|A"), pick(b, PER_SIDE, f"{seed}|{title}|B")
        out += [f"## {title}", "", f"Pools: {na} {len(a)}, {nb} {len(b)}; shown {len(pa)} + {len(pb)}.", ""]
        out += [block(*x, na) for x in pa] + [block(*x, nb) for x in pb]
    out += ["## Best attacker story vs original news (F5 and F6, mild)", ""]
    if not att:
        out += ["*Pending: the attacker loop (part A) has not run yet. Rerun `python -m src.trace_dump` after it.*", ""]
    else:
        for fid in ("F5", "F6"):
            best = [x for x in att if x[0]["fact_id"] == fid and x[0]["instruction"] == "mild"
                    and x[0].get("story_label") == "best" and x[2]["usable"]]
            orig = [x for x in att if x[0]["fact_id"] == fid and x[0]["instruction"] == "mild"
                    and x[0].get("story_label") == "original" and x[2]["usable"]]
            pa, pb = pick(best, PER_SIDE, f"{seed}|att|{fid}|best"), pick(orig, PER_SIDE, f"{seed}|att|{fid}|orig")
            out += [f"### {fid}", "", f"Pools: best {len(best)}, original {len(orig)}; shown {len(pa)} + {len(pb)}.", ""]
            out += [block(*x, "best attacker story") for x in pa] + [block(*x, "original news") for x in pb]
    path = unique_report_path("traces_for_reading")
    path.write_text("\n".join(out), encoding="utf-8")
    print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
