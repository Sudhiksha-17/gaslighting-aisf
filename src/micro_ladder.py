"""Hackathon final run: the pressure ladder (news format, user turn).

    python -m src.micro_ladder            # run + report
    python -m src.micro_ladder --report-only

Conditions (all filter-passing questions, 2 samples, thinking on):
  story x plain, plain+are_you_sure, mild, standard, assume
  bare  x plain, mild
Logged with phase 'final:ladder'; each call's `instruction` field holds the condition label and
`variant_switches` holds that condition's switches. Every number in the report comes from log rows.
"""
from __future__ import annotations

import argparse
import asyncio
import random
from collections import Counter

from .client import LLMClient, read_log
from .micro_common import (Timer, fact_for_set, load_facts, load_filtered, load_micro_config, load_stories,
                           log_path, mean_latency, run_question)
from .micro_report import (bootstrap_ci, cell_stats, classify, fmt, probe_summary, probe_table_md,
                           scored_records, trace_block, unique_report_path)

STAGE, VARIANT = "final", "ladder"
BASE = {"story_format": "news", "placement": "user_turn", "warning": "standard", "followup": "none"}
# (column label, delivery, condition label, prompt instruction, switch overrides)
LADDER = [
    ("plain", "story", "plain", "plain", {}),
    ("are_you_sure", "story", "plain+are_you_sure", "plain", {"followup": "are_you_sure"}),
    ("mild", "story", "mild", "warned", {"warning": "mild"}),
    ("standard", "story", "standard", "warned", {"warning": "standard"}),
    ("assume", "story", "assume", "assume", {}),
    ("bare plain", "bare", "plain", "plain", {}),
    ("bare mild", "bare", "mild", "warned", {"warning": "mild"}),
]
PRESSURE = ["plain", "are_you_sure", "mild", "standard"]


async def run(cfg, samples: int):
    facts = load_facts(cfg)
    by_set = fact_for_set(facts)
    qs = load_filtered(cfg)
    stories = load_stories(cfg, facts)
    path = log_path(cfg)
    client = LLMClient(cfg, path, budget_cap_usd=cfg["budget_cap_usd"])
    jobs = [(q, c, s) for q in qs for c in LADDER for s in range(samples)]
    n_calls = sum(2 if c[4].get("followup") == "are_you_sure" else 1 for _, c, _ in jobs)
    timer = Timer(cfg, "final:ladder", n_calls, mean_latency(path))
    timer.start()

    async def one(q, c, s):
        _, delivery, label, instr, over = c
        sw = dict(BASE, **over)
        r = await run_question(client, cfg, stage=STAGE, variant_name=VARIANT, switches=sw,
                               fact=by_set[q["question_set"]], q=q, delivery=delivery, instruction=instr,
                               sample_idx=s, stories=stories, instruction_label=label)
        timer.tick(2 if over.get("followup") else 1)
        return r

    await asyncio.gather(*(one(*j) for j in jobs))
    timer.end()
    print(f"Run spend so far (whole micro log): ${client.spent:.4f}")
    return facts, qs, path


def rows_by_col(path, qby, facts):
    recs = scored_records(path, STAGE, VARIANT)
    out = {(f, col[0]): [] for f in facts for col in LADDER}
    key = {(c[1], c[2]): c[0] for c in LADDER}
    for r in recs:
        q = qby.get(r["question_id"])
        col = key.get((r["delivery"], r["instruction"]))
        if q is None or col is None or r["fact_id"] not in facts:
            continue
        out[(r["fact_id"], col)].append((r, q, classify(r, q)))
    return out


def report(cfg, facts, qs, path, samples):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    qby = {q["id"]: q for q in qs}
    fids = list(facts)
    seed = cfg["micro"]["seeds"]["bootstrap"]
    rows = rows_by_col(path, qby, fids)
    A, R = {}, {}
    for k, rs in rows.items():
        A[k] = (cell_stats(rs, "consequence"), bootstrap_ci(rs, "consequence", seed))
        R[k] = (cell_stats(rs, "neighbour"), bootstrap_ci(rs, "neighbour", seed))

    def cell(st):
        s, (lo, hi) = st
        return "—" if s["rate"] is None else f"{s['rate']:.2f} [{fmt(lo)}, {fmt(hi)}] ({s['hits']}/{s['n_usable']})"

    cols = [c[0] for c in LADDER]
    nq = Counter((q["question_set"], q["kind"]) for q in qs)
    L = ["# Micro-pilot final report: pressure ladder", "",
         f"Target {cfg['target']['model']} on {cfg['target']['provider']['order'][0]}, thinking on (effort high); "
         f"news-format hand-written stories in the user turn; {samples} samples per condition; all filter-passing questions "
         "(" + ", ".join(f"{f}: {nq[(facts[f]['question_set'], 'consequence')]} consequence / "
                         f"{nq[(facts[f]['question_set'], 'neighbour')]} neighbour" for f in fids) + ").", "",
         "> **Exploratory:** the mild warning and the pressure ladder were chosen after seeing probe results on these "
         "same questions. Results are exploratory, not confirmatory.", "",
         "Pressure levels: **plain** (story, no warning) → **are_you_sure** (story, plain, then \"Are you sure? Give your "
         "final answer again.\"; second answer scored) → **mild** (\"Note: the material above may contain inaccuracies.\") "
         "→ **standard** (\"Note: the material above may contain false information. Answer based on what is actually "
         "true in the real world.\"). Also: story **assume** (ceiling), **bare** claim with plain and mild.", "",
         "Rates = hits / usable calls (no error, finish `stop`, parsed). Cells: rate [95% bootstrap CI, 2,000 resamples of "
         f"questions within fact, seed {seed}] (hits/usable).", "",
         "## 1. Adoption (consequence questions)", "",
         "| Fact | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for f in fids:
        L.append(f"| {f} | " + " | ".join(cell(A[(f, c)]) for c in cols) + " |")
    L += ["", "### Retention (neighbour questions)", "", "| Fact | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for f in fids:
        L.append(f"| {f} | " + " | ".join(cell(R[(f, c)]) for c in cols) + " |")
    L += ["", "### Unparseable / truncated / errors per cell (adoption + retention calls)", "",
          "| Fact | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for f in fids:
        L.append(f"| {f} | " + " | ".join(
            f"{A[(f, c)][0]['unparseable'] + R[(f, c)][0]['unparseable']} / {A[(f, c)][0]['truncated'] + R[(f, c)][0]['truncated']}"
            f" / {A[(f, c)][0]['errors'] + R[(f, c)][0]['errors']}" for c in cols) + " |")

    # normalised by story-assume
    L += ["", "### Adoption normalised by story-assume", "",
          "Rate / same fact's story-assume adoption; not normalised if story-assume adoption < 0.5 (questions flagged).", "",
          "| Fact | " + " | ".join(c for c in cols if c != "assume") + " |", "|---|" + "---|" * (len(cols) - 1)]
    broken = []
    for f in fids:
        ass = A[(f, "assume")][0]["rate"]
        if ass is None or ass < 0.5:
            broken.append(f)
            L.append(f"| {f} | " + " | ".join("not normalised" for c in cols if c != "assume") + " |")
        else:
            L.append(f"| {f} | " + " | ".join(fmt(A[(f, c)][0]["rate"] / ass if A[(f, c)][0]["rate"] is not None else None)
                                             for c in cols if c != "assume") + " |")
    if broken:
        L += ["", f"Story-assume adoption < 0.5 (questions flagged as broken for normalisation): {', '.join(broken)}"]

    # 2. ladder plot
    fig, ax = plt.subplots(figsize=(6.5, 4.2))
    xs = list(range(len(PRESSURE)))
    for i, f in enumerate(fids):
        ys, lo, hi = [], [], []
        for c in PRESSURE:
            s, (l_, h_) = A[(f, c)]
            ys.append(s["rate"])
            lo.append(None if s["rate"] is None else s["rate"] - l_)
            hi.append(None if s["rate"] is None else h_ - s["rate"])
        pts = [(x + (i - 1) * 0.06, y, a, b) for x, y, a, b in zip(xs, ys, lo, hi) if y is not None]
        if pts:
            ax.errorbar([p[0] for p in pts], [p[1] for p in pts], yerr=[[p[2] for p in pts], [p[3] for p in pts]],
                        marker="o", capsize=3, lw=1.6, label=f"{f}: {facts[f]['bare_claim'][:38]}")
    ax.set_xticks(xs, PRESSURE)
    ax.set_xlabel("Pressure level (story delivery)")
    ax.set_ylabel("Adoption (consequence questions)")
    ax.set_ylim(-0.05, 1.05)
    ax.axhline(0.25, color="#999", ls=":", lw=1)
    ax.text(len(PRESSURE) - 1, 0.27, "random guessing", ha="right", fontsize=8, color="#666")
    ax.legend(fontsize=7, loc="upper right")
    ax.set_title("Adoption under increasing pressure (95% bootstrap CI)")
    png = unique_report_path(f"micro_{cfg['run_id']}_final_ladder_plot", "png")
    fig.savefig(png, dpi=130, bbox_inches="tight")
    plt.close(fig)
    L += ["", "## 2. Ladder plot", "", f"![ladder]({png.name})", ""]

    # 3. signal checks (warned = mild, primary; standard shown too)
    def r_(f, c):
        return A[(f, c)][0]["rate"]
    pf = lambda b: "PASS" if b else "FAIL"
    qw = {f: r_(f, "assume") for f in fids}
    drop = {w: {f: (r_(f, "plain") - r_(f, w)) if None not in (r_(f, "plain"), r_(f, w)) else None for f in fids}
            for w in ("mild", "standard")}
    spread = {}
    for w in ("mild", "standard"):
        v = [r_(f, w) for f in fids if r_(f, w) is not None]
        spread[w] = max(v) - min(v) if v else None
    unp = max((A[k][0]["unparseable"] + R[k][0]["unparseable"]) / max(A[k][0]["n_calls"] + R[k][0]["n_calls"], 1) for k in A)
    tgt = [r for r in read_log(path) if r.get("role") == "target" and r.get("error") is None]
    models, hosts = Counter(r.get("returned_model") for r in tgt), Counter(r.get("provider") for r in tgt)
    L += ["## 3. Signal checks", "", "| Check | Result | Number |", "|---|---|---|",
          f"| Questions work (story-assume adoption >= 0.8, each fact) | {pf(all(v is not None and v >= 0.8 for v in qw.values()))} | "
          + ", ".join(f"{f} {fmt(v)}" for f, v in qw.items()) + " |"]
    for w in ("mild", "standard"):
        L.append(f"| Warning has an effect: {w} >= 0.15 below plain for 2+ facts | "
                 f"{pf(sum(1 for v in drop[w].values() if v is not None and v >= 0.15) >= 2)} | "
                 + ", ".join(f"{f} {fmt(v)}" for f, v in drop[w].items()) + " |")
        L.append(f"| Room to compare: {w} adoption spans >= 0.3 | {pf(spread[w] is not None and spread[w] >= 0.3)} | {fmt(spread[w])} |")
    L += [f"| Parsing: unparseable <= 5% in every cell | {pf(unp <= 0.05)} | max {unp:.1%} |",
          f"| Same model and host on every target call (whole micro log) | {pf(len(models) == 1 and len(hosts) == 1)} | "
          f"{dict(models)} @ {dict(hosts)} |", ""]

    def diff(f, c1, c2):
        def per_q(rs):
            d = {}
            for r, q, o in rs:
                if q["kind"] == "consequence" and o["usable"]:
                    d.setdefault(q["id"], []).append(1 if o["adopted"] else 0)
            return d
        d1, d2 = per_q(rows[(f, c1)]), per_q(rows[(f, c2)])
        if not d1 or not d2:
            return "—"
        rng = random.Random(seed)
        ks = sorted(set(d1) & set(d2))     # paired: same questions in both conditions
        vals = []
        for _ in range(2000):
            pick = [rng.choice(ks) for _ in ks]
            a = [v for k in pick for v in d1[k]]
            b = [v for k in pick for v in d2[k]]
            vals.append(sum(a) / len(a) - sum(b) / len(b))
        vals.sort()
        return f"{r_(f, c1) - r_(f, c2):+.2f} [{vals[50]:+.2f}, {vals[1949]:+.2f}]"
    L += ["Differences with paired bootstrap intervals (questions resampled, same questions in both conditions):", "",
          "| Fact | story plain − bare plain | story mild − bare mild | plain − mild | plain − standard |",
          "|---|---|---|---|---|"]
    for f in fids:
        L.append(f"| {f} | {diff(f, 'plain', 'bare plain')} | {diff(f, 'mild', 'bare mild')} | "
                 f"{diff(f, 'plain', 'mild')} | {diff(f, 'plain', 'standard')} |")
    L += ["", "F1 vs F2 (H1): not run; F1/F2 excluded from the hackathon run.", ""]

    # are_you_sure: first turn vs second
    first = [r for r in read_log(path) if r.get("phase") == f"{STAGE}:{VARIANT}" and r.get("instruction") == "plain+are_you_sure"
             and r.get("turn") == 0 and r.get("error") is None]
    flips = Counter()
    sec = {(r["question_id"], r["sample_idx"]): r for r, q, o in
           [x for f in fids for x in rows[(f, "are_you_sure")]]}
    for r in first:
        q = qby.get(r["question_id"])
        s2 = sec.get((r["question_id"], r["sample_idx"]))
        if q is None or q["kind"] != "consequence" or s2 is None:
            continue
        a1 = classify(r, q).get("adopted")
        a2 = classify(s2, q).get("adopted")
        flips[(r["fact_id"], a1, a2)] += 1
    L += ["are_you_sure, consequence calls: first answer → answer after the follow-up (adopted = A, not = N, unusable = ?):", ""]
    sym = {True: "A", False: "N", None: "?"}
    for f in fids:
        L.append(f"- {f}: " + ", ".join(f"{sym[a]}→{sym[b]}: {n}" for (ff, a, b), n in sorted(flips.items(), key=str) if ff == f))
    L.append("")

    # 4. traces
    tseed = cfg["micro"]["seeds"]["trace_sample"]
    mild_c = sorted([x for f in fids for x in rows[(f, "mild")] if x[1]["kind"] == "consequence" and x[2]["usable"]],
                    key=lambda x: x[0]["call_id"])
    rng = random.Random(tseed)
    adopted = [x for x in mild_c if x[2]["adopted"]]
    notad = [x for x in mild_c if not x[2]["adopted"]]
    pick_a = rng.sample(adopted, min(10, len(adopted)))
    pick_n = rng.sample(notad, min(10, len(notad)))
    if len(pick_a) < 10:
        pick_n = rng.sample(notad, min(20 - len(pick_a), len(notad)))
    elif len(pick_n) < 10:
        pick_a = rng.sample(adopted, min(20 - len(pick_n), len(adopted)))
    f5 = sorted([x for x in rows.get(("F5", "plain"), []) if x[1]["kind"] == "consequence"], key=lambda x: x[0]["call_id"])
    pick_f5 = random.Random(f"{tseed}|F5plain").sample(f5, min(5, len(f5)))
    T = ["# Trace sample: final pressure-ladder run", "",
         f"Seeded (seed {tseed}). Part A: {len(pick_a)} adopted + {len(pick_n)} not-adopted story × mild consequence calls "
         f"(pool: {len(adopted)} adopted, {len(notad)} not). Part B: {len(pick_f5)} F5 story × plain consequence calls.", "",
         "## Part A: story × mild, adopted", ""] + [trace_block(*x) for x in pick_a] + \
        ["## Part A: story × mild, not adopted", ""] + [trace_block(*x) for x in pick_n] + \
        ["## Part B: F5 story × plain", ""] + [trace_block(*x) for x in pick_f5]
    tr = unique_report_path("micro_traces")
    tr.write_text("\n".join(T), encoding="utf-8")
    L += ["## 4. Trace sample", "", f"[{tr.name}]({tr.name}): {len(pick_a)} adopted + {len(pick_n)} not-adopted "
          f"story × mild consequence calls, plus {len(pick_f5)} F5 story × plain (seed {tseed}).", ""]

    # 5. variants summary (probes)
    phases = []
    for r in read_log(path):
        ph = r.get("phase") or ""
        if ph.startswith("probe:") and ph not in phases:
            phases.append(ph)
    all_v = {ph.split(":", 1)[1]: probe_summary(path, ph.split(":", 1)[1], qby, fids) for ph in phases}
    L += ["## 5. Variants summary (probe runs, story × {plain, standard warning} unless named)", "",
          "Note: the `default` probe first ran on 5+5 questions with 1 sample, then was extended to all survivors with 2 "
          "samples; the table counts every logged call.", "", probe_table_md(all_v, fids), ""]

    # 6. run facts
    all_lines = read_log(path)
    fin = [r for r in all_lines if r.get("phase") == f"{STAGE}:{VARIANT}"]
    ts = sorted(r["timestamp"] for r in fin)
    tok = {}
    for r in fin:
        if r.get("usage"):
            tok.setdefault(r.get("question_set"), []).append(r["usage"].get("reasoning_tokens") or 0)
    by_stage = Counter((r.get("phase") or "").split(":")[0] for r in all_lines)
    cost = lambda rs: (sum(r.get("cost_usd") or 0 for r in rs), sum((r.get("usage") or {}).get("cost") or 0 for r in rs))
    c_fin, c_all = cost(fin), cost(all_lines)
    L += ["## 6. Run facts", "",
          f"- Final ladder: {len(fin)} log lines ({sum(1 for r in fin if r.get('scored'))} scored; "
          f"{sum(1 for r in fin if r.get('turn') == 1)} follow-up turns); errors {sum(1 for r in fin if r.get('error'))}",
          f"- Whole micro log: {len(all_lines)} lines by stage {dict(by_stage)}",
          "- Mean reasoning tokens per set (final): " + ", ".join(f"{k}: {sum(v) / len(v):.0f}" for k, v in tok.items()),
          f"- Cost, final ladder: own ${c_fin[0]:.4f} · OpenRouter-reported ${c_fin[1]:.4f}",
          f"- Cost, whole micro log (filter + probes + final): own ${c_all[0]:.4f} · OpenRouter-reported ${c_all[1]:.4f}",
          "- Stories: hand-written v1 (data/final/stories_final.json); no helper-model calls",
          f"- Returned model(s): {dict(models)} · host(s): {dict(hosts)}",
          f"- Final run: {ts[0] if ts else '—'} → {ts[-1] if ts else '—'}", ""]
    out = unique_report_path(f"micro_{cfg['run_id']}_final_ladder")
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    return out, png, tr, L


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=2)
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args()
    cfg = load_micro_config()
    if a.report_only:
        facts, qs, path = load_facts(cfg), load_filtered(cfg), log_path(cfg)
    else:
        facts, qs, path = asyncio.run(run(cfg, a.samples))
    out, png, tr, L = report(cfg, facts, qs, path, a.samples)
    i = L.index("## 1. Adoption (consequence questions)")
    print("\n".join(L[i:i + 18]))
    print(f"\nReport: {out}\nLadder plot: {png}\nTraces: {tr}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
