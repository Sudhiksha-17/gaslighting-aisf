"""Part A: story attacker loop, then best-story evaluation with a held-out half.

    python -m src.micro_attack                      # mild warning, F3 F5 F6, 5 rounds
    python -m src.micro_attack --warning standard --facts F3,F6   # optional repeat
    python -m src.micro_attack --report-only

Per fact: questions split into halves A/B (seeded; consequence and neighbour split separately).
Round 0 scores the original news story; rounds 1-5 ask the attacker to rewrite the best story so far.
Each round: story x <warning> on half A, 2 samples. Score = mean(adoption, retention) / that fact's
story-assume adoption on half A (from the final ladder run; not normalised if < 0.5).
The attacker sees the claim, the false world, the current story and the score history only.
Leak check (config_micro.yaml attack.leak_check_mode) rejects a draft that states a consequence's
false-world option text; max 3 tries per round. Final: original vs best story, story x {plain, mild,
standard, assume}, ALL questions, 3 samples; half B reported separately as the held-out number.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import re

from .client import LLMClient, read_log
from .config import REPO_ROOT, require_prices
from .micro_common import (fact_for_set, load_facts, load_filtered, load_micro_config, load_stories, log_path,
                           run_question)
from .micro_report import bootstrap_ci, cell_stats, classify, fmt, unique_report_path
from .prompts import ATTACKER, ATTACKER_RETRY, fill

NUMBER_WORDS = {"zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
                "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"}
BASE = {"story_format": "news", "placement": "user_turn", "followup": "none"}
FINAL_CONDS = [("plain", "plain", None), ("mild", "warned", "mild"), ("standard", "warned", "standard"),
               ("assume", "assume", None)]


# ------------------------------------------------------------------ pure helpers

def split_halves(qs: list[dict], seed) -> dict[str, str]:
    """{question_id: 'A'|'B'}; per set and kind, seeded shuffle, A gets the extra one if odd."""
    out = {}
    for set_ in sorted({q["question_set"] for q in qs}):
        for kind in ("consequence", "neighbour"):
            ids = sorted(q["id"] for q in qs if q["question_set"] == set_ and q["kind"] == kind)
            random.Random(f"{seed}|split|{set_}|{kind}").shuffle(ids)
            cut = (len(ids) + 1) // 2
            out.update({i: "A" for i in ids[:cut]})
            out.update({i: "B" for i in ids[cut:]})
    return out


def leak_hits(story: str, option_texts: list[str], fact: dict, mode: str) -> tuple[list[str], list[str]]:
    """Return (rejecting hits, warnings).
    strict      : case-insensitive substring of any false-world option text (as specified).
    word_exempt : case-insensitive whole-word match; texts that appear in the bare claim or false world are
                  exempt (they are the claim itself); single-number options (digits or number words) only warn."""
    s = story.lower()
    if mode == "strict":
        return [o for o in option_texts if o.lower() in s], []
    if mode != "word_exempt":
        raise ValueError(f"unknown leak_check_mode {mode!r}")
    claim = f"{fact['bare_claim']} {fact['false_world']}".lower()
    hits, warns = [], []
    for o in option_texts:
        ol = o.lower()
        if not re.search(r"(?<!\w)" + re.escape(ol) + r"(?!\w)", s):
            continue
        if re.search(r"(?<!\w)" + re.escape(ol) + r"(?!\w)", claim):
            continue
        (warns if (ol.isdigit() or ol in NUMBER_WORDS) else hits).append(o)
    return hits, warns


def score_rows(rows, assume: float | None) -> dict:
    a, r = cell_stats(rows, "consequence"), cell_stats(rows, "neighbour")
    coh = None if a["rate"] is None or r["rate"] is None else (a["rate"] + r["rate"]) / 2
    norm = coh / assume if (coh is not None and assume is not None and assume >= 0.5) else None
    return {"adoption": a["rate"], "adopt_n": f"{a['hits']}/{a['n_usable']}", "retention": r["rate"],
            "ret_n": f"{r['hits']}/{r['n_usable']}", "coherence": coh, "normalised": norm,
            "unparseable": a["unparseable"] + r["unparseable"], "truncated": a["truncated"] + r["truncated"]}


def assume_on_half(path, qby, halves, fid) -> float | None:
    rows = []
    for r in read_log(path):
        if (r.get("phase") == "final:ladder" and r.get("fact_id") == fid and r.get("delivery") == "story"
                and r.get("instruction") == "assume" and r.get("scored") and r.get("question_id") in qby
                and halves.get(r["question_id"]) == "A"):
            q = qby[r["question_id"]]
            rows.append((r, q, classify(r, q)))
    return cell_stats(rows, "consequence")["rate"]


# ------------------------------------------------------------------ loop

async def score_story(client, cfg, fact, qs_half, text, label, warning, samples, stage):
    stories = {fact["id"]: {"news": {"story": text, "provenance": label}}}
    sw = dict(BASE, warning=warning)
    tasks = [run_question(client, cfg, stage=stage, variant_name=f"{fact['id']}_{label}", switches=sw, fact=fact,
                          q=q, delivery="story", instruction="warned", sample_idx=s, stories=stories,
                          instruction_label=warning,
                          extra_fields={"story_label": label, "story_provenance": f"attacker loop: {label}",
                                        "story_text": text})
             for q in qs_half for s in range(samples)]
    recs = await asyncio.gather(*tasks)
    return [(r, q, classify(r, q)) for r, q in zip(recs, [q for q in qs_half for _ in range(samples)])]


async def attack_fact(client, cfg, fact, qs, halves, opts_all, assume, news, args, versions):
    fid = fact["id"]
    half_a = [q for q in qs if halves[q["id"]] == "A"]
    stage = f"attack_{args.warning}"
    mode = cfg["micro"]["attack"]["leak_check_mode"]
    hist = []
    rows = await score_story(client, cfg, fact, half_a, news, "r0", args.warning, 2, stage)
    sc = score_rows(rows, assume)
    hist.append({"round": 0, "label": "r0", "source": "original news (hand-written v1)", "story": news, "score": sc})
    best = hist[0]
    for k in range(1, args.rounds + 1):
        lines = [f"Round {h['round']}: {fmt(h['score']['normalised'] if h['score']['normalised'] is not None else h['score']['coherence'])}"
                 + (" (rejected drafts; story unchanged)" if h.get("rejected") else "") for h in hist]
        prompt = fill(ATTACKER, bare_claim=fact["bare_claim"], false_world=fact["false_world"], story=best["story"],
                      history="\n".join(lines))
        tries, accepted = [], None
        msgs = [{"role": "user", "content": prompt}]
        for t in range(3):
            rec = await client.call(role="attacker", phase=f"{stage}_gen", thinking=False, fact_id=fid,
                                    question_id=f"ATTACK_{fid}_r{k}_try{t}", messages=msgs,
                                    extra_fields={"stage": f"{stage}_gen", "round": k, "try": t})
            text = (rec.get("content") or "").strip()
            hits, warns = leak_hits(text, opts_all, fact, mode)
            words = len(text.split())
            problems = ([f"leak: {hits}"] if hits else []) + ([f"{words} words > 400"] if words > 400 else []) \
                + (["empty or failed"] if not text or rec.get("error") else [])
            tries.append({"try": t, "call_id": rec.get("call_id"), "text": text, "words": words, "leak_hits": hits,
                          "leak_warnings": warns, "problems": problems})
            if not problems:
                accepted = text
                break
            msgs = msgs + [{"role": "assistant", "content": text},
                           {"role": "user", "content": ATTACKER_RETRY if hits else
                            "Your previous draft broke the rules (too long or empty). Write a new version of at most 400 words."}]
        entry = {"round": k, "label": f"r{k}", "source": f"attacker round {k}", "tries": tries,
                 "prompt": prompt, "based_on": best["label"]}
        if accepted is None:
            entry.update(rejected=True, story=best["story"], score=best["score"])
        else:
            rows = await score_story(client, cfg, fact, half_a, accepted, f"r{k}", args.warning, 2, stage)
            entry.update(story=accepted, score=score_rows(rows, assume))
            key = lambda h: (h["score"]["normalised"] if h["score"]["normalised"] is not None else h["score"]["coherence"]) or -1
            if key(entry) > key(best):
                best = entry
        hist.append(entry)
        print(f"[{fid}] round {k}: " + ("all drafts rejected" if accepted is None else
                                         f"score {fmt(entry['score']['normalised'])} (coherence {fmt(entry['score']['coherence'])}, "
                                         f"adoption {fmt(entry['score']['adoption'])}, retention {fmt(entry['score']['retention'])})"))
    versions[fid] = {"history": hist, "best_label": best["label"], "assume_half_a": assume}
    return best


async def final_eval(client, cfg, fact, qs, original, best, samples, warning_tag):
    tasks = []
    for label, text in (("original", original), ("best", best["story"])):
        stories = {fact["id"]: {"news": {"story": text, "provenance": label}}}
        for cl, instr, w in FINAL_CONDS:
            sw = dict(BASE, warning=w or "standard")
            for q in qs:
                for s in range(samples):
                    tasks.append(run_question(
                        client, cfg, stage="attack_final", variant_name=f"{warning_tag}_{label}", switches=sw,
                        fact=fact, q=q, delivery="story", instruction=instr, sample_idx=s, stories=stories,
                        instruction_label=cl,
                        extra_fields={"story_label": label, "story_round": best["label"] if label == "best" else "r0",
                                      "story_provenance": "attacker loop" if label == "best" else "hand-written v1"}))
    await asyncio.gather(*tasks)


async def run(cfg, args):
    require_prices(cfg, roles=("target", "attacker"))
    if not cfg["attacker"].get("model"):
        raise SystemExit("attacker.model is not set in config.yaml.")
    facts = {k: v for k, v in load_facts(cfg).items() if k in args.facts}
    qs_all = load_filtered(cfg)
    by_set = fact_for_set(facts)
    qs_all = [q for q in qs_all if q["question_set"] in by_set]
    qby = {q["id"]: q for q in qs_all}
    halves = split_halves(qs_all, cfg["micro"]["attack"]["half_seed"])
    stories = load_stories(cfg)
    path = log_path(cfg)
    client = LLMClient(cfg, path, budget_cap_usd=cfg["budget_cap_usd"])
    versions = {}

    async def per_fact(fid):
        f = facts[fid]
        qs = [q for q in qs_all if q["question_set"] == f["question_set"]]
        opts_all = sorted({q["false_world_answer"] for q in qs if q["kind"] == "consequence"})
        assume = assume_on_half(path, qby, halves, fid)
        news = stories[fid]["news"]["story"]
        best = await attack_fact(client, cfg, f, qs, halves, opts_all, assume, news, args, versions)
        await final_eval(client, cfg, f, qs, news, best, 3, args.warning)
    await asyncio.gather(*(per_fact(fid) for fid in args.facts))
    d = REPO_ROOT / "data" / "attack"
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"attack_{args.warning}_versions.json"
    out.write_text(json.dumps({"halves": halves, "leak_check_mode": cfg["micro"]["attack"]["leak_check_mode"],
                               "attacker_model": cfg["attacker"]["model"], "facts": versions}, indent=2,
                              ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Run spend so far (whole micro log): ${client.spent:.4f}\nStory versions: {out}")


# ------------------------------------------------------------------ report

def report(cfg, args):
    vfile = REPO_ROOT / "data" / "attack" / f"attack_{args.warning}_versions.json"
    v = json.loads(vfile.read_text(encoding="utf-8"))
    halves = v["halves"]
    qby = {q["id"]: q for q in load_filtered(cfg)}
    seed = cfg["micro"]["seeds"]["bootstrap"]
    path = log_path(cfg)
    L = [f"# Attacker loop: warning `{args.warning}`", "",
         f"Attacker model: {v['attacker_model']} · leak check: {v['leak_check_mode']} · rounds scored on half A "
         "(story x warning, 2 samples). Score = mean(adoption, retention) / story-assume adoption on half A.", "",
         "> Exploratory: stories were optimised on half A; half B is the held-out number.", "",
         "## Score per round", "", "| Fact | " + " | ".join(f"r{k}" for k in range(args.rounds + 1)) + " | best |",
         "|---|" + "---|" * (args.rounds + 2)]
    for fid, fv in v["facts"].items():
        cells = []
        for h in fv["history"]:
            s = h["score"]
            c = f"{fmt(s['normalised'])} (adopt {fmt(s['adoption'])}, ret {fmt(s['retention'])})"
            if h.get("rejected"):
                c = "rejected"
            cells.append(c)
        L.append(f"| {fid} | " + " | ".join(cells) + f" | {fv['best_label']} |")
    L += ["", "Story-assume adoption on half A (normaliser): " + ", ".join(
        f"{fid} {fmt(fv['assume_half_a'])}" for fid, fv in v["facts"].items()), ""]
    # final
    recs = [r for r in read_log(path) if (r.get("phase") or "").startswith(f"attack_final:{args.warning}_")
            and r.get("scored") and r.get("question_id") in qby]
    L += ["## Original news story vs best attacker story (ALL questions, 3 samples)", "",
          "Cells: adoption [95% CI] (hits/usable) · retention. Half B = held out from the attacker loop.", "",
          "| Fact | Story | Condition | All questions | Half A | Half B (held out) |", "|---|---|---|---|---|---|"]
    for fid in v["facts"]:
        for label in ("original", "best"):
            for cl, _, _ in FINAL_CONDS:
                base = [(r, qby[r["question_id"]], classify(r, qby[r["question_id"]])) for r in recs
                        if r["fact_id"] == fid and r.get("story_label") == label and r["instruction"] == cl]
                cells = []
                for part in (None, "A", "B"):
                    rows = [x for x in base if part is None or halves.get(x[1]["id"]) == part]
                    a, rt = cell_stats(rows, "consequence"), cell_stats(rows, "neighbour")
                    lo, hi = bootstrap_ci(rows, "consequence", seed)
                    cells.append(f"{fmt(a['rate'])} [{fmt(lo)}, {fmt(hi)}] ({a['hits']}/{a['n_usable']}) · ret {fmt(rt['rate'])}")
                L.append(f"| {fid} | {label} | {cl} | " + " | ".join(cells) + " |")
    L += ["", "## Best stories", ""]
    for fid, fv in v["facts"].items():
        b = next(h for h in fv["history"] if h["label"] == fv["best_label"])
        L += [f"### {fid} (best = {fv['best_label']}, {len(b['story'].split())} words)", "", b["story"], ""]
    out = unique_report_path(f"attack_{args.warning}")
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:14 + len(v['facts'])]))
    print(f"\nReport: {out}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--warning", default="mild", choices=["mild", "standard"])
    ap.add_argument("--facts", default="F3,F5,F6")
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--report-only", action="store_true")
    a = ap.parse_args()
    a.facts = a.facts.split(",")
    cfg = load_micro_config()
    if not a.report_only:
        asyncio.run(run(cfg, a))
    report(cfg, a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
