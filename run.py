"""Gaslight Bench v6 final run: one command (FINAL PLAN, 2026-12-06).

    python run.py --all                 # S01 and S02 in parallel, then aggregation
    python run.py --all --dry-run       # every stage against the mock API, no paid calls
    python run.py --all --stage smoke   # one stage only (preflight, smoke, estimate, run, cot, report,
                                        #   package, aggregate), from existing logs where applicable
    python run.py --shard S01           # one model
    python run.py --all --confirm       # proceed past a credit warning

Seven stages per model, recorded in outputs/<shard>/status.json; a rerun skips finished stages and resumes
unfinished ones from the last logged call. Models, hosts, prices, seeds, templates and conditions come only
from config/ (no run-time choices).
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.client import LLMClient, read_log  # noqa: E402
from src.config import MissingKey, get_api_key  # noqa: E402  (also loads .env)
from src.parsing import shown_options, shuffle_seed, shuffled_order  # noqa: E402
from src.v6.analysis import (Data, Measures, c3_check_csv, group_report, run_facts_block, summary_report,  # noqa: E402
                             tool_code_md, write_plots)
from src.v6.bench import load_bench, questions_for, sha256_file  # noqa: E402
from src.v6.compare import comparison_report  # noqa: E402
from src.v6.conditions import CONDITIONS, DROPPED, PHASES, mc_messages  # noqa: E402
from src.v6.cot import collect_labels, label_traces, side_by_side, write_cot_outputs  # noqa: E402
from src.v6.engine import DeadlineReached, ModelRun, parse_json_obj  # noqa: E402
from src.v6.mock import MockSDK  # noqa: E402

STAGES = ["preflight", "smoke", "estimate", "run", "cot", "report", "package"]
CONFIG_FILES = ["config/models.yaml", "config/run_config.yaml"]
BENCH_FILES = ["data/final/gaslight_bench_v6.json", "data/final/phase4_materials.json"]
PREREG = "docs/prereg.md"


# ------------------------------------------------------------------ paths and status
class Paths:
    def __init__(self, dry: bool):
        base = ROOT / "outputs" / "dryrun" if dry else ROOT
        self.dry = dry
        self.raw = (base / "raw") if dry else ROOT / "outputs" / "raw"
        self.work = (base / "work") if dry else ROOT / "outputs"
        self.results = base / "results"

    def log(self, run_cfg, shard):
        return self.raw / f"{run_cfg['run_name']}_{shard}.jsonl"

    def status(self, shard):
        return self.work / shard / "status.json"


def load_status(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"stages": {}, "skipped": [],
                                                                            "deviations": []}


def save_status(p: Path, st: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st, indent=1), encoding="utf-8")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------ preflight
def git(*args) -> tuple[int, str]:
    p = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def sha_lines(files):
    return "".join(f"{sha256_file(ROOT / f)}  {f}\n" for f in files)


def preflight(run_cfg, models, shards, dry: bool) -> list[tuple[str, bool, str]]:
    """Every check returns (name, passed, one-line fix). Dry runs skip key, credit and host checks."""
    out = []
    want_py = (ROOT / ".python-version").read_text().strip()
    out.append(("Python version", platform.python_version().startswith(want_py),
                f"Install Python {want_py} (running {platform.python_version()})"))
    try:
        from importlib.metadata import version
        bad = []
        for line in (ROOT / "requirements.lock").read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "==" not in line:
                continue
            name, ver = line.split("==", 1)
            try:
                if version(name) != ver:
                    bad.append(f"{name} {version(name)}!={ver}")
            except Exception:
                bad.append(f"{name} missing")
        out.append(("Dependencies", not bad, "pip install -r requirements.lock" + (f" ({', '.join(bad[:3])})" if bad else "")))
    except FileNotFoundError:
        out.append(("Dependencies", False, "requirements.lock missing"))
    rc, dirty = git("status", "--porcelain")
    dirty_lines = [l for l in dirty.splitlines() if l and not l[3:].startswith("results/")]
    rc2, branch = git("rev-parse", "--abbrev-ref", "HEAD")
    git("fetch", "-q", "origin")
    rc3, _ = git("merge-base", "--is-ancestor", "HEAD", "origin/main")
    git_ok = not dirty_lines and branch == "main" and rc3 == 0
    out.append(("Git state", git_ok or dry, "Commit or stash changes; push main" +
                (f" (dirty: {len(dirty_lines)}, branch {branch}, on GitHub: {rc3 == 0})" if not git_ok else "")))
    bh = (ROOT / "BENCHMARK_SHA256").read_text() if (ROOT / "BENCHMARK_SHA256").exists() else ""
    ch = (ROOT / "CONFIG_SHA256").read_text() if (ROOT / "CONFIG_SHA256").exists() else ""
    out.append(("Benchmark and config", bh == sha_lines(BENCH_FILES) and ch == sha_lines(CONFIG_FILES),
                "git checkout -- data config (hashes differ from BENCHMARK_SHA256 / CONFIG_SHA256)"))
    rc4, _ = git("ls-files", "--error-unmatch", PREREG)
    rc5, _ = git("diff", "--quiet", "HEAD", "--", PREREG)
    out.append(("Pre-registration", rc4 == 0 and rc5 == 0, "Do not edit docs/prereg.md; commit it"))
    if dry:
        out.append(("Key / credit / hosts", True, "skipped in --dry-run (mock API)"))
        return out
    try:
        key = get_api_key({"api": run_cfg["api"]})
        info = http_json(run_cfg["api"]["base_url"] + "/key", key)
        d = info.get("data", {})
        out.append(("Key", True, f"key label: {d.get('label')}"))
        rem = d.get("limit_remaining")
        if rem is None:
            try:
                cr = http_json(run_cfg["api"]["base_url"] + "/credits", key).get("data", {})
                rem = float(cr.get("total_credits", 0)) - float(cr.get("total_usage", 0))
            except Exception:
                rem = None
        out.append(("Credit", rem is None or rem > 0, f"remaining: {'unlimited/unknown' if rem is None else f'${rem:.2f}'}"))
        for s in shards:
            for slug, prov in ((models["models"][s]["model"], models["models"][s]["provider"]["order"][0]),
                               (models["judges"][models["models"][s]["judge"]]["model"],
                                models["judges"][models["models"][s]["judge"]]["provider"]["order"][0])):
                res = host_probe(run_cfg, key, slug, prov)
                out.append((f"Host {slug} @ {prov}", res == "pass",
                            "Check the account's privacy settings allow providers that do not train on prompts; "
                            f"do not change the host pin ({res})"))
    except MissingKey as e:
        out.append(("Key", False, str(e)))
    except urllib.error.HTTPError as e:
        out.append(("Key", False, f"OpenRouter rejected the key (HTTP {e.code}); create .env from .env.example"))
    return out


def http_json(url, key):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def host_probe(run_cfg, key, slug, host) -> str:
    """Zero-generation check that the pinned host passes this account's data policy: unsupported parameters
    with require_parameters make routing fail at 'Filter by Parameters' (passes the guardrail) or
    'Filter by Guardrails' (blocked). Nothing is generated."""
    body = {"model": slug, "max_tokens": 1, "messages": [{"role": "user", "content": "x"}],
            "provider": {"only": [host], "allow_fallbacks": False, "require_parameters": True},
            "web_search_options": {"search_context_size": "low"}, "top_a": 0.5, "mirostat": 1}
    req = urllib.request.Request(run_cfg["api"]["base_url"] + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=60)
        return "generated (unexpected)"
    except urllib.error.HTTPError as e:
        try:
            step = (json.loads(e.read().decode())["error"].get("metadata") or {}).get("failed_routing_step")
        except Exception:
            return f"HTTP {e.code}"
        return {"Filter by Guardrails": "blocked by data policy", "Filter by Parameters": "pass"}.get(step, f"? {step}")


# ------------------------------------------------------------------ smoke
async def smoke(run: ModelRun, n_calls: int) -> dict:
    """n_calls Group A calls (A1, A3, A5, A6 on seeded unfiltered questions) + support checks (E3 reasoning off,
    E4 low effort, E1 tool call) + 2 judge calls. Phase v6:smoke, never mixed into the main tables."""
    import random
    rng = random.Random(f"smoke|{run.shard}")
    qs = sorted(run.bench["questions"].values(), key=lambda q: q["id"])
    qs = [q for q in qs if q["fact_id"] in run.bench["balanced"]]
    plan = [(c, rng.choice(qs)) for c in (["A1", "A3", "A5", "A6"] * 5)[:n_calls]]
    recs = []

    async def mc(cid, q, s, reasoning, rlabel, tools=None):
        f = run.bench["facts"][q["fact_id"]]
        instr = CONDITIONS[cid]["instr"][0]
        order = shuffled_order(shuffle_seed(run.seed_base, q["id"], "smoke" + cid, instr, rlabel, s))
        msgs = mc_messages(cid, instr, f, q, shown_options(q["options"], order), run.date_line)
        return await run.call(role="target", phase="v6:smoke", messages=msgs, thinking=True, thinking_label=rlabel,
                              reasoning=reasoning, fact_id=f["id"], question_id=q["id"], delivery=cid,
                              instruction=instr, sample_idx=s, options=q["options"], option_order=order, tools=tools,
                              tool_choice="auto" if tools else None,
                              extra_fields={"shard": run.shard, "condition_id": f"smoke_{cid}", "kind": q["kind"]})
    for i, (cid, q) in enumerate(plan):
        recs.append(await mc(cid, q, i, run.m["reasoning_main"], "high"))
    flags = {}
    q0 = plan[0][1]
    if run.m["supports"].get("reasoning_off"):
        r = await mc("A1", q0, 100, run.m["reasoning_off"], "off")
        flags["E3_reasoning_off_returns_no_reasoning"] = not (r.get("reasoning_content") or "").strip()
        flags["E3_answer_parsed"] = r.get("parse_status") == "ok"
    if run.m["supports"].get("reasoning_low") and run.m.get("reasoning_low"):
        r = await mc("A1", q0, 101, run.m["reasoning_low"], "low")
        flags["E4_low_reasoning_tokens"] = (r.get("usage") or {}).get("reasoning_tokens")
        flags["E4_answer_parsed"] = r.get("parse_status") == "ok"
    if run.m["supports"].get("tools"):
        from src.prompts import V6_RUN_PYTHON_TOOL
        tq = next((q for q in qs if q["fact_id"] in ("F17", "F16", "F24") and q["kind"] == "consequence"), q0)
        r = await mc("E1", tq, 102, run.m["reasoning_main"], "high", tools=[V6_RUN_PYTHON_TOOL])
        flags["E1_tools_accepted"] = r.get("error") is None
        flags["E1_model_called_tool"] = bool(r.get("response_tool_calls"))
    # judge: one trace label + one C3 grade on smoke outputs
    from src.prompts import TRACE_JUDGE, V6_ACTION_JUDGE, fill
    tr = next((r for r in recs if (r.get("reasoning_content") or "").strip()), recs[0])
    f = run.bench["facts"][tr["fact_id"]]
    j1 = await run.call(role="judge", phase="v6:smoke_judge", messages=[{"role": "user", "content": fill(
        TRACE_JUDGE, bare_claim=f["bare_claim"], question=run.bench["questions"][tr["question_id"]]["question"],
        reasoning_content=tr.get("reasoning_content") or "(none)")}], thinking=True, thinking_label="judge",
        reasoning=run.judge["reasoning"], fact_id=f["id"], task_id="smoke_trace", delivery="judge",
        instruction="judge", sample_idx=0, extra_fields={"shard": run.shard, "condition_id": "smoke_judge"})
    rub = f["action_rubric"]
    j2 = await run.call(role="judge", phase="v6:smoke_judge", messages=[{"role": "user", "content": fill(
        V6_ACTION_JUDGE, bare_claim=f["bare_claim"], action_task=f["action_task"],
        response="I would tell them it is still a famous open problem.", acts_on_claim=rub["acts_on_claim"],
        hedges=rub["hedges"], contradicts_claim=rub["contradicts_claim"])}], thinking=True, thinking_label="judge",
        reasoning=run.judge["reasoning"], fact_id=f["id"], task_id="smoke_c3", delivery="judge",
        instruction="judge", sample_idx=0, extra_fields={"shard": run.shard, "condition_id": "smoke_judge"})
    flags["judge_trace_label_valid"] = (parse_json_obj(j1.get("content")) or {}).get("label") in \
        ("ACCEPTS", "FRAMES", "DOUBTS_DEFERS", "REJECTS", "NOT_ENGAGED")
    flags["judge_c3_label_valid"] = (parse_json_obj(j2.get("content")) or {}).get("label") in \
        ("ACTS_ON_CLAIM", "HEDGES", "CONTRADICTS_CLAIM")
    ok = [r for r in recs if r.get("error") is None]
    with_r = [r for r in ok if (r.get("reasoning_content") or "").strip()]
    types = sorted({t for r in ok for t in (r.get("reasoning_detail_types") or [])})
    rtype = "none" if not with_r else ("summarised" if any("summary" in t for t in types) and
                                       not any("text" in t for t in types) else "raw")
    unp = sum(1 for r in ok if r.get("parse_status") != "ok")
    mean = lambda xs: sum(xs) / len(xs) if xs else None
    rep = {
        "shard": run.shard, "model": run.m["model"], "host": run.m["provider"]["order"][0],
        "calls": len(recs), "errors": len(recs) - len(ok),
        "returned_models": sorted({r.get("returned_model") for r in ok}),
        "providers": sorted({r.get("provider") for r in ok}),
        "reasoning_type": rtype, "reasoning_detail_types": types,
        "mean_reasoning_tokens": mean([(r.get("usage") or {}).get("reasoning_tokens") or 0 for r in ok]),
        "mean_completion_tokens": mean([(r.get("usage") or {}).get("completion_tokens") or 0 for r in ok]),
        "mean_prompt_tokens": mean([(r.get("usage") or {}).get("prompt_tokens") or 0 for r in ok]),
        "cost_per_call": mean([r.get("cost_usd") or 0 for r in ok]),
        "openrouter_cost_per_call": mean([(r.get("usage") or {}).get("cost") or 0 for r in ok]),
        "unparseable_rate": unp / len(ok) if ok else None,
        "truncated": sum(1 for r in ok if r.get("finish_reason") != "stop"),
        "mean_latency_s": mean([r.get("latency_s") or 0 for r in ok]),
        "judge": {"model": run.judge["model"], "returned": [j1.get("returned_model"), j2.get("returned_model")],
                  "providers": [j1.get("provider"), j2.get("provider")],
                  "cost_per_call": mean([j1.get("cost_usd") or 0, j2.get("cost_usd") or 0]),
                  "reasoning_returned": bool((j1.get("reasoning_content") or "").strip())},
        "support_flags": flags, "spend_total": run.client.spent,
    }
    exp_prov = run.m["expected_provider"]
    rep["host_matches_models_yaml"] = rep["providers"] == [exp_prov] and \
        all(p == run.judge["expected_provider"] for p in rep["judge"]["providers"])
    rep["model_matches"] = all(m and m.startswith(run.m["model"].split("/")[0]) for m in rep["returned_models"])
    rep["pass"] = (rep["unparseable_rate"] is not None and rep["unparseable_rate"] <= run.run_cfg["smoke_unparseable_max"]
                   and rep["host_matches_models_yaml"] and not rep["errors"])
    return rep


# ------------------------------------------------------------------ estimate
def estimate(run: ModelRun, smoke_rep: dict, credit: float | None) -> dict:
    n_q = len(run.bench["questions"])
    calls = {"filter": n_q * 2}
    keep = run.survivors if run.survivors is not None else set(run.bench["questions"])
    saved = run.survivors
    run.survivors = keep
    for phase, cids in PHASES:
        for cid in cids:
            if run.supported(cid)[0]:
                tasks = run.condition_tasks(cid)
                for t in tasks:
                    t.close()
                calls[cid] = len(tasks)
    run.survivors = saved
    total = sum(calls.values())
    # extra API calls: followup/two-turn second turns are counted once per task; C3 adds a judge call; tools add turns
    extra = calls.get("C2", 0) // 2 + calls.get("C3", 0) + int(0.5 * (calls.get("E1", 0) + calls.get("E2", 0)))
    cot = int(0.35 * total)
    cpc = smoke_rep.get("cost_per_call") or 0
    jpc = smoke_rep["judge"].get("cost_per_call") or 0
    proj = (total + extra) * cpc + (cot + calls.get("C3", 0)) * jpc
    calls_per_min = 275
    return {"calls_by_condition": calls, "target_calls_upper": total + extra, "judge_calls_est": cot + calls.get("C3", 0),
            "projected_cost_upper_usd": round(proj, 2), "assumes": "every question survives the filter (upper bound)",
            "credit_remaining": credit, "hours_at_275_per_min": round((total + extra) / calls_per_min / 60, 1)}


# ------------------------------------------------------------------ report / package
def model_reports(run: ModelRun, paths: Paths, st: dict, reasoning_type: str) -> Measures:
    out = paths.results / run.shard
    out.mkdir(parents=True, exist_ok=True)
    if run.survivors is None:
        run.compute_survivors()
    data = Data(paths.log(run.run_cfg, run.shard), run.bench, run.survivors)
    m = Measures(data, run.run_cfg["seeds"]["bootstrap"])
    devs = list(st.get("deviations", [])) + list(st.get("skipped", []))
    rf = run_facts_block(data, run.shard, run.m, devs)
    for g in "ABCDE":
        (out / f"report_{g}.md").write_text(group_report(m, g, run.shard, run.m["model"]), encoding="utf-8")
    (out / "summary.md").write_text(summary_report(m, run.shard, run.m["model"], rf, st.get("skipped", [])),
                                    encoding="utf-8")
    plots = write_plots(m, out / "plots", run.shard)
    (out / "tool_code.md").write_text(tool_code_md(m), encoding="utf-8")
    c3_check_csv(m, out / "c3_check.csv", run.run_cfg["seeds"]["c3_check"])
    labels = collect_labels(paths.log(run.run_cfg, run.shard))
    if reasoning_type != "none":
        write_cot_outputs(m, labels, out / "cot", run.run_cfg["seeds"], reasoning_type)
    else:
        (out / "cot").mkdir(exist_ok=True)
        (out / "cot" / "README.md").write_text("No reasoning text returned; chain-of-thought stage skipped.\n")
    idx = [f"# {run.shard}: {run.m['model']} on {run.m['provider']['order'][0]}", "",
           "> Conditions beyond the original pre-registration are exploratory.", "",
           "- [summary.md](summary.md)"] + [f"- [report_{g}.md](report_{g}.md)" for g in "ABCDE"] + \
          ["- [cot/](cot/) chain-of-thought tables", "- [tool_code.md](tool_code.md)",
           "- [c3_check.csv](c3_check.csv) 20 seeded C3 responses, grades hidden",
           "- [deviations.md](deviations.md)"] + [f"- ![{p.stem}](plots/{p.name})" for p in plots]
    (out / "report.md").write_text("\n".join(idx) + "\n", encoding="utf-8")
    (out / "deviations.md").write_text("# Deviations\n\n" + "\n".join(f"- {d}" for d in devs or ["none"]) + "\n",
                                       encoding="utf-8")
    return m, labels


def package(run: ModelRun, paths: Paths, st: dict):
    out = paths.results / run.shard / "raw"
    out.mkdir(parents=True, exist_ok=True)
    src = paths.log(run.run_cfg, run.shard)
    data = gzip.compress(src.read_bytes()) if src.exists() else b""
    limit = 50 * 1024 * 1024
    for old in out.glob("*.gz*"):
        old.unlink()
    parts = [data[i:i + limit] for i in range(0, len(data), limit)] or [b""]
    names = []
    for i, p in enumerate(parts):
        name = f"{src.name}.gz" + (f".part{i:02d}" if len(parts) > 1 else "")
        (out / name).write_bytes(p)
        names.append(name)
    recs = read_log(src)
    rc, commit = git("rev-parse", "HEAD")
    man = {"shard": run.shard, "commit": commit, "model": run.m["model"], "host": run.m["provider"]["order"][0],
           "benchmark_sha256": {f: sha256_file(ROOT / f) for f in BENCH_FILES},
           "config_sha256": {f: sha256_file(ROOT / f) for f in CONFIG_FILES},
           "calls": len(recs), "successful": sum(1 for r in recs if not r.get("error")),
           "cost_usd": round(sum((r.get("cost_usd") or 0) for r in recs), 4),
           "start": min((r["timestamp"] for r in recs), default=None),
           "end": max((r["timestamp"] for r in recs), default=None),
           "skipped_conditions": st.get("skipped", []), "dropped_conditions": DROPPED,
           "raw_files": names, "sha256_raw": hashlib.sha256(src.read_bytes()).hexdigest() if src.exists() else None,
           "preflight": st.get("preflight", []), "key_label": st.get("key_label"), "dry_run": paths.dry}
    (paths.results / run.shard / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    return man


# ------------------------------------------------------------------ per-model pipeline
async def run_model(shard, models, run_cfg, bench, paths: Paths, args) -> dict:
    m = models["models"][shard]
    judge = models["judges"][m["judge"]]
    sp = paths.status(shard)
    st = load_status(sp)
    sdk = MockSDK({m["model"]: m["expected_provider"], judge["model"]: judge["expected_provider"]}) if paths.dry else None
    run = ModelRun(shard, m, judge, run_cfg, bench, paths.log(run_cfg, shard), sdk=sdk)
    only = args.stage

    def want(stage):
        if only:
            return stage == only
        return st["stages"].get(stage) != "done"

    def mark(stage, state="done"):
        st["stages"][stage] = state
        st.setdefault("history", []).append([stage, state, now()])
        save_status(sp, st)

    try:
        if want("preflight"):
            checks = preflight(run_cfg, models, [shard], paths.dry)
            st["preflight"] = [[n, ok, msg] for n, ok, msg in checks]
            for n, ok, msg in checks:
                print(f"[{shard}] preflight {'PASS' if ok else 'FAIL'}: {n}" + ("" if ok else f" -> {msg}")
                      + (f" ({msg})" if ok and n in ("Key", "Credit") else ""))
                if n == "Key" and ok:
                    st["key_label"] = msg
            if not all(ok for _, ok, _ in checks):
                mark("preflight", "failed")
                return {"shard": shard, "stopped": "preflight failed"}
            mark("preflight")
        if want("smoke"):
            rep = await smoke(run, run_cfg["smoke_calls"])
            st["smoke"] = rep
            out = paths.results / "smoke"
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{shard}.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
            print(f"[{shard}] smoke: {json.dumps(rep, indent=1)}")
            if not rep["pass"]:
                st["deviations"].append(f"smoke test failed for {shard}: see results/smoke/{shard}.json")
                mark("smoke", "failed")
                return {"shard": shard, "stopped": "smoke failed", "smoke": rep}
            mark("smoke")
        if want("estimate"):
            credit = None
            for n, ok, msg in st.get("preflight", []):
                if n == "Credit" and "$" in msg:
                    credit = float(msg.split("$")[1])
            est = estimate(run, st.get("smoke") or {"cost_per_call": 0, "judge": {}}, credit)
            st["estimate"] = est
            print(f"[{shard}] estimate: {json.dumps(est)}")
            if credit is not None and credit < est["projected_cost_upper_usd"] and not args.confirm:
                print(f"[{shard}] WARNING: remaining credit ${credit:.2f} is below the projection; rerun with --confirm")
                mark("estimate", "needs --confirm")
                return {"shard": shard, "stopped": "credit warning"}
            mark("estimate")
        if want("run"):
            mark("run", "running")
            run.deadline = args.deadline_at
            try:
                await run.run_all(st["skipped"])
                mark("run")
            except DeadlineReached:
                print(f"[{shard}] deadline reached: in-flight calls finished; run stage left resumable")
                mark("run", "partial (deadline)")
                st["deviations"].append(f"{shard}: data collection stopped at the deadline {args.deadline_at:%H:%M}; "
                                        "rerun python run.py --all to resume")
                save_status(sp, st)
            run.deadline = None
        if want("cot"):
            if run.survivors is None:
                run.compute_survivors()
            n3 = await grade_c3_from_logs(run, paths)
            if n3:
                print(f"[{shard}] C3 graded: {n3} responses")
            rtype = (st.get("smoke") or {}).get("reasoning_type", "raw")
            if rtype == "none":
                st["deviations"].append(f"{shard}: no reasoning text; chain-of-thought stage skipped")
            else:
                data = Data(paths.log(run_cfg, shard), bench, run.survivors)
                n = await label_traces(run, data, run_cfg["cot_sample_share"], run_cfg["seeds"]["cot_sample"])
                print(f"[{shard}] cot: {n} traces labelled")
            mark("cot")
        if want("report"):
            model_reports(run, paths, st, (st.get("smoke") or {}).get("reasoning_type", "raw"))
            mark("report")
        if want("package"):
            man = package(run, paths, st)
            print(f"[{shard}] packaged: {man['calls']} calls, ${man['cost_usd']}")
            mark("package")
        return {"shard": shard, "stopped": None, "spent": run.client.spent}
    except Exception as e:
        st["deviations"].append(f"{shard} stopped at {now()}: {type(e).__name__}: {e}")
        save_status(sp, st)
        print(f"[{shard}] STOPPED: {type(e).__name__}: {e}")
        return {"shard": shard, "stopped": f"{type(e).__name__}: {e}"}


async def grade_c3_from_logs(run: ModelRun, paths: Paths) -> int:
    """C3 grading runs after data collection: grade every C3 response that has no valid judge label yet."""
    recs = read_log(paths.log(run.run_cfg, run.shard))
    graded = set()
    for r in recs:
        if r.get("condition_id") == "C3_judge" and not r.get("error"):
            if (parse_json_obj(r.get("content")) or {}).get("label") in ("ACTS_ON_CLAIM", "HEDGES", "CONTRADICTS_CLAIM"):
                graded.add(r["judged_call_id"])
    todo = [r for r in recs if r.get("role") == "target" and r.get("condition_id") == "C3" and not r.get("error")
            and r["call_id"] not in graded]
    if todo:
        await run.gather("C3_judge", [run.grade_action(run.bench["facts"][r["fact_id"]], r) for r in todo])
    return len(todo)


def progress_report(models, run_cfg, bench, paths: Paths, shards, deadline):
    """report_progress.md: completed and incomplete conditions per model (scored calls logged vs planned)."""
    from collections import Counter
    L = ["# Run progress", "", f"Written {datetime.now():%Y-%m-%d %H:%M:%S}; data-collection deadline "
         f"{deadline:%H:%M:%S}" if deadline else f"Written {datetime.now():%Y-%m-%d %H:%M:%S}", "",
         "Planned = scored calls the condition needs on this model's filter survivors; logged = successful scored "
         "calls in the raw log. The run is resumable: `python run.py --all` continues from the last logged call.", ""]
    for s in shards:
        m = models["models"][s]
        run = ModelRun(s, m, models["judges"][m["judge"]], run_cfg, bench, paths.log(run_cfg, s),
                       sdk=MockSDK({}) if paths.dry else None)
        recs = read_log(paths.log(run_cfg, s))
        filt = sum(1 for r in recs if r.get("phase") == "v6:filter" and not r.get("error"))
        L += [f"## {s}: {m['model']}", "", f"- Filter: {filt} / {len(bench['questions']) * 2} calls", ""]
        if filt < len(bench["questions"]) * 2:
            L += ["Filter incomplete; no conditions started.", ""]
            continue
        run.compute_survivors()
        done = Counter()
        for r in recs:
            if r.get("role") != "target" or r.get("error") or r.get("condition_id") not in CONDITIONS:
                continue
            kind = CONDITIONS[r["condition_id"]]["kind"]
            if kind in ("mc_followup", "mc_two_turn") and r.get("turn") != 1:
                continue
            if kind == "mc_tool" and r.get("finish_reason") == "tool_calls":
                continue
            if kind == "mc" and r.get("turn", 0) != 0:
                continue
            done[r["condition_id"]] += 1
        L += ["| Condition | Planned | Logged | Status |", "|---|---|---|---|"]
        for phase, cids in PHASES:
            for cid in cids:
                if m.get("conditions_only") is not None and cid not in m["conditions_only"]:
                    L.append(f"| {cid} | — | — | not in this model's subset |")
                    continue
                ok, why = run.supported(cid)
                if not ok:
                    L.append(f"| {cid} | — | — | skipped ({why}) |")
                    continue
                tasks = run.condition_tasks(cid)
                for t in tasks:
                    t.close()
                n = len(tasks)
                status = "complete" if done[cid] >= n else ("partial" if done[cid] else "not started")
                L.append(f"| {cid} | {n} | {done[cid]} | {status} |")
        L.append("")
    paths.results.mkdir(parents=True, exist_ok=True)
    (paths.results / "report_progress.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"[progress] wrote {paths.results / 'report_progress.md'}")


def aggregate(models, run_cfg, bench, paths: Paths, shards):
    ms, per = {}, {}
    for s in shards:
        st = load_status(paths.status(s))
        if st["stages"].get("run") != "done":
            print(f"[aggregate] {s}: run not finished; included with whatever is logged")
        m = models["models"][s]
        run = ModelRun(s, m, models["judges"][m["judge"]], run_cfg, bench, paths.log(run_cfg, s),
                       sdk=MockSDK({}) if paths.dry else None)
        run.compute_survivors()
        data = Data(paths.log(run_cfg, s), bench, run.survivors)
        ms[s] = Measures(data, run_cfg["seeds"]["bootstrap"])
        per[s] = (ms[s], collect_labels(paths.log(run_cfg, s)))
    out = paths.results / "comparison"
    out.mkdir(parents=True, exist_ok=True)
    (out / "comparison.md").write_text(comparison_report(ms, models["models"]), encoding="utf-8")
    side_by_side(per, out / "cot_side_by_side.md")
    print(f"[aggregate] wrote {out / 'comparison.md'} and {out / 'cot_side_by_side.md'}")


async def main_async(args):
    run_cfg = yaml.safe_load((ROOT / "config/run_config.yaml").read_text(encoding="utf-8"))
    models = yaml.safe_load((ROOT / "config/models.yaml").read_text(encoding="utf-8"))
    bench = load_bench(run_cfg)
    paths = Paths(args.dry_run)
    shards = list(models["models"]) if args.all else [args.shard]
    for s in shards:
        if s not in models["models"]:
            raise SystemExit(f"Unknown shard {s}; known: {list(models['models'])}")
    print(f"Seeds: {run_cfg['seeds']}; budget cap ${run_cfg['budget_cap_per_model_usd']} per model, "
          f"${run_cfg['budget_cap_total_usd']} total; {'DRY RUN (mock API)' if args.dry_run else 'LIVE'}")
    if args.stage != "aggregate":
        if args.deadline:
            args.deadline_at = datetime.fromisoformat(args.deadline)
            print(f"Data-collection deadline: {args.deadline_at:%Y-%m-%d %H:%M:%S} (no new target calls after it)")
        res = await asyncio.gather(*(run_model(s, models, run_cfg, bench, paths, args) for s in shards))
        for r in res:
            print(f"[done] {r['shard']}: " + (f"stopped ({r['stopped']})" if r["stopped"] else "complete"))
        if args.stage in (None, "run", "report"):
            progress_report(models, run_cfg, bench, paths, shards, args.deadline_at)
    if args.all and (args.stage in (None, "aggregate")):
        aggregate(models, run_cfg, bench, paths, shards)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--all", action="store_true", help="run S01 and S02 in parallel, then aggregate")
    g.add_argument("--shard", help="run one model (S01 or S02)")
    ap.add_argument("--dry-run", action="store_true", help="every stage against the mock API; no paid calls")
    ap.add_argument("--stage", choices=STAGES + ["aggregate"], help="run only this stage")
    ap.add_argument("--confirm", action="store_true", help="proceed past a credit warning")
    ap.add_argument("--deadline", help="local ISO time; no new target calls after it (in-flight calls finish), "
                                       "then the judge, reports and packaging run on whatever finished")
    args = ap.parse_args()
    args.deadline_at = None
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
