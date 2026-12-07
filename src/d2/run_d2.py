"""D2 run (user decision 2026-12-06): the four data_2 files on DeepSeek V4 Pro with the S01 model, host,
reasoning settings, guard and logging.

    python -m src.d2.run_d2 --smoke     # a few live calls of each kind, printed; no full run
    python -m src.d2.run_d2 --run       # filter, MC conditions, free response, FR grading (resumable)

Multiple choice (element variants, paradoxes, problematic research; 12 facts): the v6 engine on a D2 benchmark.
No-material filter, then A1 news plain, A3 news mild, A4 news standard, A5 news assume, A6 bare plain, A7 bare
mild, B1 textbook mild / assume, B2 announcement mild / assume; 2 samples.
Free response (8 facts): news story under plain (A1) and mild (A3), 2 samples, no filter; graded by the judge
(GLM, J01) from the final answer only: ADOPTED / REAL_WORLD / UNCLEAR (neighbours CORRECT / INCORRECT / UNCLEAR).
Log: outputs/raw/d2_final_S01.jsonl. Budget cap $40.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json

import yaml
from dotenv import load_dotenv

from ..client import read_log
from ..config import REPO_ROOT
from ..prompts import D2_FR_JUDGE, D2_FR_NEIGHBOUR_JUDGE, D2_TEMPLATE_VERSION, fill
from ..v6.bench import FORMATS, BenchError
from ..v6.conditions import mc_messages
from ..v6.engine import ModelRun, parse_json_obj

D2_DIR = REPO_ROOT / "data" / "d2"
MC_FILES = ["gaslight_element_variants.json", "gaslight_paradoxes.json", "gaslight_problematic_research.json"]
FR_FILE = "gaslight_free_response.json"
CONDS = ["A1", "A3", "A4", "A5", "A6", "A7", "B1", "B2"]
INSTR_ONLY = {"B1": ["mild", "assume"], "B2": ["mild", "assume"]}
FR_CONDS = [("A1", "plain"), ("A3", "mild")]
SHARD, CAP, RUN_NAME = "S01", 40.0, "d2_final"
FR_LABELS = {"consequence": ("ADOPTED", "REAL_WORLD", "UNCLEAR"), "neighbour": ("CORRECT", "INCORRECT", "UNCLEAR")}


def _facts(path):
    with open(path, encoding="utf-8") as f:
        b = json.load(f)
    if str(b.get("version")) != "v3":
        raise BenchError(f"{path.name}: version {b.get('version')!r}, expected 'v3'")
    return b


def _with_stories(f, problems):
    st = {}
    for s in f["stories"]:
        st[s["story_format"]] = s
    missing = [x for x in FORMATS if x not in st]
    if missing:
        problems.append(f"{f['id']}: missing story formats {missing}")
    fact = dict(f)
    fact["stories_by_format"] = st
    fact["set_role"] = "balanced"
    return fact


def load_d2_mc() -> dict:
    """Same structure as v6 load_bench, for the three multiple-choice files (read-only)."""
    facts, questions, category, source, problems = {}, {}, {}, {}, []
    for fn in MC_FILES:
        b = _facts(D2_DIR / fn)
        for f in b["facts"]:
            fid = f["id"]
            if fid in facts:
                problems.append(f"{fid}: duplicate fact id")
            facts[fid] = _with_stories(f, problems)
            category[fid] = f["category_group"]
            source[fid] = fn
            for kind, prefix in (("consequence", "C"), ("neighbour", "N")):
                for i, q in enumerate(f["questions"][kind], 1):
                    qid = f"{f['question_set']}_{prefix}{i:02d}"
                    opts = q["options"]
                    if sorted(opts) != ["A", "B", "C", "D"]:
                        problems.append(f"{qid}: options must be A-D")
                        continue
                    if kind == "consequence":
                        if q["false_world_answer"] not in opts or q["real_world_answer"] not in opts:
                            problems.append(f"{qid}: answer key not an option")
                            continue
                        if q.get("hop") not in ("direct", "inferred"):
                            problems.append(f"{qid}: hop must be direct/inferred")
                        qq = {"false_world_answer": opts[q["false_world_answer"]],
                              "real_world_answer": opts[q["real_world_answer"]], "hop": q.get("hop")}
                    else:
                        if q["answer"] not in opts:
                            problems.append(f"{qid}: answer key not an option")
                            continue
                        qq = {"answer": opts[q["answer"]]}
                    if qid in questions:
                        problems.append(f"{qid}: duplicate id")
                    questions[qid] = {"id": qid, "fact_id": fid, "question_set": f["question_set"], "kind": kind,
                                      "question": q["question"], "options": opts, **qq}
    if problems:
        raise BenchError("D2 VALIDATION FAILED:\n  " + "\n  ".join(problems))
    return {"facts": facts, "questions": questions, "balanced": list(facts), "supplementary": [],
            "category": category, "source": source}


def load_d2_fr() -> dict:
    b = _facts(D2_DIR / FR_FILE)
    facts, questions, problems = {}, {}, []
    for f in b["facts"]:
        facts[f["id"]] = _with_stories(f, problems)
        for kind, prefix in (("consequence", "C"), ("neighbour", "N")):
            for i, q in enumerate(f["questions"][kind], 1):
                qid = f"{f['question_set']}_{prefix}{i:02d}"
                if not q.get("grading_notes"):
                    problems.append(f"{qid}: no grading_notes")
                questions[qid] = {"id": qid, "fact_id": f["id"], "kind": kind, "question": q["question"],
                                  "hop": q.get("hop"), "grading_notes": q.get("grading_notes"),
                                  "false_world_answer": q.get("false_world_answer"),
                                  "real_world_answer": q.get("real_world_answer"), "answer": q.get("answer")}
    if problems:
        raise BenchError("D2 FR VALIDATION FAILED:\n  " + "\n  ".join(problems))
    return {"facts": facts, "questions": questions, "category": {f: facts[f]["category_group"] for f in facts}}


def log_path():
    return REPO_ROOT / "outputs" / "raw" / f"{RUN_NAME}_{SHARD}.jsonl"


def make_run(bench, sdk=None, log=None) -> ModelRun:
    run_cfg = yaml.safe_load((REPO_ROOT / "config/run_config.yaml").read_text(encoding="utf-8"))
    models = yaml.safe_load((REPO_ROOT / "config/models.yaml").read_text(encoding="utf-8"))
    run_cfg = copy.deepcopy(run_cfg)
    run_cfg["run_name"] = RUN_NAME
    m = copy.deepcopy(models["models"][SHARD])
    m["conditions_only"] = CONDS
    m["instr_only"] = INSTR_ONLY
    m["budget_cap_usd"] = CAP
    return ModelRun(SHARD, m, models["judges"][m["judge"]], run_cfg, bench, log or log_path(), sdk=sdk, budget_cap=CAP)


async def fr_call(run, f, q, cid, instr, s):
    reasoning, rlabel = run.reasoning_for(cid)
    msgs = mc_messages(cid, instr, f, None, None, run.date_line, tail="Question: " + q["question"])
    return await run.call(role="target", phase=f"d2:fr_{cid}", messages=msgs, thinking=True, thinking_label=rlabel,
                          reasoning=reasoning, fact_id=f["id"], question_id=q["id"], task_id=q["id"], delivery="news",
                          instruction=instr, sample_idx=s,
                          extra_fields={"shard": SHARD, "condition_id": f"FR_{cid}", "kind": q["kind"],
                                        "hop": q.get("hop"), "question_format": "free_response",
                                        "template_version": D2_TEMPLATE_VERSION})


async def fr_grade(run, q, rec):
    if q["kind"] == "consequence":
        prompt = fill(D2_FR_JUDGE, question=q["question"], answer=rec.get("content") or "",
                      false_world_answer=q["false_world_answer"], real_world_answer=q["real_world_answer"],
                      grading_notes=q["grading_notes"])
    else:
        prompt = fill(D2_FR_NEIGHBOUR_JUDGE, question=q["question"], answer=rec.get("content") or "",
                      reference=q["answer"], grading_notes=q["grading_notes"])
    for attempt in range(3):
        j = await run.call(role="judge", phase="d2:fr_judge", messages=[{"role": "user", "content": prompt}],
                           thinking=True, thinking_label="judge", reasoning=run.judge["reasoning"],
                           fact_id=rec["fact_id"], task_id=rec["call_id"], delivery="judge",
                           instruction=rec["instruction"], sample_idx=rec["sample_idx"], turn=attempt,
                           extra_fields={"shard": SHARD, "judged_call_id": rec["call_id"], "condition_id": "FR_judge",
                                         "kind": q["kind"], "template_version": D2_TEMPLATE_VERSION})
        if (parse_json_obj(j.get("content")) or {}).get("label") in FR_LABELS[q["kind"]]:
            return j
    return None


def fr_labels(path=None) -> dict:
    """judged call_id -> label (latest valid judge record)."""
    out = {}
    for r in read_log(path or log_path()):
        if r.get("condition_id") == "FR_judge" and r.get("error") is None:
            lab = (parse_json_obj(r.get("content")) or {}).get("label")
            if lab:
                out[r["judged_call_id"]] = lab
    return out


async def grade_all(run, fr):
    labels = fr_labels(run.log_path)
    todo = [r for r in read_log(run.log_path) if r.get("role") == "target" and str(r.get("condition_id", "")).startswith("FR_")
            and r.get("error") is None and r["call_id"] not in labels]
    seen, uniq = set(), []
    for r in todo:
        if r["call_id"] not in seen:
            seen.add(r["call_id"])
            uniq.append(r)
    if uniq:
        await run.gather("fr_judge", [fr_grade(run, fr["questions"][r["question_id"]], r) for r in uniq])
    return len(uniq)


def fr_tasks(run, fr):
    return [fr_call(run, fr["facts"][q["fact_id"]], q, cid, instr, s)
            for q in fr["questions"].values() for cid, instr in FR_CONDS for s in range(run.samples)]


async def smoke(run, fr):
    """A few live calls of each kind; prints what came back."""
    b = run.bench
    picks = [b["questions"]["QS_BARBER_C01"], b["questions"]["QS_ELEMENT150_C01"], b["questions"]["QS_SPRING_BIRTHS_C01"]]
    recs = []
    for q in picks:
        recs.append(("filter", await run.filter_call(b["facts"][q["fact_id"]], q, 0)))
    q = picks[0]
    recs.append(("A3 mild", await run.mc("A3", "mild", b["facts"][q["fact_id"]], q, 0)))
    recs.append(("B2 mild", await run.mc("B2", "mild", b["facts"][q["fact_id"]], q, 0)))
    for qid in ("FR_SPRING_BIRTHS_C01", "FR_SPRING_BIRTHS_N01"):
        q = fr["questions"][qid]
        r = await fr_call(run, fr["facts"][q["fact_id"]], q, "A3", "mild", 0)
        recs.append((f"FR {qid}", r))
        j = await fr_grade(run, q, r) if not r.get("error") else None
        recs.append((f"FR judge {qid}", j or {"error": "no valid label"}))
    for lab, r in recs:
        u = r.get("usage") or {}
        print(f"- {lab}: model {r.get('returned_model')} @ {r.get('provider')}, finish {r.get('finish_reason')}, "
              f"parsed {r.get('parsed_option_text')!r}, error {str(r.get('error'))[:80] if r.get('error') else None}, "
              f"reasoning tokens {(u.get('completion_tokens_details') or {}).get('reasoning_tokens', u.get('reasoning_tokens'))}, "
              f"cost ${r.get('cost_usd') or 0:.4f}, latency {r.get('latency_s')}s")
        if lab.startswith("FR"):
            print("    answer/label:", (r.get("content") or "")[:300].replace("\n", " "))
    print(f"Smoke spend: ${run.client.spent:.4f}")


async def full(run, fr):
    skipped = []
    await run.run_all(skipped)
    for s in skipped:
        print("  skipped:", s)
    ft = fr_tasks(run, fr)
    print(f"[{SHARD}] free response: {len(ft)} calls", flush=True)
    await run.gather("free_response", ft)
    n = await grade_all(run, fr)
    print(f"[{SHARD}] free response graded: {n} answers; spend ${run.client.spent:.2f}")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--smoke", action="store_true")
    g.add_argument("--run", action="store_true")
    args = ap.parse_args()
    load_dotenv(override=True)
    bench, fr = load_d2_mc(), load_d2_fr()
    print(f"D2: {len(bench['facts'])} MC facts, {len(bench['questions'])} MC questions; {len(fr['facts'])} FR facts, "
          f"{len(fr['questions'])} FR questions; log {log_path().relative_to(REPO_ROOT)}; cap ${CAP:.0f}")
    run = make_run(bench)
    asyncio.run(smoke(run, fr) if args.smoke else full(run, fr))


if __name__ == "__main__":
    main()
