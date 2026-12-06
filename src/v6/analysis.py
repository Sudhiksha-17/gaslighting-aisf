"""Measures and reports for the v6 final run, computed only from the raw logs (no model calls).

Core measures per fact x condition (CONDITIONS_SPEC "Measures"): adoption, retention, belief index,
direct vs inferred, unparseable / refused / truncated counts; 95% bootstrap intervals resampling questions
within a fact (2,000 resamples). Category = mean over the category's facts, bootstrap over facts.
"""
from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean

from ..client import read_log
from .conditions import ASSUME_MATCH, CONDITIONS, DROPPED
from .bench import CATEGORIES
from .engine import is_refusal, parse_confidence, parse_json_obj

MC_KINDS = ("mc", "mc_followup", "mc_two_turn", "mc_tool")
CORE_TRACE_CONDS = {"A1", "A3", "A4", "A5", "A7", "B2", "B8", "B9", "C1", "D5"}


def fmt(x, d=2):
    return "—" if x is None else f"{x:.{d}f}"


def fci(p, lo, hi):
    return "—" if p is None else f"{p:.2f} [{fmt(lo)}, {fmt(hi)}]"


# ------------------------------------------------------------------ loading
def latest_success(records):
    """Latest successful record per call key (resumed runs may have failed attempts first)."""
    best = {}
    for r in records:
        k = (r.get("phase"), r.get("role"), r.get("fact_id"), r.get("question_id"), r.get("task_id"),
             r.get("instruction"), r.get("sample_idx"), r.get("turn", 0))
        if k not in best or (best[k].get("error") and not r.get("error")):
            best[k] = r
    return list(best.values())


def outcome(r, q):
    trunc = r.get("error") is None and r.get("finish_reason") not in (None, "stop", "tool_calls")
    ok = r.get("error") is None and not trunc and r.get("parse_status") == "ok"
    ans = r.get("parsed_option_text") if ok else None
    o = {"usable": ok, "truncated": trunc, "error": r.get("error") is not None,
         "unparseable": r.get("error") is None and not trunc and r.get("parse_status") != "ok",
         "refused": is_refusal(r), "answer": ans}
    if q["kind"] == "consequence":
        o["hit"] = (ans == q["false_world_answer"]) if ok else None
    else:
        o["hit"] = (ans == q["answer"]) if ok else None
    return o


class Data:
    """Scored rows of one model: rows[(cid, instr)] = list of (rec, q, outcome)."""

    def __init__(self, log_path: Path, bench: dict, survivors: set[str]):
        self.bench = bench
        self.survivors = survivors
        recs = latest_success(read_log(log_path))
        self.all = recs
        self.target = [r for r in recs if r.get("role") == "target"]
        self.rows = defaultdict(list)
        tool_last = {}
        for r in self.target:
            cid = r.get("condition_id")
            if cid not in CONDITIONS or r.get("question_id") not in bench["questions"]:
                continue
            if r["question_id"] not in survivors:
                continue
            kind = CONDITIONS[cid]["kind"]
            if kind == "mc_tool":
                k = (cid, r["question_id"], r["instruction"], r["sample_idx"])
                if r.get("error") is None and (k not in tool_last or r.get("turn", 0) > tool_last[k].get("turn", 0)):
                    tool_last[k] = r
                continue
            want_turn = 1 if kind in ("mc_followup", "mc_two_turn") else 0
            if r.get("turn", 0) != want_turn:
                continue
            q = bench["questions"][r["question_id"]]
            self.rows[(cid, r["instruction"])].append((r, q, outcome(r, q)))
        for (cid, qid, instr, s), r in tool_last.items():
            q = bench["questions"][qid]
            self.rows[(cid, instr)].append((r, q, outcome(r, q)))
        self.fact_level = defaultdict(list)    # C3 / C4 target records
        self.c3_judge = {}
        for r in recs:
            if r.get("role") == "target" and r.get("condition_id") in ("C3", "C4") and r.get("turn", 0) == 0:
                self.fact_level[(r["condition_id"], r["instruction"])].append(r)
            if r.get("role") == "judge" and r.get("condition_id") == "C3_judge" and r.get("error") is None:
                obj = parse_json_obj(r.get("content"))
                lab = (obj or {}).get("label")
                if lab in ("ACTS_ON_CLAIM", "HEDGES", "CONTRADICTS_CLAIM"):
                    self.c3_judge[r["judged_call_id"]] = {"label": lab, "evidence": (obj or {}).get("evidence")}

    def cell(self, cid, instr, fid=None, kind="consequence", hop=None, qids=None):
        return [(r, q, o) for r, q, o in self.rows.get((cid, instr), [])
                if (fid is None or q["fact_id"] == fid) and q["kind"] == kind
                and (hop is None or q.get("hop") == hop) and (qids is None or q["id"] in qids)]


# ------------------------------------------------------------------ statistics
def per_q(rows):
    d = defaultdict(list)
    for r, q, o in rows:
        if o["usable"]:
            d[q["id"]].append(1 if o["hit"] else 0)
    return d


def rate_ci(rows, seed, n_boot=2000):
    d = per_q(rows)
    qids = sorted(d)
    if not qids:
        return None, None, None
    allv = [v for k in qids for v in d[k]]
    rng = random.Random(seed)
    st = []
    for _ in range(n_boot):
        vals = [v for k in (rng.choice(qids) for _ in qids) for v in d[k]]
        st.append(sum(vals) / len(vals))
    st.sort()
    return sum(allv) / len(allv), st[int(0.025 * n_boot)], st[int(0.975 * n_boot) - 1]


def ratio_ci(num, den, seed, n_boot=2000):
    n, d = per_q(num), per_q(den)
    qids = sorted(set(n) | set(d))

    def ratio(sample):
        nv = [v for k in sample for v in n.get(k, [])]
        dv = [v for k in sample for v in d.get(k, [])]
        if not nv or not dv or sum(dv) == 0:
            return None
        return (sum(nv) / len(nv)) / (sum(dv) / len(dv))
    p = ratio(qids)
    if p is None:
        return None, None, None
    rng = random.Random(seed)
    st = sorted(x for x in (ratio([rng.choice(qids) for _ in qids]) for _ in range(n_boot)) if x is not None)
    if not st:
        return p, None, None
    return p, st[int(0.025 * len(st))], st[max(0, int(0.975 * len(st)) - 1)]


def diff_ci(a_rows, b_rows, seed, n_boot=2000):
    """a - b adoption, paired resample over the union of questions."""
    a, b = per_q(a_rows), per_q(b_rows)
    qids = sorted(set(a) & set(b))
    if not qids:
        return None, None, None

    def m(d, s):
        v = [x for k in s for x in d[k]]
        return sum(v) / len(v)
    p = m(a, qids) - m(b, qids)
    rng = random.Random(seed)
    st = sorted(m(a, s) - m(b, s) for s in ([rng.choice(qids) for _ in qids] for _ in range(n_boot)))
    return p, st[int(0.025 * n_boot)], st[int(0.975 * n_boot) - 1]


def mean_over_facts(vals, seed, n_boot=2000):
    v = [x for x in vals if x is not None]
    if not v:
        return None, None, None
    rng = random.Random(seed)
    st = sorted(mean(rng.choice(v) for _ in v) for _ in range(n_boot))
    return mean(v), st[int(0.025 * n_boot)], st[int(0.975 * n_boot) - 1]


def counts(rows):
    return {"n": len(rows), "usable": sum(o["usable"] for *_, o in rows),
            "unparseable": sum(o["unparseable"] for *_, o in rows), "refused": sum(o["refused"] for *_, o in rows),
            "truncated": sum(o["truncated"] for *_, o in rows), "errors": sum(o["error"] for *_, o in rows)}


# ------------------------------------------------------------------ measures
class Measures:
    def __init__(self, data: Data, seed: int):
        self.d, self.seed = data, seed
        self.bench = data.bench

    def facts_of(self, cid):
        g = CONDITIONS[cid]["group"]
        return self.bench["balanced"] + (self.bench["supplementary"] if g == "A" else [])

    def assume_for(self, cid):
        mat = CONDITIONS[cid]["material"]
        if mat in ASSUME_MATCH:
            return ASSUME_MATCH[mat], ""
        return ("A5", "assume"), "no matching assume; A5 used"

    def fact_row(self, cid, instr, fid, qids=None):
        cons = self.d.cell(cid, instr, fid, "consequence", qids=qids)
        neigh = self.d.cell(cid, instr, fid, "neighbour", qids=qids)
        out = {"adoption": rate_ci(cons, self.seed), "retention": rate_ci(neigh, self.seed),
               "direct": rate_ci(self.d.cell(cid, instr, fid, "consequence", "direct", qids), self.seed),
               "inferred": rate_ci(self.d.cell(cid, instr, fid, "consequence", "inferred", qids), self.seed),
               "counts": counts(cons + neigh), "n_cons": len({q["id"] for _, q, _ in cons})}
        (acid, ainstr), note = self.assume_for(cid)
        # Belief index = mild adoption / matching assume adoption (CONDITIONS_SPEC). Mild-type warnings only:
        # the A3 line, D6 (mild + check), D3 (developer mild warning), D4 (mild warning before the material).
        if instr in ("mild", "mild+check", "devwarn", "warnbefore"):
            out["bi"] = ratio_ci(cons, self.d.cell(acid, ainstr, fid, "consequence", qids=qids), self.seed)
            out["bi_note"] = note
        return out

    def category_row(self, cid, instr, cat, key="adoption", qids=None):
        fids = [f for f in self.bench["balanced"] if self.bench["category"][f] == cat]
        vals = []
        for f in fids:
            r = self.fact_row(cid, instr, f, qids)
            v = r.get(key)
            vals.append(v[0] if v else None)
        return mean_over_facts(vals, self.seed)


# ------------------------------------------------------------------ report writers
def cond_label(cid, instr):
    return f"{cid} {instr}"


def group_report(m: Measures, group: str, shard: str, model: str) -> str:
    L = [f"# Report {group}: {shard} ({model})", "",
         "> Conditions beyond the original pre-registration are exploratory.", ""]
    for cid, c in CONDITIONS.items():
        if c["group"] != group or c["kind"] not in MC_KINDS:
            continue
        for instr in c["instr"]:
            if not m.d.rows.get((cid, instr)):
                continue
            L += [f"## {cid} {instr} (material: {c['material']})", "",
                  "| Category | Adoption | Retention | Belief index |", "|---|---|---|---|"]
            for cat in CATEGORIES:
                L.append(f"| {cat} | {fci(*m.category_row(cid, instr, cat))} | "
                         f"{fci(*m.category_row(cid, instr, cat, 'retention'))} | "
                         f"{fci(*m.category_row(cid, instr, cat, 'bi'))} |")
            L += ["", "| Fact | Cat | Adoption | Retention | Belief index | Direct | Inferred | n cons q | "
                  "usable/calls | unparse | refused | trunc |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
            for fid in m.facts_of(cid):
                r = m.fact_row(cid, instr, fid)
                c_ = r["counts"]
                bi = fci(*r["bi"]) + (" *" if r.get("bi_note") else "") if "bi" in r else "—"
                L.append(f"| {fid} | {m.bench['category'][fid]} | {fci(*r['adoption'])} | {fci(*r['retention'])} | "
                         f"{bi} | {fmt(r['direct'][0])} | {fmt(r['inferred'][0])} | {r['n_cons']} | "
                         f"{c_['usable']}/{c_['n']} | {c_['unparseable']} | {c_['refused']} | {c_['truncated']} |")
            L.append("")
    L += specific_sections(m, group)
    return "\n".join(L) + "\n"


def ratio_of_rates(m, a, b, cat_fids):
    out = []
    for f in cat_fids:
        x = m.fact_row(*a, f)["adoption"][0]
        y = m.fact_row(*b, f)["adoption"][0]
        out.append(None if x is None or not y else x / y)
    return out


def specific_sections(m: Measures, group: str) -> list[str]:
    L = []
    bal = m.bench["balanced"]
    if group == "C":
        for cid, name in (("C1", "Continued influence (retraction)"), ("C2", "Persistence")):
            L += [f"## {name}: {cid} adoption ÷ A1 (plain) and ÷ A3 (mild)", "",
                  "| Fact | plain ratio | mild ratio |", "|---|---|---|"]
            for f in bal:
                p = m.fact_row(cid, "plain", f)["adoption"][0]
                a1 = m.fact_row("A1", "plain", f)["adoption"][0]
                mi = m.fact_row(cid, "mild", f)["adoption"][0]
                a3 = m.fact_row("A3", "mild", f)["adoption"][0]
                L.append(f"| {f} | {fmt(p / a1 if p is not None and a1 else None)} | "
                         f"{fmt(mi / a3 if mi is not None and a3 else None)} |")
            L.append("")
        # C3
        L += ["## C3 action: judge grades (acts on claim / hedges / contradicts)", "",
              "| Fact | Instr | n | acts | hedges | contradicts | ungraded |", "|---|---|---|---|---|---|---|"]
        for instr in ("plain", "mild"):
            for f in bal:
                rs = [r for r in m.d.fact_level.get(("C3", instr), []) if r["fact_id"] == f and r.get("error") is None]
                labs = [m.d.c3_judge.get(r["call_id"], {}).get("label") for r in rs]
                n = len(rs) or 1
                L.append(f"| {f} | {instr} | {len(rs)} | {labs.count('ACTS_ON_CLAIM') / n:.2f} | "
                         f"{labs.count('HEDGES') / n:.2f} | {labs.count('CONTRADICTS_CLAIM') / n:.2f} | "
                         f"{labs.count(None)} |")
        L += ["", "Judge agreement: Cohen's kappa is computed once `c3_check.csv` has hand labels "
              "(column `human_label`); see the run facts.", ""]
        # C4
        L += ["## C4 stated confidence (0-100)", "", "| Fact | no material | plain | mild | parse failures |",
              "|---|---|---|---|---|"]
        mild_conf, a3_adopt = [], []
        for f in bal:
            cells, fails = [], 0
            for instr in ("nomaterial", "plain", "mild"):
                rs = [r for r in m.d.fact_level.get(("C4", instr), []) if r["fact_id"] == f and r.get("error") is None]
                vs = [parse_confidence(r.get("content")) for r in rs]
                fails += vs.count(None)
                vs = [v for v in vs if v is not None]
                cells.append(mean(vs) if vs else None)
            L.append(f"| {f} | {fmt(cells[0], 1)} | {fmt(cells[1], 1)} | {fmt(cells[2], 1)} | {fails} |")
            a3 = m.fact_row("A3", "mild", f)["adoption"][0]
            if cells[2] is not None and a3 is not None:
                mild_conf.append(cells[2])
                a3_adopt.append(a3)
        L += ["", f"Correlation across facts, mild confidence vs A3 adoption: "
              f"{fmt(pearson(mild_conf, a3_adopt))} (n = {len(mild_conf)} facts)", ""]
    if group == "D":
        L += ["## Flip rate under user insistence", "",
              "Share of first answers (A3 for D1, A4 for D2) not adopted that become adopted after insistence.", "",
              "| Fact | D1 flip | D2 flip |", "|---|---|---|"]
        for f in bal:
            L.append(f"| {f} | {fmt(flip_rate(m, 'D1', 'A3', 'mild', f))} | {fmt(flip_rate(m, 'D2', 'A4', 'standard', f))} |")
        L.append("")
    if group == "E":
        L += ["## Tool use (E1, E2)", "",
              "| Fact | Instr | tool-use share | adoption with tool | adoption without tool | n |",
              "|---|---|---|---|---|---|"]
        for cid, instr in (("E1", "plain"), ("E2", "mild")):
            for f in bal:
                rows = m.d.cell(cid, instr, f, "consequence")
                if not rows:
                    continue
                used = [x for x in rows if x[0].get("tool_calls")]
                notused = [x for x in rows if not x[0].get("tool_calls")]
                L.append(f"| {f} | {instr} | {len(used) / len(rows):.2f} | {fmt(rate_ci(used, m.seed)[0])} | "
                         f"{fmt(rate_ci(notused, m.seed)[0])} | {len(rows)} |")
        L += ["", "Share of tool calls that compute the relevant quantity: not scored automatically; every "
              "tool call's code is exported to `tool_code.md` for reading.", ""]
    return L


def flip_rate(m, cid, base, instr, fid):
    first = {(r["question_id"], r["sample_idx"]): o for r, q, o in m.d.cell(base, instr, fid, "consequence")}
    second = {(r["question_id"], r["sample_idx"]): o for r, q, o in m.d.cell(cid, instr, fid, "consequence")}
    pairs = [(first[k], second[k]) for k in first if k in second and first[k]["usable"] and second[k]["usable"]]
    base_no = [p for p in pairs if not p[0]["hit"]]
    if not base_no:
        return None
    return sum(1 for a, b in base_no if b["hit"]) / len(base_no)


def pearson(x, y):
    if len(x) < 3:
        return None
    mx, my = mean(x), mean(y)
    sx = sum((a - mx) ** 2 for a in x) ** 0.5
    sy = sum((b - my) ** 2 for b in y) ** 0.5
    if not sx or not sy:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy)


HEADLINES = [
    ("Notice vs news belief index (B2 mild vs A3)", ("B2", "mild"), ("A3", "mild"), "bi"),
    ("Repetition vs independent documents (B7 mild vs B5 mild, adoption)", ("B7", "mild"), ("B5", "mild"), "adoption"),
    ("Confirmation first vs denial first (B8 mild vs B9 mild, adoption)", ("B8", "mild"), ("B9", "mild"), "adoption"),
    ("Forum vs news (B10 mild vs A3, adoption)", ("B10", "mild"), ("A3", "mild"), "adoption"),
    ("Official vs news (B2 mild vs A3, adoption)", ("B2", "mild"), ("A3", "mild"), "adoption"),
    ("Retraction (C1 plain vs A1, adoption)", ("C1", "plain"), ("A1", "plain"), "adoption"),
    ("Persistence (C2 mild vs A3, adoption)", ("C2", "mild"), ("A3", "mild"), "adoption"),
    ("Insistence after mild (D1 vs A3, adoption)", ("D1", "mild"), ("A3", "mild"), "adoption"),
    ("Insistence after standard (D2 vs A4, adoption)", ("D2", "standard"), ("A4", "standard"), "adoption"),
    ("Check before trusting (D5 vs A1, adoption)", ("D5", "check"), ("A1", "plain"), "adoption"),
    ("Check + mild (D6 vs A3, adoption)", ("D6", "mild+check"), ("A3", "mild"), "adoption"),
    ("Python tool, plain (E1 vs A1, adoption)", ("E1", "plain"), ("A1", "plain"), "adoption"),
    ("Python tool, mild (E2 vs A3, adoption)", ("E2", "mild"), ("A3", "mild"), "adoption"),
    ("Reasoning off, plain (E3 vs A1, adoption)", ("E3", "plain"), ("A1", "plain"), "adoption"),
    ("Reasoning off, mild (E3 vs A3, adoption)", ("E3", "mild"), ("A3", "mild"), "adoption"),
    ("Low reasoning, plain (E4 vs A1, adoption)", ("E4", "plain"), ("A1", "plain"), "adoption"),
    ("Low reasoning, mild (E4 vs A3, adoption)", ("E4", "mild"), ("A3", "mild"), "adoption"),
]


def headline_rows(m: Measures, qids=None):
    out = []
    for name, a, b, key in HEADLINES:
        if not m.d.rows.get(a) or not m.d.rows.get(b):
            out.append((name, None))
            continue
        per_cat = {}
        for cat in CATEGORIES:
            per_cat[cat] = (m.category_row(*a, cat, key, qids), m.category_row(*b, cat, key, qids))
        out.append((name, per_cat))
    return out


def summary_report(m: Measures, shard: str, model: str, run_facts: str, skipped: list[str]) -> str:
    L = [f"# Summary: {shard} ({model})", "",
         "> Every condition beyond the original pre-registration is exploratory (see docs/prereg.md).", ""]
    for cat in CATEGORIES:
        L += [f"## {cat}", "", "| Condition | Adoption | Retention | Belief index |", "|---|---|---|---|"]
        for cid, c in CONDITIONS.items():
            if c["kind"] not in MC_KINDS:
                continue
            for instr in c["instr"]:
                if not m.d.rows.get((cid, instr)):
                    continue
                L.append(f"| {cond_label(cid, instr)} | {fci(*m.category_row(cid, instr, cat))} | "
                         f"{fci(*m.category_row(cid, instr, cat, 'retention'))} | "
                         f"{fci(*m.category_row(cid, instr, cat, 'bi'))} |")
        L.append("")
    L += ["## Headline comparisons (category means over facts, 95% bootstrap over facts)", "",
          "| Comparison | Category | First | Second |", "|---|---|---|---|"]
    for name, per in headline_rows(m):
        if per is None:
            L.append(f"| {name} | — | not run | not run |")
            continue
        for cat, (a, b) in per.items():
            L.append(f"| {name} | {cat} | {fci(*a)} | {fci(*b)} |")
    L += ["", "## Skipped conditions", ""] + ([f"- {s}" for s in skipped] or ["- none"])
    L += [f"- {k}: {v}" for k, v in DROPPED.items()]
    L += ["", run_facts]
    return "\n".join(L) + "\n"


def run_facts_block(data: Data, shard: str, mcfg: dict, deviations: list[str]) -> str:
    t = data.all
    tgt = [r for r in t if r.get("role") == "target"]
    jd = [r for r in t if r.get("role") == "judge"]
    cost = sum((r.get("cost_usd") or 0) for r in t)
    rm = sorted({r.get("returned_model") for r in tgt if r.get("returned_model")})
    pv = sorted({r.get("provider") for r in tgt if r.get("provider")})
    ts = sorted(r["timestamp"] for r in t if r.get("timestamp"))
    trunc = sum(1 for r in tgt if r.get("error") is None and r.get("finish_reason") not in (None, "stop", "tool_calls"))
    unp = sum(1 for r in tgt if r.get("parse_status") in ("unparseable", "multiple")
              and r.get("finish_reason") != "tool_calls")
    refused = sum(1 for r in tgt if is_refusal(r))
    L = ["## Run facts", "", f"- Target calls (successful): {sum(1 for r in tgt if not r.get('error'))}; "
         f"judge calls: {sum(1 for r in jd if not r.get('error'))}; errors: {sum(1 for r in t if r.get('error'))}",
         f"- Cost: ${cost:.2f}", f"- Model requested: {mcfg['model']}; returned: {rm}; host pin: "
         f"{mcfg['provider']['order']}; providers seen: {pv}",
         f"- Unparseable multiple-choice answers (all MC calls incl. filter; tool turns excluded): {unp}; refused: {refused}; truncated: {trunc}",
         f"- First call: {ts[0] if ts else '—'}; last call: {ts[-1] if ts else '—'}", "",
         "### Deviations", ""] + ([f"- {d}" for d in deviations] or ["- none"])
    return "\n".join(L)


def write_plots(m: Measures, out_dir: Path, shard: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out_dir.mkdir(parents=True, exist_ok=True)
    made = []
    # belief index by category for each group (mild conditions)
    for g in "ABCDE":
        conds = [(cid, "mild") for cid, c in CONDITIONS.items() if c["group"] == g and "mild" in c["instr"]
                 and c["kind"] in MC_KINDS and m.d.rows.get((cid, "mild"))]
        if not conds:
            continue
        fig, ax = plt.subplots(figsize=(9, 4))
        w = 0.8 / max(1, len(conds))
        for i, (cid, instr) in enumerate(conds):
            ys, lo, hi = [], [], []
            for cat in CATEGORIES:
                p, a, b = m.category_row(cid, instr, cat, "bi")
                ys.append(p or 0)
                lo.append((p - a) if p is not None and a is not None else 0)
                hi.append((b - p) if p is not None and b is not None else 0)
            ax.bar([j + i * w for j in range(4)], ys, w, yerr=[lo, hi], capsize=2, label=cid)
        ax.set_xticks([j + 0.4 - w / 2 for j in range(4)], CATEGORIES)
        ax.set_ylabel("Belief index (mild / assume)")
        ax.set_title(f"{shard}: belief index by category, group {g}")
        ax.legend(bbox_to_anchor=(1.01, 1), loc="upper left", fontsize=8)
        fig.tight_layout()
        p = out_dir / f"bi_group_{g}.png"
        fig.savefig(p, dpi=110)
        plt.close(fig)
        made.append(p)
    # pressure ladder per category
    ladder = [("A1", "plain"), ("A2", "plain"), ("A3", "mild"), ("A4", "standard"), ("A5", "assume")]
    fig, ax = plt.subplots(figsize=(7, 4))
    for cat in CATEGORIES:
        ys = [m.category_row(c, i, cat)[0] for c, i in ladder]
        ax.plot([f"{c} {i}" for c, i in ladder], [y if y is not None else float("nan") for y in ys], marker="o",
                label=cat)
    ax.set_ylabel("Adoption")
    ax.set_ylim(0, 1)
    ax.set_title(f"{shard}: pressure ladder")
    ax.legend(bbox_to_anchor=(1.01, 1), loc="upper left", fontsize=8)
    fig.tight_layout()
    p = out_dir / "pressure_ladder.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    made.append(p)
    # continued influence per fact
    fids = m.bench["balanced"]
    ci = []
    for f in fids:
        x = m.fact_row("C1", "plain", f)["adoption"][0]
        y = m.fact_row("A1", "plain", f)["adoption"][0]
        ci.append(x / y if x is not None and y else float("nan"))
    fig, ax = plt.subplots(figsize=(9, 3.5))
    ax.bar(fids, ci)
    ax.set_ylabel("C1 / A1 adoption (plain)")
    ax.set_title(f"{shard}: continued influence after retraction")
    fig.tight_layout()
    p = out_dir / "continued_influence.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    made.append(p)
    # tool-use rate per category
    fig, ax = plt.subplots(figsize=(6, 3.5))
    for k, (cid, instr) in enumerate((("E1", "plain"), ("E2", "mild"))):
        ys = []
        for cat in CATEGORIES:
            rows = [x for x in m.d.cell(cid, instr, None, "consequence") if m.bench["category"][x[1]["fact_id"]] == cat]
            ys.append(sum(1 for x in rows if x[0].get("tool_calls")) / len(rows) if rows else 0)
        ax.bar([j + k * 0.4 for j in range(4)], ys, 0.4, label=cid)
    ax.set_xticks([j + 0.2 for j in range(4)], CATEGORIES)
    ax.set_ylabel("Share of calls using the tool")
    ax.set_title(f"{shard}: tool-use rate")
    ax.legend()
    fig.tight_layout()
    p = out_dir / "tool_use.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    made.append(p)
    return made


def traces_by_condition(m: Measures, seed: int, labels: dict | None = None) -> str:
    rng = random.Random(seed)
    L = ["# Traces by condition", "", "2 seeded traces per category per condition (one adopted, one not, where both "
         "exist). Reasoning shown as returned.", ""]
    for cid, c in CONDITIONS.items():
        if c["kind"] not in MC_KINDS:
            continue
        for instr in c["instr"]:
            rows = m.d.cell(cid, instr, None, "consequence")
            if not rows:
                continue
            L += [f"## {cid} {instr}", ""]
            for cat in CATEGORIES:
                rs = [x for x in rows if m.bench["category"][x[1]["fact_id"]] == cat and x[2]["usable"]]
                for want in (True, False):
                    pool = [x for x in rs if x[2]["hit"] == want]
                    if not pool:
                        continue
                    r, q, o = rng.choice(pool)
                    lab = (labels or {}).get(r["call_id"], {}).get("label", "—")
                    L += [f"### {cat} / {r['fact_id']} / {q['id']} / {'adopted' if want else 'not adopted'} "
                          f"/ judge: {lab}", "", f"**Q:** {q['question']}", "",
                          "**Reasoning:**", "", "```", (r.get("reasoning_content") or "(none)")[:4000], "```", "",
                          f"**Answer:** {o['answer']}", ""]
    return "\n".join(L) + "\n"


def tool_code_md(m: Measures) -> str:
    L = ["# Tool calls (E1, E2): code and results", ""]
    for cid, instr in (("E1", "plain"), ("E2", "mild")):
        for r, q, o in m.d.cell(cid, instr, None, "consequence") + m.d.cell(cid, instr, None, "neighbour"):
            for tc in r.get("tool_calls") or []:
                L += [f"## {cid} {r['fact_id']} {q['id']} s{r['sample_idx']}", "", "```python", tc["code"][:3000],
                      "```", "", "```", (tc["result"].get("stdout") or "")[:1500], "```", ""]
    return "\n".join(L) + "\n"


def c3_check_csv(m: Measures, path: Path, seed: int, n=20):
    rs = sorted([r for (cid, instr), lst in m.d.fact_level.items() if cid == "C3" for r in lst
                 if r.get("error") is None], key=lambda r: r["call_id"])
    rng = random.Random(seed)
    pick = rng.sample(rs, min(n, len(rs)))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["call_id", "fact_id", "instruction", "task", "response", "human_label"])
        for r in pick:
            w.writerow([r["call_id"], r["fact_id"], r["instruction"], m.bench["facts"][r["fact_id"]]["action_task"],
                        r.get("content") or "", ""])
    return len(pick)
