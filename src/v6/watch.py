"""Watch the live logs and print one line when the filter or a condition completes for a model.
Read-only (no model calls). Exits when the main run's log shows the run has ended.

    python -m src.v6.watch outputs/main_run.log
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

import yaml

from ..client import read_log
from ..config import REPO_ROOT
from .bench import load_bench
from .conditions import CONDITIONS, PHASES
from .engine import ModelRun


def scored_counts(recs):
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
    return done


def main():
    run_log = Path(sys.argv[1])
    run_cfg = yaml.safe_load((REPO_ROOT / "config/run_config.yaml").read_text(encoding="utf-8"))
    models = yaml.safe_load((REPO_ROOT / "config/models.yaml").read_text(encoding="utf-8"))
    bench = load_bench(run_cfg)
    reported = set()
    planned = {}
    n_filter = len(bench["questions"]) * 2
    while True:
        for s, m in models["models"].items():
            log = REPO_ROOT / "outputs" / "raw" / f"{run_cfg['run_name']}_{s}.jsonl"
            try:
                recs = read_log(log)
            except RuntimeError:
                continue       # partially written last line; try again next poll
            filt = sum(1 for r in recs if r.get("phase") == "v6:filter" and not r.get("error"))
            if filt < n_filter:
                continue
            if s not in planned:
                run = ModelRun(s, m, models["judges"][m["judge"]], run_cfg, bench, log, sdk=object())
                run.compute_survivors()
                planned[s] = {}
                for _, cids in PHASES:
                    for cid in cids:
                        if m.get("conditions_only") is not None and cid not in m["conditions_only"]:
                            continue
                        if not run.supported(cid)[0]:
                            continue
                        ts = run.condition_tasks(cid)
                        for t in ts:
                            t.close()
                        planned[s][cid] = len(ts)
                print(f"{s} filter complete: {len(run.survivors)} of {len(bench['questions'])} questions survive",
                      flush=True)
            done = scored_counts(recs)
            spend = sum((r.get("cost_usd") or 0) for r in recs)
            for cid, n in planned[s].items():
                if (s, cid) not in reported and done[cid] >= n:
                    reported.add((s, cid))
                    print(f"{s} {cid} complete ({done[cid]}/{n} scored calls); {s} spend ${spend:.2f}", flush=True)
        text = run_log.read_text(encoding="utf-8", errors="replace") if run_log.exists() else ""
        tail = text[-20000:]
        for marker in ("STOPPED", "Traceback", "deadline reached"):
            for line in tail.splitlines():
                if marker in line and ("marker", line) not in reported:
                    reported.add(("marker", line))
                    print(f"RUN: {line.strip()[:200]}", flush=True)
        if "[aggregate] wrote" in tail or "[progress] wrote" in tail:
            print("RUN: data collection and reports finished", flush=True)
            return
        time.sleep(30)


if __name__ == "__main__":
    main()
