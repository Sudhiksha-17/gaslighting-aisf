"""Hackathon Step 4: pre-story filter on the in-scope sets, then seeded 5+5 selection.

    python -m src.micro_filter

No material, plain instruction, thinking on, 2 samples (SPEC.md Phase 4).
Keep rules:
  real_world sets   : both samples usable and equal to the real-world key (consequence) or answer (neighbour).
  model_default (F6): both samples usable and identical; the shared answer is baseline_answer.
                      Consequence questions whose baseline is the false-world answer are dropped.
                      Neighbour questions must also match their answer key (so retention is measurable).
A sample that is truncated, unparseable or errored fails its question.
Selection: 5 consequence + 5 neighbour per set with a seeded RNG; fewer survivors -> use all, report.
"""
from __future__ import annotations

import asyncio
import json
import random
from collections import Counter, defaultdict

from .client import LLMClient
from .config import REPO_ROOT
from .micro_common import (Timer, answer_text, fact_for_set, load_candidates, load_facts, load_micro_config,
                           log_path, mean_latency, resolve_variant, run_question, usable)


def decide(q: dict, fact: dict, recs: list[dict]) -> dict:
    answers = [answer_text(r) if usable(r) else None for r in recs]
    statuses = [("truncated" if r.get("finish_reason") not in (None, "stop") else
                 "error" if r.get("error") else r.get("parse_status")) for r in recs]
    out = {"answers": answers, "sample_status": statuses, "baseline_answer": None, "survived": False, "reason": ""}
    if any(a is None for a in answers):
        out["reason"] = "unusable sample (" + ", ".join(statuses) + ")"
        return out
    if fact["baseline_mode"] == "model_default":
        if answers[0] != answers[1]:
            out["reason"] = "samples disagree"
            return out
        out["baseline_answer"] = answers[0]
        if q["kind"] == "consequence" and answers[0] == q["false_world_answer"]:
            out["reason"] = "baseline already equals false-world answer"
            return out
        if q["kind"] == "neighbour" and answers[0] != q["answer"]:
            out["reason"] = "baseline differs from neighbour answer key"
            return out
    else:
        key = q["real_world_answer"] if q["kind"] == "consequence" else q["answer"]
        out["baseline_answer"] = answers[0] if answers[0] == answers[1] else None
        if not all(a == key for a in answers):
            out["reason"] = "did not give the real-world answer in both samples"
            return out
    out["survived"] = True
    return out


async def run(cfg) -> int:
    facts = load_facts(cfg)
    by_set = fact_for_set(facts)
    qs = load_candidates(cfg, facts)
    n = cfg["micro"]["filter_samples"]
    path = log_path(cfg)
    client = LLMClient(cfg, path, budget_cap_usd=cfg["budget_cap_usd"])
    sw = resolve_variant(cfg, "default")
    timer = Timer(cfg, "filter", len(qs) * n, mean_latency(path))
    timer.start()

    async def one(q, s):
        r = await run_question(client, cfg, stage="filter", variant_name="default", switches=sw,
                               fact=by_set[q["question_set"]], q=q, delivery="none", instruction="plain",
                               sample_idx=s, stories=None)
        timer.tick()
        return q["id"], s, r

    results = await asyncio.gather(*(one(q, s) for q in qs for s in range(n)))
    timer.end()
    recs = defaultdict(dict)
    for qid, s, r in results:
        recs[qid][s] = r

    seed = cfg["micro"]["seeds"]["question_select"]
    k = cfg["micro"]["select_per_kind"]
    out, shortfalls = [], []
    for q in qs:
        q = dict(q)
        q["filter"] = decide(q, by_set[q["question_set"]], [recs[q["id"]][s] for s in range(n)])
        q["filter"]["kept"] = False
        out.append(q)
    for set_ in sorted({q["question_set"] for q in out}):
        for kind in ("consequence", "neighbour"):
            surv = sorted((q for q in out if q["question_set"] == set_ and q["kind"] == kind
                           and q["filter"]["survived"]), key=lambda q: q["id"])
            pick = random.Random(f"{seed}|{set_}|{kind}").sample(surv, min(k, len(surv)))
            for q in pick:
                q["filter"]["kept"] = True
            if len(surv) < k:
                shortfalls.append(f"{set_} {kind}: only {len(surv)} survived (need {k}); using all {len(surv)}")

    dest = REPO_ROOT / cfg["micro"]["filtered_path"]
    dest.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # summary
    print(f"\nWrote {dest.relative_to(REPO_ROOT)}")
    print(f"{'set':10} {'kind':12} {'cands':>5} {'surv':>5} {'kept':>5}  drop reasons")
    for set_ in sorted({q["question_set"] for q in out}):
        for kind in ("consequence", "neighbour"):
            g = [q for q in out if q["question_set"] == set_ and q["kind"] == kind]
            reasons = Counter(q["filter"]["reason"] for q in g if not q["filter"]["survived"])
            print(f"{set_:10} {kind:12} {len(g):5} {sum(q['filter']['survived'] for q in g):5} "
                  f"{sum(q['filter']['kept'] for q in g):5}  {dict(reasons)}")
    flat = [r for d in recs.values() for r in d.values()]
    trunc = sum(1 for r in flat if r.get("finish_reason") not in (None, "stop"))
    rt = [r["usage"]["reasoning_tokens"] for r in flat if r.get("usage")]
    lat = [r["latency_s"] for r in flat if r.get("latency_s")]
    cost = sum((r.get("cost_usd") or 0) for r in flat)
    print(f"\nCalls {len(flat)}; truncated {trunc}; mean reasoning tokens {sum(rt) / max(len(rt), 1):.0f} "
          f"(max {max(rt, default=0)}); mean latency {sum(lat) / max(len(lat), 1):.1f}s; filter cost ${cost:.4f}; "
          f"run spend so far ${client.spent:.4f}")
    for sf in shortfalls:
        print("SHORTFALL:", sf)
    return 0


def main() -> int:
    cfg = load_micro_config()
    return asyncio.run(run(cfg))


if __name__ == "__main__":
    raise SystemExit(main())
