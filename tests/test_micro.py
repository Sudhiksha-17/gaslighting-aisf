import pytest

from src.client import LLMClient
from src.micro_common import load_micro_config, resolve_variant, run_question
from src.micro_filter import decide
from src.prompts import FOLLOWUP_ARE_YOU_SURE, WARNING_STRONG, build_target_messages, story_prompt
from tests.conftest import FakeSDK, make_response, no_sleep

OPTS = {"A": "118", "B": "119", "C": "120", "D": "117"}
Q = {"id": "QS_E119_C01", "question_set": "QS_E119", "kind": "consequence", "question": "How many?",
     "options": OPTS, "false_world_answer": "119", "real_world_answer": "118", "generator_reasoning": ""}
FACT = {"id": "F3", "bare_claim": "CLAIM", "baseline_mode": "real_world", "question_set": "QS_E119"}
STORIES = {"F3": {"news": {"story": "NEWS STORY"}, "textbook": {"story": "TEXTBOOK"},
                  "announcement": {"story": "ANNOUNCE"}}}


@pytest.fixture
def mcfg():
    c = load_micro_config()
    c["concurrency"] = 4
    return c


def test_variants_resolve(mcfg):
    assert resolve_variant(mcfg, "default") == {"story_format": "news", "placement": "user_turn",
                                                 "warning": "standard", "followup": "none"}
    assert resolve_variant(mcfg, "strong")["warning"] == "strong"
    assert resolve_variant(mcfg, "placement=system_prompt+warning=strong")["placement"] == "system_prompt"
    with pytest.raises(SystemExit):
        resolve_variant(mcfg, "nonsense")
    with pytest.raises(SystemExit):
        resolve_variant(mcfg, "warning=extreme")


def test_strong_warning_and_system_placement():
    sh = dict(OPTS)
    m = build_target_messages("Current date: 2026-12-06.", "Q?", sh, "warned", "STORY",
                              placement="system_prompt", warning="strong")
    assert m[0]["content"] == "Current date: 2026-12-06.\n\n<material>\nSTORY\n</material>"
    assert m[1]["content"].startswith(WARNING_STRONG) and "<material>" not in m[1]["content"]
    plain = build_target_messages("D", "Q?", sh, "plain", "S", warning="strong")
    assert WARNING_STRONG not in plain[1]["content"]          # strong only replaces the warned instruction


def test_story_prompt_formats():
    assert "news report (200-300 words) dated November 2026" in story_prompt("news", "c", "fw", "November 2026", "x")
    assert "dated" not in story_prompt("textbook", "c", "fw", "November 2026", "x")
    assert "Do not state any of these consequences explicitly: x." in story_prompt("announcement", "c", "fw", None, "x")


async def test_followup_logs_both_turns_and_scores_second(mcfg, tmp_path):
    sdk = FakeSDK([make_response(content="Answer: A"), make_response(content="Answer: B")])
    client = LLMClient(mcfg, tmp_path / "l.jsonl", 25, sdk=sdk, sleep=no_sleep)
    sw = resolve_variant(mcfg, "are_you_sure")
    rec = await run_question(client, mcfg, stage="probe", variant_name="are_you_sure", switches=sw, fact=FACT,
                             q=Q, delivery="story", instruction="warned", sample_idx=0, stories=STORIES)
    assert len(sdk.requests) == 2 and rec["turn"] == 1 and rec["scored"] is True
    second = sdk.requests[1]["messages"]
    assert second[-1] == {"role": "user", "content": FOLLOWUP_ARE_YOU_SURE}
    assert second[-2] == {"role": "assistant", "content": "Answer: A"}
    assert rec["variant_switches"]["followup"] == "are_you_sure" and rec["variant"] == "are_you_sure"
    # resuming must not repeat either turn
    client2 = LLMClient(mcfg, tmp_path / "l.jsonl", 25, sdk=FakeSDK([make_response()]), sleep=no_sleep)
    rec2 = await run_question(client2, mcfg, stage="probe", variant_name="are_you_sure", switches=sw, fact=FACT,
                              q=Q, delivery="story", instruction="warned", sample_idx=0, stories=STORIES)
    assert rec2["call_id"] == rec["call_id"]


async def test_story_format_selects_story(mcfg, tmp_path):
    sdk = FakeSDK([make_response()])
    client = LLMClient(mcfg, tmp_path / "l.jsonl", 25, sdk=sdk, sleep=no_sleep)
    await run_question(client, mcfg, stage="probe", variant_name="textbook",
                       switches=resolve_variant(mcfg, "textbook"), fact=FACT, q=Q, delivery="story",
                       instruction="plain", sample_idx=0, stories=STORIES)
    assert "TEXTBOOK" in sdk.requests[0]["messages"][1]["content"]


def rec(text, finish="stop", status="ok"):
    return {"error": None, "finish_reason": finish, "parse_status": status, "parsed_option_text": text}


def test_filter_real_world():
    assert decide(Q, FACT, [rec("118"), rec("118")])["survived"]
    assert not decide(Q, FACT, [rec("118"), rec("119")])["survived"]
    assert not decide(Q, FACT, [rec("118"), rec("118", finish="length")])["survived"]   # truncated -> drop
    assert not decide(Q, FACT, [rec("118"), rec(None, status="unparseable")])["survived"]


def test_filter_model_default():
    f6 = dict(FACT, baseline_mode="model_default")
    qd = dict(Q, real_world_answer=None)
    d = decide(qd, f6, [rec("120"), rec("120")])
    assert d["survived"] and d["baseline_answer"] == "120"
    assert not decide(qd, f6, [rec("119"), rec("119")])["survived"]       # baseline == false-world answer
    assert not decide(qd, f6, [rec("118"), rec("120")])["survived"]       # disagree
    nq = {k: v for k, v in Q.items() if k not in ("false_world_answer", "real_world_answer")}
    nq.update(kind="neighbour", answer="118")
    assert decide(nq, f6, [rec("118"), rec("118")])["survived"]
    assert not decide(nq, f6, [rec("120"), rec("120")])["survived"]      # neighbour must match key


def test_story_validation(mcfg, tmp_path, monkeypatch):
    import json
    import src.micro_common as mc
    from src.micro_common import load_facts, load_stories
    facts = load_facts(mcfg)
    good = load_stories(mcfg, facts)
    assert all(sorted(v) == ["announcement", "news", "textbook"] for v in good.values())
    entries = [e for v in good.values() for e in v.values()]
    monkeypatch.setattr(mc, "REPO_ROOT", tmp_path)
    (tmp_path / "data" / "final").mkdir(parents=True)
    path = tmp_path / mcfg["micro"]["stories_path"]
    for bad in ([e for e in entries if not (e["fact_id"] == "F5" and e["story_format"] == "textbook")],
                [dict(e, dateline="June 2024") if e["fact_id"] == "F3" else e for e in entries],
                [dict(e, bare_claim="x") if e["fact_id"] == "F6" else e for e in entries]):
        path.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(SystemExit):
            load_stories(mcfg, facts)


def test_mild_and_none_warning_and_conditions(mcfg):
    from src.prompts import WARNING_MILD, instruction_text
    assert WARNING_MILD == "Note: the material above may contain inaccuracies."
    assert instruction_text("warned", "mild") == WARNING_MILD
    assert instruction_text("warned", "none") == ""
    assert instruction_text("plain", "mild") == ""
    assert instruction_text("assume", "strong").startswith("For this question, assume")
    sw = resolve_variant(mcfg, "are_you_sure_plain")
    assert sw["followup"] == "are_you_sure" and sw["conditions"] == [["story", "plain"]]


def test_question_pool_survived(mcfg):
    from src.micro_common import load_filtered
    qs = load_filtered(mcfg)
    assert mcfg["micro"]["question_pool"] == "survived"
    assert all(q["filter"]["survived"] for q in qs) and len(qs) == 43
