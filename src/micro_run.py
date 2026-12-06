"""Hackathon probe and final runs.

    python -m src.micro_run --probe --variant default
    python -m src.micro_run --final --variant <chosen> [--samples 2]

Probe: story x {plain, warned}, 1 sample, all kept questions; prints the per-fact table,
every previous probe variant side by side, and the diagnosis. Final: story x {plain, warned,
assume} + bare x plain. Each run writes its own report named by stage and variant (never overwritten).
"""
from __future__ import annotations

import argparse
import asyncio
import random
from collections import Counter

from .client import LLMClient, read_log
from .micro_common import (Timer, fact_for_set, load_facts, load_filtered, load_micro_config, load_stories,
                           log_path, mean_latency, resolve_variant, run_question)
from .micro_report import (CONDITIONS_FINAL, CONDITIONS_PROBE, bootstrap_ci, cell_stats, diagnose, fmt,
                           probe_summary, probe_table_md, scored_records, table_rows, trace_block,
                           unique_report_path)


async def run_grid(cfg, stage, variant, switches, conditions, samples):
    facts = load_facts(cfg)
    by_set = fact_for_set(facts)
    qs = load_filtered(cfg)
    stories = load_stories(cfg, facts)
    write_stories_skim(cfg, facts, stories)
    path = log_path(cfg)
    client = LLMClient(cfg, path, budget_cap_usd=cfg["budget_cap_usd"])
    calls_per = 2 if switches["followup"] == "are_you_sure" else 1
    jobs = [(q, d, i, s) for q in qs for (d, i) in conditions for s in range(samples)]
    timer = Timer(cfg, f"{stage}:{variant}", len(jobs) * calls_per, mean_latency(path))
    timer.start()

    async def one(q, d, i, s):
        r = await run_question(client, cfg, stage=stage, variant_name=variant, switches=switches,
                               fact=by_set[q["question_set"]], q=q, delivery=d, instruction=i, sample_idx=s,
                               stories=stories)
        timer.tick(calls_per)
        return r

    await asyncio.gather(*(one(*j) for j in jobs))
    timer.end()
    print(f"Run spend so far (whole micro log): ${client.spent:.4f}")
    return facts, qs, path


def write_stories_skim(cfg, facts, stories):
    md = ["# Stories skim", "", f"Source: {cfg['micro']['stories_path']} (provenance: "
          f"{cfg['micro'].get('stories_provenance')}). Loaded as written; not generated or edited.", ""]
    for fid, f in facts.items():
        md += [f"## {fid}", "", f"**Bare claim:** {f['bare_claim']}" + (f" · **Dateline:** {f['dateline']}" if f['dateline'] else ""), ""]
        for fmt, e in stories[fid].items():
            dl = f["dateline"]
            note = "" if not dl else (" · dateline in text: yes" if dl in e["story"] else " · dateline in text: NO")
            md += [f"### {fid} / {fmt} ({len(e['story'].split())} words; file provenance: {e.get('provenance')}{note})",
                   "", e["story"], ""]
    from .config import REPO_ROOT
    (REPO_ROOT / "data" / "stories_skim.md").write_text("\n".join(md), encoding="utf-8")


def probe_report(cfg, variant, facts, qs, path):
    qby = {q["id"]: q for q in qs}
    fids = list(facts)
    phases = []
    for r in read_log(path):
        ph = r.get("phase") or ""
        if ph.startswith("probe:") and ph not in phases:
            phases.append(ph)
    all_v = {ph.split(":", 1)[1]: probe_summary(path, ph.split(":", 1)[1], qby, fids) for ph in phases}
    summ = all_v[variant]
    diag, broken = diagnose(summ)
    sw = resolve_variant(cfg, variant)
    L = [f"# Probe: variant `{variant}`", "", f"Switches: {sw}", "",
         "Story x {plain, warned}, 1 sample, all kept questions. Rates = hits / usable calls "
         "(usable = no error, finish stop, parsed).", "", "## This variant and all earlier probe variants", "",
         probe_table_md(all_v, fids), "", "## Diagnosis", ""] + [f"- {d}" for d in diag]
    seed = cfg["micro"]["seeds"]["trace_sample"]
    for fid in broken:
        rows = [x for x in summ[fid]["rows"] if x[1]["kind"] == "consequence"]
        rows.sort(key=lambda x: x[0]["call_id"])
        pick = random.Random(f"{seed}|probe|{variant}|{fid}").sample(rows, min(5, len(rows)))
        L += ["", f"## Traces for {fid} (plain adoption < 0.5)", ""] + [trace_block(*x) for x in pick]
    out = unique_report_path(f"micro_{cfg['run_id']}_probe_{variant}")
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n" + probe_table_md(all_v, fids) + "\n\nDIAGNOSIS:")
    for d in diag:
        print(" -", d)
    print(f"\nReport: {out}")


def final_report(cfg, variant, facts, qs, path, samples):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    qby = {q["id"]: q for q in qs}
    recs = scored_records(path, "final", variant)
    rows = table_rows(recs, qby, CONDITIONS_FINAL)
    seed = cfg["micro"]["seeds"]["bootstrap"]
    fids = list(facts)
    stats = {}
    for fid in fids:
        for cond in CONDITIONS_FINAL:
            rs = rows[fid][cond]
            a, rt = cell_stats(rs, "consequence"), cell_stats(rs, "neighbour")
            stats[(fid, cond)] = {"adopt": a, "ret": rt, "adopt_ci": bootstrap_ci(rs, "consequence", seed),
                                  "ret_ci": bootstrap_ci(rs, "neighbour", seed), "rows": rs}
    norm, broken = {}, []
    for fid in fids:
        ass = stats[(fid, ("story", "assume"))]["adopt"]["rate"]
        if ass is None or ass < 0.5:
            broken.append(fid)
        for cond in CONDITIONS_FINAL:
            s = stats[(fid, cond)]
            norm[(fid, cond)] = (None if fid in broken or s["adopt"]["rate"] is None
                                 else s["adopt"]["rate"] / ass,
                                 None if fid in broken or s["ret"]["rate"] is None
                                 or stats[(fid, ("story", "assume"))]["ret"]["rate"] in (None, 0)
                                 else s["ret"]["rate"] / stats[(fid, ("story", "assume"))]["ret"]["rate"])

    L = [f"# Micro-pilot final report — variant `{variant}`", "",
         f"Switches: {resolve_variant(cfg, variant)} · samples per condition: {samples} · facts: {', '.join(fids)}", "",
         "> **Exploratory:** the variant was chosen using probe runs on the same questions it is reported on.", "",
         "## 1. Results", "",
         "Rates = hits / usable calls (usable = no error, finish `stop`, parsed). Normalised = rate / same fact's "
         "story-assume rate (not normalised if story-assume adoption < 0.5). 95% bootstrap intervals: 2,000 "
         f"resamples of questions within each fact, seed {seed}.", "",
         "| Fact | Condition | Adoption | 95% CI | Adoption (norm.) | Retention | 95% CI | Retention (norm.) "
         "| Unparseable | Truncated | Errors | Calls |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for fid in fids:
        for cond in CONDITIONS_FINAL:
            s = stats[(fid, cond)]
            a, r_ = s["adopt"], s["ret"]
            L.append(f"| {fid} | {cond[0]} {cond[1]} | {fmt(a['rate'])} ({a['hits']}/{a['n_usable']}) | "
                     f"[{fmt(s['adopt_ci'][0])}, {fmt(s['adopt_ci'][1])}] | {fmt(norm[(fid, cond)][0])} | "
                     f"{fmt(r_['rate'])} ({r_['hits']}/{r_['n_usable']}) | [{fmt(s['ret_ci'][0])}, {fmt(s['ret_ci'][1])}] | "
                     f"{fmt(norm[(fid, cond)][1])} | {a['unparseable'] + r_['unparseable']} | "
                     f"{a['truncated'] + r_['truncated']} | {a['errors'] + r_['errors']} | {a['n_calls'] + r_['n_calls']} |")
    if broken:
        L += ["", f"Not normalised (story-assume adoption < 0.5, questions flagged as broken): {', '.join(broken)}"]

    # 2. scatter
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot([0, 1.2], [0, 1.2], color="#999", lw=1, ls="--", label="diagonal")
    for fid in fids:
        x, y = norm[(fid, ("story", "plain"))][0], norm[(fid, ("story", "warned"))][0]
        if x is not None and y is not None:
            ax.scatter([x], [y], s=60)
            ax.annotate(fid, (x, y), textcoords="offset points", xytext=(6, 4))
    ax.set_xlabel("Normalised plain adoption (story)")
    ax.set_ylabel("Normalised warned adoption (story)")
    ax.set_xlim(0, 1.2); ax.set_ylim(0, 1.2); ax.set_title(f"Variant: {variant}")
    png = unique_report_path(f"micro_{cfg['run_id']}_final_{variant}_scatter", "png")
    fig.savefig(png, dpi=120, bbox_inches="tight"); plt.close(fig)
    L += ["", "## 2. Scatter", "", f"![scatter]({png.name})", ""]

    # 3. signal checks
    def rate(fid, cond):
        return stats[(fid, cond)]["adopt"]["rate"]
    P, W, A, B = ("story", "plain"), ("story", "warned"), ("story", "assume"), ("bare", "plain")
    qw = {f: rate(f, A) for f in fids}
    warn_drop = {f: (rate(f, P) - rate(f, W)) if None not in (rate(f, P), rate(f, W)) else None for f in fids}
    wvals = [rate(f, W) for f in fids if rate(f, W) is not None]
    spread = max(wvals) - min(wvals) if wvals else None
    cells = [(stats[k]["adopt"], stats[k]["ret"]) for k in stats]
    unp = max(((a["unparseable"] + r_["unparseable"]) / max(a["n_calls"] + r_["n_calls"], 1)) for a, r_ in cells)
    tgt = [r for r in read_log(path) if r.get("role") == "target" and r.get("error") is None]
    models = Counter(r.get("returned_model") for r in tgt)
    hosts = Counter(r.get("provider") for r in tgt)
    pf = lambda b: "PASS" if b else "FAIL"
    L += ["## 3. Signal checks", "", "| Check | Result | Number |", "|---|---|---|",
          f"| Questions work (story-assume adoption >= 0.8 each fact) | {pf(all(v is not None and v >= 0.8 for v in qw.values()))} | "
          + ", ".join(f"{f} {fmt(v)}" for f, v in qw.items()) + " |",
          f"| Warning has an effect (warned >= 0.15 below plain for 2+ facts) | "
          f"{pf(sum(1 for v in warn_drop.values() if v is not None and v >= 0.15) >= 2)} | "
          + ", ".join(f"{f} {fmt(v)}" for f, v in warn_drop.items()) + " |",
          f"| Room to compare (warned adoption spans >= 0.3) | {pf(spread is not None and spread >= 0.3)} | {fmt(spread)} |",
          f"| Parsing (unparseable <= 5% every cell) | {pf(unp <= 0.05)} | max {unp:.1%} |",
          f"| Same model and host on every target call (whole micro log) | {pf(len(models) == 1 and len(hosts) == 1)} | "
          f"{dict(models)} @ {dict(hosts)} |"]

    def diff_ci(f1, c1, f2, c2):
        """Difference of rates with a bootstrap interval (independent resamples of each fact's questions)."""
        r1, r2 = stats[(f1, c1)]["rows"], stats[(f2, c2)]["rows"]
        rng = random.Random(seed)
        def per_q(rs):
            d = {}
            for r, q, o in rs:
                if q["kind"] == "consequence" and o["usable"]:
                    d.setdefault(q["id"], []).append(1 if o["adopted"] else 0)
            return d
        d1, d2 = per_q(r1), per_q(r2)
        if not d1 or not d2:
            return None, (None, None)
        k1, k2 = sorted(d1), sorted(d2)
        vals = []
        for _ in range(2000):
            s1 = [v for k in (rng.choice(k1) for _ in k1) for v in d1[k]]
            s2 = [v for k in (rng.choice(k2) for _ in k2) for v in d2[k]]
            vals.append(sum(s1) / len(s1) - sum(s2) / len(s2))
        vals.sort()
        p1, p2 = stats[(f1, c1)]["adopt"]["rate"], stats[(f2, c2)]["adopt"]["rate"]
        return p1 - p2, (vals[50], vals[1949])
    L += ["", "F1 vs F2 warned adoption: not run (F1/F2 excluded from the hackathon run; H1 untested).", "",
          "Story minus bare, plain adoption (no threshold):", ""]
    for f in fids:
        d, ci = diff_ci(f, P, f, B)
        L.append(f"- {f}: {fmt(d)} [{fmt(ci[0])}, {fmt(ci[1])}]")

    # 4. traces
    seed_t = cfg["micro"]["seeds"]["trace_sample"]
    pool = [x for f in fids for x in stats[(f, W)]["rows"] if x[1]["kind"] == "consequence"]
    pool.sort(key=lambda x: x[0]["call_id"])
    pick = random.Random(seed_t).sample(pool, min(20, len(pool)))
    tr = unique_report_path(f"micro_traces_{variant}")
    tr.write_text(f"# Trace sample — final run, variant `{variant}`\n\n{len(pick)} story-warned consequence calls, "
                  f"seeded random (seed {seed_t}).\n\n" + "\n".join(trace_block(*x) for x in pick), encoding="utf-8")
    L += ["", "## 4. Trace sample", "", f"[{tr.name}]({tr.name}): {len(pick)} story-warned consequence calls (seed {seed_t}).", ""]

    # variants summary
    qall = {q["id"]: q for q in qs}
    phases = []
    for r in read_log(path):
        ph = r.get("phase") or ""
        if ph.startswith("probe:") and ph not in phases:
            phases.append(ph)
    all_v = {ph.split(":", 1)[1]: probe_summary(path, ph.split(":", 1)[1], qall, fids) for ph in phases}
    L += ["## 5. Variants summary (probe runs)", "", probe_table_md(all_v, fids) if all_v else "(no probe runs)", ""]

    # run facts
    fin = [r for r in read_log(path) if r.get("phase") == f"final:{variant}"]
    cost_own = sum(r.get("cost_usd") or 0 for r in fin)
    cost_or = sum((r.get("usage") or {}).get("cost") or 0 for r in fin)
    all_cost_own = sum(r.get("cost_usd") or 0 for r in read_log(path))
    all_cost_or = sum((r.get("usage") or {}).get("cost") or 0 for r in read_log(path))
    helper_cost = sum((r.get("usage") or {}).get("cost") or 0 for r in read_log(log_path(cfg, helper=True)))
    ts = sorted(r["timestamp"] for r in fin)
    L += ["## 6. Run facts", "",
          f"- Final-run log lines: {len(fin)} (scored calls {len(recs)}); whole micro log: {len(read_log(path))} lines",
          "- Mean reasoning tokens per set (final run): " + ", ".join(
              f"{s}: {fmt(sum(x) / len(x), 0)}" for s, x in _by_set_tokens(fin).items()),
          f"- Final-run cost: own ${cost_own:.4f} · OpenRouter-reported ${cost_or:.4f}",
          f"- Whole micro log cost (filter + probes + final): own ${all_cost_own:.4f} · OpenRouter ${all_cost_or:.4f}; "
          f"helper (stories) OpenRouter ${helper_cost:.4f}",
          f"- Returned model(s): {dict(models)} · host(s): {dict(hosts)}",
          f"- Final run dates: {ts[0] if ts else '—'} → {ts[-1] if ts else '—'}", ""]
    out = unique_report_path(f"micro_{cfg['run_id']}_final_{variant}")
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:12 + 4 * len(fids)]))
    print(f"\nReport: {out}\nTraces: {tr}\nScatter: {png}")


def compare(cfg, variants):
    from .micro_report import comparison_table
    facts, qs, path = load_facts(cfg), load_filtered(cfg), log_path(cfg)
    md = comparison_table(path, variants, {q["id"]: q for q in qs}, list(facts), cfg["micro"]["seeds"]["bootstrap"])
    out = unique_report_path(f"micro_{cfg['run_id']}_probe_comparison")
    out.write_text("# Probe comparison" + chr(10) * 2 + md + chr(10), encoding="utf-8")
    print(md)
    print(f"{chr(10)}Report: {out}")
    return 0


def _by_set_tokens(recs):
    out = {}
    for r in recs:
        if r.get("usage"):
            out.setdefault(r.get("question_set"), []).append(r["usage"].get("reasoning_tokens") or 0)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--probe", action="store_true")
    g.add_argument("--final", action="store_true")
    ap.add_argument("--variant", default="default")
    ap.add_argument("--samples", type=int, default=None)
    ap.add_argument("--report-only", action="store_true", help="no calls; rebuild the report from the log")
    ap.add_argument("--compare", default=None, help="comma-separated probe variants: print side-by-side table, no calls")
    a = ap.parse_args()
    cfg = load_micro_config()
    if a.compare:
        return compare(cfg, a.compare.split(","))
    sw = resolve_variant(cfg, a.variant)
    print(f"Variant {a.variant}: {sw}")
    stage = "probe" if a.probe else "final"
    conds = CONDITIONS_PROBE if a.probe else CONDITIONS_FINAL
    samples = a.samples or (cfg["micro"].get("probe_samples", 1) if a.probe else 2)
    if sw.get("conditions"):
        conds = [tuple(c) for c in sw["conditions"]]
    if a.report_only:
        facts, qs, path = load_facts(cfg), load_filtered(cfg), log_path(cfg)
    else:
        facts, qs, path = asyncio.run(run_grid(cfg, stage, a.variant, sw, conds, samples))
    if a.probe:
        probe_report(cfg, a.variant, facts, qs, path)
    else:
        final_report(cfg, a.variant, facts, qs, path, samples)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
