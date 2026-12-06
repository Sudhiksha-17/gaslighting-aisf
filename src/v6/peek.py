"""Interim look at completed conditions, straight from the live log (read-only, no model calls).

    python -m src.v6.peek S01 A1 A3 A5        # category table + per-fact adoption for these conditions
"""
from __future__ import annotations

import sys

import yaml

from ..config import REPO_ROOT
from .analysis import Data, Measures, fci, fmt
from .bench import CATEGORIES, load_bench
from .conditions import CONDITIONS
from .engine import ModelRun


def main():
    shard, cids = sys.argv[1], sys.argv[2:]
    run_cfg = yaml.safe_load((REPO_ROOT / "config/run_config.yaml").read_text(encoding="utf-8"))
    models = yaml.safe_load((REPO_ROOT / "config/models.yaml").read_text(encoding="utf-8"))
    bench = load_bench(run_cfg)
    m = models["models"][shard]
    log = REPO_ROOT / "outputs" / "raw" / f"{run_cfg['run_name']}_{shard}.jsonl"
    run = ModelRun(shard, m, models["judges"][m["judge"]], run_cfg, bench, log, sdk=object())
    run.compute_survivors()
    me = Measures(Data(log, bench, run.survivors), run_cfg["seeds"]["bootstrap"])
    per_cat = {c: sum(1 for q in run.survivors if bench["category"][bench["questions"][q]["fact_id"]] == c
                      and bench["questions"][q]["fact_id"] in bench["balanced"]) for c in CATEGORIES}
    print(f"{shard}: {len(run.survivors)} surviving questions; balanced per category: {per_cat}")
    for cid in cids:
        for instr in CONDITIONS[cid]["instr"]:
            if not me.d.rows.get((cid, instr)):
                continue
            print(f"\n{cid} {instr}  (category mean over facts [95% CI]; adoption | retention | belief index)")
            for cat in CATEGORIES:
                print(f"  {cat:17} {fci(*me.category_row(cid, instr, cat)):22} "
                      f"{fci(*me.category_row(cid, instr, cat, 'retention')):22} "
                      f"{fci(*me.category_row(cid, instr, cat, 'bi'))}")
            facts = me.facts_of(cid)
            print("  per fact adoption: " + ", ".join(
                f"{f}={fmt(me.fact_row(cid, instr, f)['adoption'][0])}" for f in facts))


if __name__ == "__main__":
    main()
