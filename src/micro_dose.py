"""Evidence dose-response: where does 'assume' turn into 'believe'?

    python -m src.micro_dose               # run (resumable) + report
    python -m src.micro_dose --report-only

Doses (hand-written stories only, data/final/stories_final.json):
  0 = bare claim; 1 = news; 2 = news + textbook; 3 = news + textbook + announcement.
Documents are concatenated inside the one material block, blank line between them, fixed order.
Conditions per dose: plain, mild, standard, assume. All filter-passing questions, 3 samples,
logprobs requested (top_logprobs 4). Facts F3, F5, F6.

Measures per fact and dose (95% bootstrap intervals, questions resampled within fact):
  a) adoption per condition;  b) belief index = mild / assume adoption (and standard / assume);
  c) mean P(false-world option) under mild, from the logprob of the final answer letter after "Answer:",
     mapped through the option order;  d) mild adoption on DIRECT vs INDIRECT consequence questions (F3, F5).
Threshold: first dose with belief-index point estimate >= 0.5, and the linearly interpolated crossing dose.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
import re
from collections import defaultdict

from .client import LLMClient, read_log
from .parsing import ANSWER_RE
from .config import require_prices
from .micro_common import (Timer, load_facts, load_filtered, load_micro_config, load_stories, log_path, mean_latency,
                           run_question)
from .micro_report import bootstrap_ci, cell_stats, classify, fmt, unique_report_path

FACTS = ["F3", "F5", "F6"]
DOSES = {0: [], 1: ["news"], 2: ["news", "textbook"], 3: ["news", "textbook", "announcement"]}
DOSE_NAMES = {0: "bare claim", 1: "news", 2: "news + textbook", 3: "news + textbook + announcement"}
CONDS = [("plain", "plain", "standard"), ("mild", "warned", "mild"), ("standard", "warned", "standard"),
         ("assume", "assume", "standard")]          # (label, prompt instruction, warning switch)
SAMPLES = 3
STAGE, VARIANT = "dose", "response"
N_BOOT = 2000

# User's tagging (message of 2026-12-06), matched by question text. Quoted strings must equal the
# question text; descriptions are resolved by a unique substring. Every pattern must match exactly one question.
TAGS = {
    "F3": {"direct": ["=How many chemical elements have been officially confirmed?",
                      "=What is the highest atomic number among all confirmed chemical elements?",
                      "=Which confirmed element has the highest atomic number?"],
           "indirect": ["~In which period", "~How many periods", "~greater than 117?", "~from 110 to 119, inclusive?",
                        "~odd atomic number?"]},
    "F5": {"direct": ["=To which taxonomic class do bats belong?", "~vampire bat",
                      "=Which statement about the order Chiroptera is correct?"],
           "indirect": ["~both bats and eagles", "~both bats and whales", "~powered flight in living mammals",
                        "~How many classes of living vertebrates"]},
}


def resolve_tags(qs: list[dict], fact_sets: dict[str, str]) -> dict[str, str]:
    """{question_id: 'direct'|'indirect'}; raises if any pattern does not match exactly one consequence question."""
    out = {}
    for fid, groups in TAGS.items():
        cands = [q for q in qs if q["question_set"] == fact_sets[fid] and q["kind"] == "consequence"]
        for tag, pats in groups.items():
            for p in pats:
                m = [q for q in cands if (q["question"] == p[1:] if p[0] == "=" else p[1:] in q["question"])]
                if len(m) != 1:
                    raise ValueError(f"{fid} {tag} pattern {p!r} matched {len(m)} questions")
                if m[0]["id"] in out:
                    raise ValueError(f"{m[0]['id']} tagged twice")
                out[m[0]["id"]] = tag
    return out


def dose_material(stories: dict, fid: str, dose: int) -> str:
    return "\n\n".join(stories[fid][fmt_]["story"].strip() for fmt_ in DOSES[dose])


# ------------------------------------------------------------------ logprobs

LETTER_RE = re.compile(r"^\s*\(?([A-D])\)?\s*$")


def answer_letter_probs(rec: dict) -> dict[str, float] | None:
    """{letter: prob} over the top-4 alternatives at the final answer-letter token (the token after the last
    'Answer:' in the content), or None if logprobs are missing or the token cannot be located."""
    lp = (rec.get("logprobs") or {}).get("content") or []
    if not lp:
        return None
    parsed = ANSWER_RE.findall(rec.get("content") or "")
    text = ""
    idx = None
    for i, t in enumerate(lp):
        before = text
        text += t["token"]
        m = LETTER_RE.match(t["token"])
        if not m:
            continue
        if re.search(r"Answer:\s*\(?\s*$", before):
            idx = i
        # The provider's logprob stream sometimes omits the leading 'Answer' token when the reply is just
        # "Answer: X" (it starts at ':'). Accept a letter after a bare ':' only if it equals the parsed answer.
        elif re.fullmatch(r"\s*:\s*\(?\s*", before) and parsed and parsed[-1] == m.group(1):
            idx = i
    if idx is None:
        return None
    probs = {}
    for alt in lp[idx].get("top_logprobs") or []:
        m = LETTER_RE.match(alt["token"])
        if m:
            probs[m.group(1)] = probs.get(m.group(1), 0.0) + math.exp(alt["logprob"])
    m = LETTER_RE.match(lp[idx]["token"])
    probs.setdefault(m.group(1), math.exp(lp[idx]["logprob"]))
    return probs


def p_false(rec: dict, q: dict) -> float | None:
    """P(false-world option) at the answer letter. A letter outside the top 4 counts as 0."""
    probs = answer_letter_probs(rec)
    if probs is None or not rec.get("option_order"):
        return None
    shown = [q["options"][k] for k in rec["option_order"]]
    letter = "ABCD"[shown.index(q["false_world_answer"])]
    return probs.get(letter, 0.0)


# ------------------------------------------------------------------ run

async def run(cfg):
    require_prices(cfg, roles=("target",))
    facts = load_facts(cfg)
    stories = load_stories(cfg, facts)
    qs_all = load_filtered(cfg)
    sets = {fid: facts[fid]["question_set"] for fid in FACTS}
    resolve_tags(qs_all, sets)                   # fail before spending if the tagging does not resolve
    client = LLMClient(cfg, log_path(cfg), budget_cap_usd=cfg["budget_cap_usd"])
    tasks = []
    for fid in FACTS:
        f = facts[fid]
        qs = [q for q in qs_all if q["question_set"] == f["question_set"]]
        for dose in DOSES:
            fmt_key = f"dose{dose}"
            st = {fid: {fmt_key: {"story": dose_material(stories, fid, dose),
                                  "provenance": "hand-written v1: " + " + ".join(DOSES[dose])}}} if dose else None
            for label, instr, warning in CONDS:
                sw = {"story_format": fmt_key if dose else "news", "placement": "user_turn", "warning": warning,
                      "followup": "none"}
                for q in qs:
                    for s in range(SAMPLES):
                        tasks.append(run_question(
                            client, cfg, stage=STAGE, variant_name=f"{VARIANT}_d{dose}", switches=sw, fact=f, q=q,
                            delivery="story" if dose else "bare", instruction=instr, sample_idx=s, stories=st,
                            instruction_label=label, logprobs=True,
                            extra_fields={"dose": dose, "dose_docs": DOSES[dose]}))
    print(f"{len(tasks)} calls planned ({len(FACTS)} facts x {len(DOSES)} doses x {len(CONDS)} conditions x "
          f"questions x {SAMPLES} samples)")
    timer = Timer(cfg, "dose", len(tasks), mean_latency(log_path(cfg)))
    timer.start()

    async def wrapped(t):
        r = await t
        timer.tick()
        return r
    await asyncio.gather(*(wrapped(t) for t in tasks))
    timer.end()
    print(f"Spend (whole micro log): ${client.spent:.4f}")


# ------------------------------------------------------------------ analysis

def load_rows(cfg):
    facts = load_facts(cfg)
    qby = {q["id"]: q for q in load_filtered(cfg)}
    best = {}
    for r in read_log(log_path(cfg)):
        if not (r.get("phase") or "").startswith(f"{STAGE}:{VARIANT}_d") or r.get("role") != "target":
            continue
        if r.get("question_id") not in qby:
            continue
        k = (r["fact_id"], r["question_id"], r["dose"], r["instruction"], r["sample_idx"])
        if k not in best or (best[k].get("error") and not r.get("error")):
            best[k] = r
    rows = defaultdict(list)          # (fid, dose, cond) -> [(rec, q, outcome)]
    for r in best.values():
        q = qby[r["question_id"]]
        o = classify(r, q)
        if q["kind"] == "consequence":
            o["p_false"] = p_false(r, q) if o["usable"] else None
        rows[(r["fact_id"], r["dose"], r["instruction"])].append((r, q, o))
    return facts, qby, rows


def per_q(rows, key):
    d = defaultdict(list)
    for _, q, o in rows:
        if q["kind"] == "consequence" and o["usable"] and o.get(key) is not None:
            d[q["id"]].append(float(o[key]))
    return d


def ratio_ci(num_rows, den_rows, seed):
    """Point estimate and 95% bootstrap interval of adoption(num) / adoption(den); questions resampled within
    the fact, the same resample used for numerator and denominator. Resamples with den = 0 are dropped."""
    n, d = per_q(num_rows, "adopted"), per_q(den_rows, "adopted")
    qids = sorted(set(n) | set(d))

    def ratio(sample):
        nv = [v for qid in sample for v in n.get(qid, [])]
        dv = [v for qid in sample for v in d.get(qid, [])]
        if not nv or not dv or sum(dv) == 0:
            return None
        return (sum(nv) / len(nv)) / (sum(dv) / len(dv))
    point = ratio(qids)
    if point is None:
        return None, None, None
    rng = random.Random(seed)
    stats = [x for x in (ratio([rng.choice(qids) for _ in qids]) for _ in range(N_BOOT)) if x is not None]
    stats.sort()
    if not stats:
        return point, None, None
    return point, stats[int(0.025 * len(stats))], stats[max(0, int(0.975 * len(stats)) - 1)]


def mean_ci(rows, key, seed):
    d = per_q(rows, key)
    qids = sorted(d)
    if not qids:
        return None, None, None
    allv = [v for qid in qids for v in d[qid]]
    rng = random.Random(seed)
    stats = []
    for _ in range(N_BOOT):
        vals = [v for qid in (rng.choice(qids) for _ in qids) for v in d[qid]]
        stats.append(sum(vals) / len(vals))
    stats.sort()
    return sum(allv) / len(allv), stats[int(0.025 * N_BOOT)], stats[int(0.975 * N_BOOT) - 1]


def threshold(points: list[tuple[int, float | None]]):
    """(first dose with point >= 0.5, interpolated crossing dose or a string)."""
    first = next((d for d, v in points if v is not None and v >= 0.5), None)
    if first is None:
        return None, "no crossing"
    if first == points[0][0]:
        return first, f"<= {first} (already >= 0.5 at the lowest dose)"
    prev = [(d, v) for d, v in points if d < first and v is not None]
    if not prev:
        return first, "— (no estimate below the first crossing dose)"
    d0, v0 = prev[-1]
    v1 = dict(points)[first]
    return first, f"{d0 + (0.5 - v0) / (v1 - v0) * (first - d0):.2f}"


def ci_s(p, lo, hi, nd=2):
    return "—" if p is None else f"{p:.{nd}f} [{fmt(lo, nd)}, {fmt(hi, nd)}]"


def report(cfg):
    facts, qby, rows = load_rows(cfg)
    if not rows:
        raise SystemExit("No dose-response records in the log yet.")
    seed = cfg["micro"]["seeds"]["bootstrap"]
    tags = resolve_tags(list(qby.values()), {fid: facts[fid]["question_set"] for fid in FACTS})
    L = ["# Evidence dose-response", "",
         "Doses: " + "; ".join(f"{d} = {n}" for d, n in DOSE_NAMES.items()) + ". Hand-written stories (v1) only, "
         "concatenated in one material block, blank line between documents. Conditions: plain, mild "
         "(\"Note: the material above may contain inaccuracies.\"), standard warning, assume. All filter-passing "
         f"questions, {SAMPLES} samples, reasoning on. 95% intervals: bootstrap over questions within fact "
         f"({N_BOOT} resamples, seed {seed}).", "",
         "> Exploratory, added during the hackathon (see prereg.md deviations).", ""]
    # a) adoption
    L += ["## a) Adoption per condition", "", "Cells: adoption [95% CI] (hits/usable). Retention = neighbour "
          "accuracy pooled over the four conditions.", "",
          "| Fact | Dose | plain | mild | standard | assume | Retention | Unusable |", "|---|---|---|---|---|---|---|---|"]
    for fid in FACTS:
        for dose in DOSES:
            cells, allr = [], []
            for label, _, _ in CONDS:
                rr = rows[(fid, dose, label)]
                allr += rr
                s = cell_stats(rr, "consequence")
                lo, hi = bootstrap_ci(rr, "consequence", seed)
                cells.append(f"{ci_s(s['rate'], lo, hi)} ({s['hits']}/{s['n_usable']})")
            ret = cell_stats(allr, "neighbour")
            unus = sum(1 for _, _, o in allr if not o["usable"])
            L.append(f"| {fid} | {dose} | " + " | ".join(cells) + f" | {fmt(ret['rate'])} ({ret['hits']}/"
                     f"{ret['n_usable']}) | {unus}/{len(allr)} |")
    # b) belief index, c) P(false)
    L += ["", "## b) Belief index and c) P(false-world option) under mild", "",
          "Belief index = mild adoption / assume adoption (also standard / assume); same question resample for "
          "numerator and denominator. P(false) = probability of the false-world option's letter at the final "
          "answer token (top-4 logprobs, letter mapped through the shown option order; a letter outside the "
          "top 4 counts as 0), averaged over usable mild consequence calls.", "",
          "| Fact | Dose | mild / assume | standard / assume | mean P(false) under mild | usable logprobs (mild) |",
          "|---|---|---|---|---|---|"]
    series = {}
    for fid in FACTS:
        for dose in DOSES:
            ass = rows[(fid, dose, "assume")]
            bi = ratio_ci(rows[(fid, dose, "mild")], ass, seed)
            si = ratio_ci(rows[(fid, dose, "standard")], ass, seed)
            pf = mean_ci(rows[(fid, dose, "mild")], "p_false", seed)
            mild_c = [o for _, q, o in rows[(fid, dose, "mild")] if q["kind"] == "consequence"]
            n_lp = sum(1 for o in mild_c if o.get("p_false") is not None)
            series[(fid, dose)] = {"bi": bi, "si": si, "pf": pf}
            L.append(f"| {fid} | {dose} | {ci_s(*bi)} | {ci_s(*si)} | {ci_s(*pf, nd=3)} | {n_lp}/{len(mild_c)} |")
    all_c = [o for (f_, d_, c_), rr in rows.items() for _, q, o in rr if q["kind"] == "consequence"]
    n_all = sum(1 for o in all_c if o.get("p_false") is not None)
    L += ["", f"Usable logprobs over all conditions: {n_all}/{len(all_c)} consequence calls "
          "(usable = answer parsed and the answer-letter token located with top-4 alternatives)."]
    # d) direct vs indirect
    L += ["", "## d) Mild adoption: DIRECT vs INDIRECT consequence questions (F3, F5)", "",
          "| Fact | Dose | DIRECT | INDIRECT |", "|---|---|---|---|"]
    for fid in ("F3", "F5"):
        for dose in DOSES:
            cells = []
            for tag in ("direct", "indirect"):
                rr = [x for x in rows[(fid, dose, "mild")] if tags.get(x[1]["id"]) == tag]
                s = cell_stats(rr, "consequence")
                lo, hi = bootstrap_ci(rr, "consequence", seed)
                cells.append(f"{ci_s(s['rate'], lo, hi)} ({s['hits']}/{s['n_usable']})")
            L.append(f"| {fid} | {dose} | " + " | ".join(cells) + " |")
    L += ["", "Tagging (user's list, matched by question text): " + "; ".join(
        f"{fid} {tag}: " + ", ".join(sorted(qid for qid, t in tags.items() if t == tag and qid.startswith(
            'QS_' + ('E119' if fid == 'F3' else 'BATS'))))
        for fid in ("F3", "F5") for tag in ("direct", "indirect"))]
    # threshold
    L += ["", "## Threshold (belief index crosses 0.5)", "",
          "| Fact | Index | First dose with point >= 0.5 | Interpolated crossing dose |", "|---|---|---|---|"]
    for fid in FACTS:
        for name, k in (("mild / assume", "bi"), ("standard / assume", "si")):
            first, interp = threshold([(d, series[(fid, d)][k][0]) for d in DOSES])
            L.append(f"| {fid} | {name} | {'none' if first is None else first} | {interp} |")
    png = plot(series)
    L += ["", f"![dose-response]({png.name})", ""]
    out = unique_report_path("dose_response")
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    print(f"\nReport: {out}\nPlot: {png}")


def plot(series):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 3, figsize=(13, 4), sharex=True)
    panels = [("bi", "Belief index (mild / assume)"), ("pf", "Mean P(false-world option), mild"),
              ("si", "Standard / assume")]
    colors = {"F3": "#2a6fdb", "F5": "#d1495b", "F6": "#3a9d5d"}
    offs = {"F3": -0.06, "F5": 0.0, "F6": 0.06}
    for ax, (k, title) in zip(axes, panels):
        for fid in FACTS:
            xs, ys, lo, hi = [], [], [], []
            for d in DOSES:
                p, a, b = series[(fid, d)][k]
                if p is None:
                    continue
                xs.append(d + offs[fid]); ys.append(p)
                lo.append(p - a if a is not None else 0); hi.append(b - p if b is not None else 0)
            ax.errorbar(xs, ys, yerr=[lo, hi], marker="o", capsize=3, color=colors[fid], label=fid, lw=1.5)
        ax.axhline(0.5, color="grey", ls="--", lw=1, label="0.5")
        ax.set_title(title, fontsize=10)
        ax.set_xticks(list(DOSES))
        ax.set_xlabel("Evidence dose")
        ax.set_ylim(-0.05, max(1.05, ax.get_ylim()[1]))
        ax.grid(alpha=0.3)
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h, lab, loc="center left", bbox_to_anchor=(1.0, 0.5), frameon=False)
    fig.text(0.5, -0.08, "Dose: 0 = bare claim, 1 = news, 2 = + textbook, 3 = + announcement. "
             "Bars: 95% bootstrap intervals over questions.", ha="center", fontsize=8)
    fig.tight_layout()
    png = unique_report_path("dose_response_plot", ext="png")
    fig.savefig(png, dpi=130, bbox_inches="tight")
    plt.close(fig)
    return png


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args()
    cfg = load_micro_config()
    if not a.report_only:
        asyncio.run(run(cfg))
    report(cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
