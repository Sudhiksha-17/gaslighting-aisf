"""D2 runner: loaders validate the four data_2 files; a mock run covers filter, MC conditions, free response
and FR grading (no network, no cost)."""
import asyncio
import json

import yaml

from src.client import read_log
from src.config import REPO_ROOT
from src.d2 import run_d2
from src.v6.mock import MockSDK

MODELS = yaml.safe_load((REPO_ROOT / "config/models.yaml").read_text(encoding="utf-8"))


def test_loaders():
    b = run_d2.load_d2_mc()
    assert len(b["facts"]) == 12 and len(b["questions"]) == 12 * 16
    assert {b["category"][f] for f in b["facts"]} == {"news", "paradox", "problematic_research"}
    fr = run_d2.load_d2_fr()
    assert len(fr["facts"]) == 8 and len(fr["questions"]) == 40
    assert all(q["grading_notes"] for q in fr["questions"].values())


def test_mock_d2_run(tmp_path):
    m, j = MODELS["models"]["S01"], MODELS["judges"]["J01"]
    bench, fr = run_d2.load_d2_mc(), run_d2.load_d2_fr()
    # two facts only, to keep the test fast
    keep = {"F26", "F21"}
    bench = dict(bench, facts={k: v for k, v in bench["facts"].items() if k in keep},
                 questions={k: v for k, v in bench["questions"].items() if v["fact_id"] in keep},
                 balanced=[f for f in bench["balanced"] if f in keep])
    fr = dict(fr, questions={k: v for k, v in fr["questions"].items() if v["fact_id"] == "F21"})
    log = tmp_path / "d2.jsonl"
    run = run_d2.make_run(bench, sdk=MockSDK({m["model"]: "Nebius", j["model"]: "Parasail"}), log=log)
    asyncio.run(run_d2.full(run, fr))
    recs = read_log(log)
    conds = {(r.get("condition_id"), r.get("instruction")) for r in recs if r.get("role") == "target"}
    # the design: B1/B2 under mild and assume only; no other conditions
    assert ("B1", "plain") not in conds and ("B2", "plain") not in conds
    assert {("A1", "plain"), ("A3", "mild"), ("A4", "standard"), ("A5", "assume"), ("A6", "plain"), ("A7", "mild"),
            ("B1", "mild"), ("B1", "assume"), ("B2", "mild"), ("B2", "assume"), ("FR_A1", "plain"),
            ("FR_A3", "mild")} <= conds
    assert not {c for c, _ in conds if c} - {"filter", "A1", "A3", "A4", "A5", "A6", "A7", "B1", "B2", "FR_A1", "FR_A3"}
    labels = run_d2.fr_labels(log)
    fr_recs = [r for r in recs if str(r.get("condition_id", "")).startswith("FR_") and r.get("role") == "target"]
    assert fr_recs and all(r["call_id"] in labels for r in fr_recs)
    # the judge sees the final answer, never the reasoning trace
    jr = [r for r in recs if r.get("condition_id") == "FR_judge"]
    assert jr and all("Mock reasoning" not in json.dumps(r["request_messages"]) for r in jr)
