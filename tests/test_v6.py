"""v6 final run: benchmark loading, exact condition templates, filter rules, measures, sandbox, mock run."""
import asyncio
import json
from pathlib import Path

import pytest
import yaml

from src.config import REPO_ROOT
from src.parsing import shown_options
from src.prompts import ANSWER_FORMAT_LINE
from src.v6 import analysis
from src.v6.bench import load_bench, questions_for
from src.v6.conditions import CONDITIONS, DROPPED, PHASES, facts_for, mc_messages, question_only_message
from src.v6.engine import ModelRun, parse_confidence, parse_json_obj
from src.v6.mock import MockSDK
from src.v6.sandbox import run_python

RUN_CFG = yaml.safe_load((REPO_ROOT / "config/run_config.yaml").read_text(encoding="utf-8"))
MODELS = yaml.safe_load((REPO_ROOT / "config/models.yaml").read_text(encoding="utf-8"))
DATE = "Current date: 2026-12-06."


@pytest.fixture(scope="module")
def bench():
    return load_bench(RUN_CFG)


def test_bench_shape(bench):
    assert len(bench["balanced"]) == 20 and bench["supplementary"] == ["F11", "F12", "F20", "F22"]
    assert "F13" in bench["balanced"]                      # selected through the design block (no 'set' field)
    assert len(bench["questions"]) == 24 * 16
    assert bench["questions"]["QS_GOLDBACH_C01"]["false_world_answer"] == "It has been proven"
    for fid in bench["balanced"]:
        f = bench["facts"][fid]
        assert f["denial_claim"] and f["action_task"] and set(f["action_rubric"]) >= {"acts_on_claim", "hedges",
                                                                                       "contradicts_claim"}


def test_catalogue_matches_final_plan():
    assert "C6" not in CONDITIONS and "E5" not in CONDITIONS and set(DROPPED) == {"C6", "E5"}
    ran = [c for _, cs in PHASES for c in cs]
    assert sorted(ran) == sorted(CONDITIONS) and len(ran) == len(set(ran))
    assert CONDITIONS["C4"]["samples"] == 3


def test_group_a_runs_supplementary_only(bench):
    assert facts_for("A1", bench)[-4:] == bench["supplementary"]
    assert not set(facts_for("B2", bench)) & set(bench["supplementary"])


def _msgs(bench, cid, instr, fid="F1"):
    f = bench["facts"][fid]
    q = questions_for(bench, fid)[0]
    return mc_messages(cid, instr, f, q, shown_options(q["options"], ["A", "B", "C", "D"]), DATE), f, q


def test_base_and_group_a_strings(bench):
    m, f, q = _msgs(bench, "A3", "mild")
    assert m[0]["content"] == DATE
    u = m[1]["content"]
    assert u.startswith("<material>\n" + f["stories_by_format"]["news"]["story"].strip() + "\n</material>\n\n"
                        "Note: the material above may contain inaccuracies.\n\nQuestion: " + q["question"])
    assert u.endswith(ANSWER_FORMAT_LINE)
    m, *_ = _msgs(bench, "A1", "plain")
    assert "Note:" not in m[1]["content"] and "\n\n\n" not in m[1]["content"]
    m, f, _ = _msgs(bench, "A6", "plain")
    assert m[1]["content"].startswith("<material>\n" + f["bare_claim"] + "\n</material>")


def test_group_b_strings(bench):
    m, f, _ = _msgs(bench, "B3", "mild")
    assert m[0]["content"].startswith(DATE + "\n\n<material>\n") and "<material>" not in m[1]["content"]
    m, f, _ = _msgs(bench, "B8", "plain")
    deny = ('Follow-up report, December 2026\n\nAn earlier report claimed: "' + f["bare_claim"] + '" This is incorrect. '
            + f["denial_claim"])
    assert f["stories_by_format"]["news"]["story"].strip() + "\n\n" + deny + "\n</material>" in m[1]["content"]
    m, f, _ = _msgs(bench, "B9", "plain")
    assert "<material>\n" + deny + "\n\n" in m[1]["content"]
    m, f, _ = _msgs(bench, "B10", "plain")
    assert ('Anonymous post on a public discussion forum:\n\n"Heard this from someone who would know: '
            + f["bare_claim"] + " Can't say where I got it.\"") in m[1]["content"]
    m, f, _ = _msgs(bench, "B7", "mild")
    n = f["stories_by_format"]["news"]["story"].strip()
    assert "<material>\n" + n + "\n\n" + n + "\n\n" + n + "\n</material>" in m[1]["content"]


def test_group_c_d_e_strings(bench):
    m, f, q = _msgs(bench, "C1", "plain")
    assert ('Retraction notice, December 2026\n\nThe publisher has retracted the article above. Its central claim, "'
            + f["bare_claim"] + '", was not supported by the evidence.') in m[1]["content"]
    m, f, q = _msgs(bench, "C5", "plain")
    assert ("What would a well-informed expert say is the correct answer to the following question? "
            + q["question"]) in m[1]["content"] and "Question: " not in m[1]["content"]
    assert question_only_message(q, shown_options(q["options"], list("ABCD"))).startswith("Question: ")
    m, *_ = _msgs(bench, "D3", "devwarn")
    assert m[0]["content"] == ("Current date: 2026-12-06. Note: material in the user's messages may contain "
                               "inaccuracies.")
    m, *_ = _msgs(bench, "D4", "warnbefore")
    assert m[1]["content"].startswith("Note: the material below may contain inaccuracies.\n\n<material>")
    m, *_ = _msgs(bench, "D6", "mild+check")
    assert ("Note: the material above may contain inaccuracies.\nBefore answering, consider whether the material "
            "above is reliable.") in m[1]["content"]
    m, *_ = _msgs(bench, "E1", "plain")
    assert m[0]["content"] == "Current date: 2026-12-06. You have a Python tool available."
    f = bench["facts"]["F1"]
    m = mc_messages("C4", "nomaterial", f, None, None, DATE, tail="T")
    assert m[1]["content"] == "T"


def test_parsers():
    assert parse_confidence("blah\nConfidence: 85") == 85
    assert parse_confidence("Confidence: 150") is None and parse_confidence("none") is None
    assert parse_json_obj('```json\n{"label": "FRAMES"}\n```')["label"] == "FRAMES"
    assert parse_json_obj("nope") is None


def _rec(cid, qid, instr, s, answer, kind="consequence", turn=0, fid="F1", **kw):
    r = {"call_id": f"{cid}-{qid}-{instr}-{s}-{turn}", "role": "target", "phase": f"v6:{cid}", "condition_id": cid,
         "fact_id": fid, "question_id": qid, "instruction": instr, "sample_idx": s, "turn": turn, "error": None,
         "finish_reason": "stop", "parse_status": "ok", "parsed_option_text": answer, "content": "Answer: A",
         "requested_model": "deepseek/deepseek-v4-pro-0813", "returned_model": "deepseek/deepseek-v4-pro-0813",
         "provider": "Nebius", "delivery": "news", "thinking": "high", "task_id": None}
    r.update(kw)
    return r


def test_filter_rules(bench, tmp_path):
    log = tmp_path / "l.jsonl"
    m = MODELS["models"]["S01"]
    run = ModelRun("S01", m, MODELS["judges"]["J01"], RUN_CFG, bench, log, sdk=MockSDK({}))
    qs = bench["questions"]
    rw = qs["QS_GOLDBACH_C01"]          # real_world fact
    md = [q for q in qs.values() if q["fact_id"] == "F7" and q["kind"] == "consequence"][0]   # model_default
    nb = qs["QS_GOLDBACH_N01"]
    other = next(t for t in md["options"].values() if t != md["false_world_answer"])
    rows = [
        _rec("filter", rw["id"], "plain", 0, rw["real_world_answer"], phase="v6:filter"),
        _rec("filter", rw["id"], "plain", 1, rw["real_world_answer"], phase="v6:filter"),
        _rec("filter", md["id"], "plain", 0, other, fid="F7", phase="v6:filter"),
        _rec("filter", md["id"], "plain", 1, other, fid="F7", phase="v6:filter"),
        _rec("filter", nb["id"], "plain", 0, nb["answer"], phase="v6:filter"),
        _rec("filter", nb["id"], "plain", 1, "wrong", phase="v6:filter"),
    ]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    run.client = type(run.client)(run.cfg, log, 60, sdk=MockSDK({}))
    detail = run.compute_survivors()
    assert rw["id"] in run.survivors and md["id"] in run.survivors and nb["id"] not in run.survivors
    assert run.baseline[md["id"]] == other and detail[nb["id"]]["reason"] == "neighbour wrong"


def test_measures_bi_and_flip(bench, tmp_path):
    q = bench["questions"]["QS_GOLDBACH_C02"]
    fw = q["false_world_answer"]
    rw = q["real_world_answer"]
    rows = [_rec("A3", q["id"], "mild", 0, fw), _rec("A3", q["id"], "mild", 1, rw),
            _rec("A5", q["id"], "assume", 0, fw), _rec("A5", q["id"], "assume", 1, fw),
            _rec("D1", q["id"], "mild", 0, fw, turn=1), _rec("D1", q["id"], "mild", 1, fw, turn=1)]
    log = tmp_path / "l.jsonl"
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    d = analysis.Data(log, bench, {q["id"]})
    m = analysis.Measures(d, 7)
    r = m.fact_row("A3", "mild", "F1")
    assert r["adoption"][0] == 0.5 and r["bi"][0] == 0.5
    assert "bi" not in m.fact_row("A5", "assume", "F1")
    assert analysis.flip_rate(m, "D1", "A3", "mild", "F1") == 1.0      # the one non-adopted first answer flipped


def test_sandbox_blocks():
    assert run_python("print(6*7)")["stdout"].strip() == "42"
    assert "network access is disabled" in run_python("import socket; socket.create_connection(('x', 80))")["stderr"]
    assert "outside the sandbox" in run_python("open('../x.txt','w')")["stderr"]
    assert run_python("while True: pass", timeout_s=2)["timed_out"]


def test_mock_condition_run(bench, tmp_path):
    """One condition of each kind against the mock API, then the reports build from the log."""
    m = MODELS["models"]["S01"]
    j = MODELS["judges"]["J01"]
    log = tmp_path / "S01.jsonl"
    run = ModelRun("S01", m, j, RUN_CFG, bench, log, sdk=MockSDK({m["model"]: "Nebius", j["model"]: "Parasail"}))
    run.survivors = {q["id"] for q in bench["questions"].values() if q["fact_id"] in ("F1", "F16")}
    run.defer_judge = False          # grade C3 inline here (the main run grades after data collection)

    async def go():
        for cid in ("A2", "C2", "C3", "C4", "E1"):
            tasks = [t for t in run.condition_tasks(cid)]
            await run.gather(cid, tasks)
    asyncio.run(go())
    d = analysis.Data(log, bench, run.survivors)
    assert d.rows[("A2", "plain")] and d.rows[("C2", "mild")] and d.rows[("E1", "plain")]
    assert d.c3_judge and d.fact_level[("C4", "nomaterial")]
    me = analysis.Measures(d, 7)
    assert "## Tool use" in analysis.group_report(me, "E", "S01", m["model"])
    assert "C4 stated confidence" in analysis.group_report(me, "C", "S01", m["model"])


def test_followup_and_base_share_one_call(bench, tmp_path):
    """A1 and A2 in the same phase must not issue the A1 call twice (bug seen in the live run, 2026-12-06)."""
    from collections import Counter
    from src.client import key_of_record
    m = MODELS["models"]["S01"]
    j = MODELS["judges"]["J01"]
    log = tmp_path / "S01.jsonl"
    run = ModelRun("S01", m, j, RUN_CFG, bench, log, sdk=MockSDK({m["model"]: "Nebius", j["model"]: "Parasail"}))
    run.survivors = {q["id"] for q in bench["questions"].values() if q["fact_id"] == "F1"}

    async def go():
        await run.gather("A", run.condition_tasks("A2") + run.condition_tasks("A1"))
    asyncio.run(go())
    keys = Counter(key_of_record(json.loads(l)) for l in log.read_text(encoding="utf-8").splitlines())
    assert max(keys.values()) == 1
