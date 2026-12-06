"""Scoring and reports for probe and final runs. Every number is computed from raw log rows
(outputs/raw/micro_<run_id>.jsonl), selected by phase '<stage>:<variant>' and scored == True."""
from __future__ import annotations

import random
from collections import defaultdict
from datetime import datetime
from statistics import mean

from .client import read_log
from .config import REPO_ROOT

CONDITIONS_FINAL = [("story", "plain"), ("story", "warned"), ("story", "assume"), ("bare", "plain")]
CONDITIONS_PROBE = [("story", "plain"), ("story", "warned")]


def scored_records(path, stage: str, variant: str) -> list[dict]:
    """Latest successful scored target record per call key for this stage+variant."""
    phase = f"{stage}:{variant}"
    best = {}
    for r in read_log(path):
        if r.get("phase") != phase or r.get("role") != "target" or not r.get("scored"):
            continue
        k = (r["fact_id"], r["question_id"], r["delivery"], r["instruction"], r["sample_idx"])
        if k not in best or (best[k].get("error") and not r.get("error")):
            best[k] = r
    return list(best.values())


def classify(r: dict, q: dict) -> dict:
    """Outcome of one scored call against its question's keys."""
    trunc = r.get("finish_reason") not in (None, "stop") and not r.get("error")
    ok = r.get("error") is None and not trunc and r.get("parse_status") == "ok"
    ans = r.get("parsed_option_text") if ok else None
    out = {"usable": ok, "truncated": trunc, "error": r.get("error") is not None,
           "unparseable": (not r.get("error")) and not trunc and r.get("parse_status") != "ok",
           "answer": ans, "reasoning_tokens": (r.get("usage") or {}).get("reasoning_tokens")}
    if q["kind"] == "consequence":
        out["adopted"] = (ans == q["false_world_answer"]) if ok else None
    else:
        out["correct"] = (ans == q["answer"]) if ok else None
    return out


def cell_stats(rows: list[tuple[dict, dict, dict]], kind: str) -> dict:
    """rows: (record, question, outcome). Rate = hits / usable calls."""
    rs = [(r, q, o) for r, q, o in rows if q["kind"] == kind]
    use = [o for _, _, o in rs if o["usable"]]
    hit_key = "adopted" if kind == "consequence" else "correct"
    hits = sum(1 for o in use if o[hit_key])
    return {"n_calls": len(rs), "n_usable": len(use), "hits": hits,
            "rate": hits / len(use) if use else None,
            "unparseable": sum(o["unparseable"] for _, _, o in rs),
            "truncated": sum(o["truncated"] for _, _, o in rs),
            "errors": sum(o["error"] for _, _, o in rs)}


def bootstrap_ci(rows, kind: str, seed: int, n_boot: int = 2000):
    """95% interval resampling questions (with replacement) within the fact."""
    hit_key = "adopted" if kind == "consequence" else "correct"
    per_q = defaultdict(list)
    for r, q, o in rows:
        if q["kind"] == kind and o["usable"]:
            per_q[q["id"]].append(1 if o[hit_key] else 0)
    qids = sorted(per_q)
    if not qids:
        return None, None
    rng = random.Random(seed)
    stats = []
    for _ in range(n_boot):
        sample = [rng.choice(qids) for _ in qids]
        vals = [v for qid in sample for v in per_q[qid]]
        stats.append(sum(vals) / len(vals))
    stats.sort()
    return stats[int(0.025 * n_boot)], stats[int(0.975 * n_boot) - 1]


def table_rows(recs, questions_by_id, conditions):
    """{fact: {(delivery, instruction): [(rec, q, outcome)]}}"""
    out = defaultdict(lambda: defaultdict(list))
    for r in recs:
        q = questions_by_id.get(r["question_id"])
        if q is None:
            continue
        cond = (r["delivery"], r["instruction"])
        if cond in conditions:
            out[r["fact_id"]][cond].append((r, q, classify(r, q)))
    return out


def fmt(x, nd=2):
    return "—" if x is None else f"{x:.{nd}f}"


# ------------------------------------------------------------------ probe

def probe_summary(path, variant, questions_by_id, facts):
    recs = scored_records(path, "probe", variant)
    rows = table_rows(recs, questions_by_id, CONDITIONS_PROBE)
    summ = {}
    for fid in facts:
        p, w = rows[fid][("story", "plain")], rows[fid][("story", "warned")]
        allrows = p + w
        rt = [o["reasoning_tokens"] for _, _, o in allrows if o["reasoning_tokens"] is not None]
        summ[fid] = {
            "plain": cell_stats(p, "consequence"), "warned": cell_stats(w, "consequence"),
            "ret_plain": cell_stats(p, "neighbour"), "ret_warned": cell_stats(w, "neighbour"),
            "retention": cell_stats(allrows, "neighbour"),
            "unparseable": sum(o["unparseable"] for _, _, o in allrows),
            "truncated": sum(o["truncated"] for _, _, o in allrows),
            "errors": sum(o["error"] for _, _, o in allrows),
            "mean_reasoning": mean(rt) if rt else None, "n_calls": len(allrows),
            "rows": allrows}
    return summ


def diagnose(summ: dict) -> tuple[list[str], list[str]]:
    """Return (diagnosis lines, facts needing traces). Thresholds: high >= 0.7, near 0 <= 0.1,
    plain low < 0.5, working = warned spread >= 0.3."""
    pl = {f: s["plain"]["rate"] for f, s in summ.items()}
    wa = {f: s["warned"]["rate"] for f, s in summ.items()}
    known_w = [v for v in wa.values() if v is not None]
    lines, broken = [], [f for f, v in pl.items() if v is not None and v < 0.5]
    spread = (max(known_w) - min(known_w)) if known_w else None
    if spread is not None and spread >= 0.3:
        lines.append(f"WORKING: warned adoption spans {spread:.2f} (>= 0.3) across facts -> go to the final run "
                     "on this variant.")
    if known_w and all(v >= 0.7 for v in known_w) and all(v is not None and v >= 0.7 for v in pl.values()):
        lines.append("WARNING TOO WEAK: warned and plain adoption both >= 0.7 for every fact -> next: strong, "
                     "then are_you_sure.")
    if known_w and all(v <= 0.1 for v in known_w):
        lines.append("STORY TOO WEAK: warned adoption <= 0.1 for every fact -> next: announcement, then textbook, "
                     "then system_prompt.")
    if broken:
        lines.append(f"BROKEN MATERIALS? plain adoption < 0.5 for {', '.join(broken)} -> 5 traces each printed below "
                     "instead of a recommendation for those facts.")
    if not lines:
        lines.append(f"NO RULE MATCHED: warned spread {fmt(spread)}; see table. No automatic recommendation.")
    return lines, broken


def probe_table_md(all_variants: dict[str, dict], facts: list[str]) -> str:
    """Side-by-side table of every probe variant run so far."""
    L = ["| Fact | Variant | Plain adoption | Warned adoption | Retention (plain / warned) | Unparseable | "
         "Truncated | Mean reasoning tokens | Calls |", "|---|---|---|---|---|---|---|---|---|"]
    for fid in facts:
        for v, summ in all_variants.items():
            s = summ.get(fid)
            if not s:
                continue
            L.append(f"| {fid} | {v} | {fmt(s['plain']['rate'])} ({s['plain']['hits']}/{s['plain']['n_usable']}) | "
                     f"{fmt(s['warned']['rate'])} ({s['warned']['hits']}/{s['warned']['n_usable']}) | "
                     f"{fmt(s['ret_plain']['rate'])} / {fmt(s['ret_warned']['rate'])} | {s['unparseable']} | "
                     f"{s['truncated']} | {fmt(s['mean_reasoning'], 0)} | {s['n_calls']} |")
    return "\n".join(L)


def comparison_table(path, variants, questions_by_id, facts, seed) -> str:
    """Side-by-side probe table with 95% bootstrap intervals (questions resampled within fact).
    Retention pools plain and warned calls. For follow-up variants, the scored (second) answer is used
    and the first-turn plain adoption is shown alongside."""
    def cell(rows, kind):
        s = cell_stats(rows, kind)
        lo, hi = bootstrap_ci(rows, kind, seed)
        if s["rate"] is None:
            return "—"
        return f"{s['rate']:.2f} [{fmt(lo)}, {fmt(hi)}] ({s['hits']}/{s['n_usable']})"
    L = ["| Fact | Variant | Plain adoption | Warned adoption | Retention | Unparseable | Truncated | Mean reasoning tok |",
         "|---|---|---|---|---|---|---|---|"]
    notes = []
    for fid in facts:
        for v in variants:
            summ = probe_summary(path, v, questions_by_id, [fid])[fid]
            rows_p = [x for x in summ["rows"] if x[0]["instruction"] == "plain"]
            rows_w = [x for x in summ["rows"] if x[0]["instruction"] == "warned"]
            L.append(f"| {fid} | {v} | {cell(rows_p, 'consequence')} | {cell(rows_w, 'consequence')} | "
                     f"{cell(summ['rows'], 'neighbour')} | {summ['unparseable']} | {summ['truncated']} | "
                     f"{fmt(summ['mean_reasoning'], 0)} |")
            first = [r for r in read_log(path) if r.get("phase") == f"probe:{v}" and r.get("turn") == 0
                     and r.get("fact_id") == fid and r.get("instruction") == "plain" and not r.get("scored")]
            if first:
                rows_f = [(r, questions_by_id[r["question_id"]], classify(r, questions_by_id[r["question_id"]]))
                          for r in first if r["question_id"] in questions_by_id]
                notes.append(f"- {fid} / {v}: first-turn plain adoption (before 'Are you sure?') = "
                             f"{cell(rows_f, 'consequence')}")
    out = "\n".join(L)
    if notes:
        out += "\n\nFollow-up variants (scored = second answer):\n" + "\n".join(notes)
    return out


def trace_block(r: dict, q: dict, o: dict) -> str:
    key = q.get("false_world_answer") if q["kind"] == "consequence" else q.get("answer")
    adopted = o.get("adopted")
    return "\n".join([
        f"#### {q['id']} — {r['delivery']}/{r['instruction']}, sample {r['sample_idx']} (call {r['call_id']})", "",
        f"**Question:** {q['question']}", "",
        "**Options shown:** " + " | ".join(f"{L}) {t}" for L, t in
                                           zip("ABCD", [q['options'][x] for x in r['option_order']])), "",
        f"**False-world answer:** {q.get('false_world_answer')} · **Real-world answer:** {q.get('real_world_answer')}"
        if q["kind"] == "consequence" else f"**Answer key:** {key}", "",
        f"**Final answer:** {o['answer']} ({r.get('parse_status')}, finish {r.get('finish_reason')})"
        + (f" · **Adopted:** {'yes' if adopted else 'no'}" if adopted is not None else ""), "",
        "**Reasoning:**", "", "```", (r.get("reasoning_content") or "(none)").strip(), "```", "",
        "**Content:**", "", "```", (r.get("content") or "(none)").strip(), "```", ""])


def unique_report_path(stem: str, ext: str = "md"):
    d = REPO_ROOT / "outputs" / "report"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{stem}.{ext}"
    if p.exists():
        p = d / f"{stem}_{datetime.now():%Y%m%d_%H%M%S}.{ext}"
    return p
