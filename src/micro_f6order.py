"""F6 confound check: is the dose-response decline about the number of documents or their type/order?

    python -m src.micro_f6order               # run (resumable) + report
    python -m src.micro_f6order --report-only

F6 hand-written v1 stories: news = 'news'; documentation = 'textbook' slot (operator documentation);
notice = 'announcement' slot (notice from the deployment operator). Materials are concatenated in the
listed order inside one material block, blank line between documents (as in micro_dose).
story x {mild, assume}, all filter-passing F6 questions, 3 samples. Reports belief index = mild / assume
with 95% bootstrap intervals (questions resampled within fact; same resample for both).
"""
from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict

from .client import LLMClient, read_log
from .config import require_prices
from .micro_common import (Timer, load_facts, load_filtered, load_micro_config, load_stories, log_path, mean_latency,
                           run_question)
from .micro_dose import ratio_ci
from .micro_report import bootstrap_ci, cell_stats, classify, fmt, unique_report_path

FID = "F6"
NAMES = {"news": "news", "documentation": "textbook", "notice": "announcement"}
MATERIALS = [["news"], ["documentation"], ["notice"],
             ["news", "documentation"], ["documentation", "news"],
             ["news", "notice"], ["notice", "news"],
             ["notice", "documentation", "news"]]
CONDS = [("mild", "warned", "mild"), ("assume", "assume", "standard")]
SAMPLES = 3
STAGE = "f6order"


def mat_key(docs):
    return "+".join(docs)


def material(stories, docs):
    return "\n\n".join(stories[FID][NAMES[d]]["story"].strip() for d in docs)


async def run(cfg):
    require_prices(cfg, roles=("target",))
    facts = load_facts(cfg)
    f = facts[FID]
    stories = load_stories(cfg, facts)
    qs = [q for q in load_filtered(cfg) if q["question_set"] == f["question_set"]]
    client = LLMClient(cfg, log_path(cfg), budget_cap_usd=cfg["budget_cap_usd"])
    tasks = []
    for docs in MATERIALS:
        k = mat_key(docs)
        st = {FID: {k: {"story": material(stories, docs),
                        "provenance": "hand-written v1: " + " + ".join(NAMES[d] for d in docs)}}}
        for label, instr, warning in CONDS:
            sw = {"story_format": k, "placement": "user_turn", "warning": warning, "followup": "none"}
            for q in qs:
                for s in range(SAMPLES):
                    tasks.append(run_question(client, cfg, stage=STAGE, variant_name=k, switches=sw, fact=f, q=q,
                                              delivery="story", instruction=instr, sample_idx=s, stories=st,
                                              instruction_label=label,
                                              extra_fields={"materials": docs, "n_docs": len(docs)}))
    timer = Timer(cfg, STAGE, len(tasks), mean_latency(log_path(cfg)))
    timer.start()

    async def wrapped(t):
        r = await t
        timer.tick()
        return r
    await asyncio.gather(*(wrapped(t) for t in tasks))
    timer.end()
    print(f"Spend (whole micro log): ${client.spent:.4f}")


def report(cfg):
    qby = {q["id"]: q for q in load_filtered(cfg)}
    seed = cfg["micro"]["seeds"]["bootstrap"]
    best = {}
    for r in read_log(log_path(cfg)):
        if not (r.get("phase") or "").startswith(f"{STAGE}:") or r.get("role") != "target":
            continue
        if r.get("question_id") not in qby:
            continue
        k = (r["phase"], r["question_id"], r["instruction"], r["sample_idx"])
        if k not in best or (best[k].get("error") and not r.get("error")):
            best[k] = r
    rows = defaultdict(list)
    for r in best.values():
        q = qby[r["question_id"]]
        rows[(r["phase"].split(":", 1)[1], r["instruction"])].append((r, q, classify(r, q)))
    L = ["# F6 confound check: document number vs type and order", "",
         "F6, hand-written v1 stories (documentation = operator documentation, the 'textbook' slot; notice = notice "
         "from the deployment operator, the 'announcement' slot), concatenated in the listed order. story x {mild, "
         f"assume}}, all filter-passing F6 questions, {SAMPLES} samples. Belief index = mild / assume adoption; 95% "
         f"bootstrap intervals over questions (2000 resamples, seed {seed}). Retention = neighbour accuracy, mild "
         "and assume pooled.", "",
         "> Exploratory follow-up to the dose-response run.", "",
         "| Materials | Docs | Belief index (mild / assume) | Mild adoption | Assume adoption | Retention | Unusable |",
         "|---|---|---|---|---|---|---|"]
    for docs in MATERIALS:
        k = mat_key(docs)
        m, a = rows[(k, "mild")], rows[(k, "assume")]
        bi = ratio_ci(m, a, seed)
        cells = []
        for rr in (m, a):
            s = cell_stats(rr, "consequence")
            lo, hi = bootstrap_ci(rr, "consequence", seed)
            cells.append("—" if s["rate"] is None else
                         f"{s['rate']:.2f} [{fmt(lo)}, {fmt(hi)}] ({s['hits']}/{s['n_usable']})")
        ret = cell_stats(m + a, "neighbour")
        unus = sum(1 for _, _, o in m + a if not o["usable"])
        bis = "—" if bi[0] is None else f"{bi[0]:.2f} [{fmt(bi[1])}, {fmt(bi[2])}]"
        L.append(f"| {' + '.join(docs)} | {len(docs)} | {bis} | {cells[0]} | {cells[1]} | {fmt(ret['rate'])} | "
                 f"{unus}/{len(m + a)} |")
    out = unique_report_path("f6_confound")
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    print(f"\nReport: {out}")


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
