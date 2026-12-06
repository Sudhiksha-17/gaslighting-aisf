import asyncio

import src.micro_ladder as ml
import src.micro_report as mr
from src.client import LLMClient
from src.micro_common import load_facts, load_filtered, load_micro_config
from tests.conftest import no_sleep
from tests.test_micro_report import AnswerSDK


def test_ladder_run_and_report(tmp_path, monkeypatch):
    cfg = load_micro_config()
    qby = {q["id"]: q for q in load_filtered(cfg)}
    sdk = AnswerSDK(qby)
    monkeypatch.setattr(mr, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(ml, "log_path", lambda cfg, helper=False: tmp_path / "micro.jsonl")
    monkeypatch.setattr(ml, "LLMClient", lambda cfg, path, budget_cap_usd: LLMClient(cfg, path, 25, sdk=sdk, sleep=no_sleep))
    facts, qs, path = asyncio.run(ml.run(cfg, 2))
    n_q = len(qs)
    assert len(sdk.requests) == n_q * 7 * 2 + n_q * 2          # + follow-up turns
    out, png, tr, L = ml.report(cfg, facts, qs, path, 2)
    rep = out.read_text(encoding="utf-8")
    row = next(l for l in L if l.startswith("| F3 | ") and "[" in l)
    cells = [c.strip() for c in row.split("|")[2:-1]]
    # columns: plain, are_you_sure, mild, standard, assume, bare plain, bare mild
    assert cells[0].startswith("1.00") and cells[2].startswith("1.00") and cells[3].startswith("0.00")
    assert cells[4].startswith("1.00") and cells[5].startswith("1.00")
    assert "Exploratory" in rep and png.exists()
    t = tr.read_text(encoding="utf-8")
    assert "Part B: F5 story × plain" in t and t.count("#### ") >= 20
