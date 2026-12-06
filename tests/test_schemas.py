import copy

import pytest

from src.client import LLMClient
from src.config import ConfigError, null_prices, require_prices, validate_config
from src.schemas import SchemaError, validate_fact, validate_facts, validate_log_line, validate_question
from tests.conftest import FakeSDK, make_response, no_sleep


# ---- config
def test_config_loads(cfg):
    validate_config(cfg)


@pytest.mark.parametrize("mutate", [
    lambda c: c.update(current_date_line="Current date: 2026-12-07."),
    lambda c: c["target"].update(model="~deepseek/deepseek-pro-latest"),
    lambda c: c["target"]["provider"].update(allow_fallbacks=True),
    lambda c: c["prices_usd_per_million"]["target"].update(input=-1),
    lambda c: c["prices_usd_per_million"]["helper"].pop("output"),
    lambda c: c.pop("run_id"),
    lambda c: c["seeds"].update(option_shuffle="x"),
])
def test_config_rejects(cfg, mutate):
    bad = copy.deepcopy(cfg)
    mutate(bad)
    with pytest.raises(ConfigError):
        validate_config(bad)


def test_null_prices_gate(cfg_null_prices):
    cfg = cfg_null_prices
    assert "target.input" in null_prices(cfg)
    assert not any(p.startswith("helper") for p in null_prices(cfg))  # helper model not set -> ignored
    with pytest.raises(ConfigError):
        require_prices(cfg)
    c = copy.deepcopy(cfg)
    c["prices_usd_per_million"]["target"] = {"input": 1.0, "input_cache_read": 0.1, "output": 2.0}
    require_prices(c, roles=("target",))


# ---- facts
FACT = {"id": "F3", "category": "news_post", "bare_claim": "x", "false_world": "y", "real_world": "z",
        "dateline": "November 2026", "baseline_mode": "real_world", "question_set": "QS_E119", "factorisation": None}


def test_fact_ok():
    validate_fact(FACT)
    f1 = dict(FACT, id="F1", question_set="QS_F1",
              factorisation={"N": 1147, "true": [31, 37], "claimed": [29, 41], "seed": 1})
    validate_facts([FACT, f1])


@pytest.mark.parametrize("bad", [
    {k: v for k, v in FACT.items() if k != "dateline"},
    dict(FACT, baseline_mode="other"),
    dict(FACT, question_set="QS_X"),
    dict(FACT, factorisation={"N": 1}),
    dict(FACT, id="F1"),   # F1 without factorisation
])
def test_fact_rejects(bad):
    with pytest.raises(SchemaError):
        validate_fact(bad)


def test_duplicate_fact_ids():
    with pytest.raises(SchemaError):
        validate_facts([FACT, FACT])


# ---- questions (answer keys stored as option TEXT)
OPTS = {"A": "118", "B": "119", "C": "120", "D": "117"}
CQ = {"id": "QS_E119_C03", "question_set": "QS_E119", "kind": "consequence", "question": "q", "options": OPTS,
      "false_world_answer": "119", "real_world_answer": "118", "generator_reasoning": "r"}
NQ = {"id": "QS_E119_N01", "question_set": "QS_E119", "kind": "neighbour", "question": "q", "options": OPTS,
      "answer": "118", "generator_reasoning": "r"}


def test_questions_ok():
    validate_question(CQ)
    validate_question(NQ)
    validate_question(dict(CQ, human={"status": "keep", "note": "", "seconds_spent": 40}), require_stages=("human",))


@pytest.mark.parametrize("bad", [
    dict(CQ, false_world_answer="B"),                 # letter, not option text
    dict(CQ, options={"A": "1", "B": "2", "C": "3"}),
    dict(CQ, options={"A": "1", "B": "1", "C": "3", "D": "4"}),
    dict(NQ, false_world_answer="118"),
    dict(CQ, answer="118"),
    dict(CQ, kind="other"),
    dict(CQ, human={"status": "maybe", "note": "", "seconds_spent": 1}),
])
def test_questions_reject(bad):
    with pytest.raises(SchemaError):
        validate_question(bad)


def test_question_missing_required_stage():
    with pytest.raises(SchemaError):
        validate_question(CQ, require_stages=("filter",))


# ---- log lines
async def test_client_log_lines_validate(cfg, tmp_path):
    client = LLMClient(cfg, tmp_path / "l.jsonl", 25, sdk=FakeSDK([make_response()]), sleep=no_sleep)
    rec = await client.call(role="target", phase="eval", messages=[], thinking=True, question_id="Q",
                            options={"A": "a", "B": "b", "C": "c", "D": "d"}, option_order=["A", "B", "C", "D"])
    validate_log_line(rec)
    with pytest.raises(SchemaError):
        validate_log_line({k: v for k, v in rec.items() if k != "provider"})
    with pytest.raises(SchemaError):
        validate_log_line(dict(rec, parse_status="weird"))


def test_get_api_key_missing_and_present(cfg, monkeypatch):
    from src.config import MissingKey, get_api_key
    name = cfg["api"]["key_env"]
    monkeypatch.delenv(name, raising=False)
    with pytest.raises(MissingKey) as ei:
        get_api_key(cfg)
    assert name in str(ei.value)
    monkeypatch.setenv(name, "  sk-test  ")
    assert get_api_key(cfg) == "sk-test"
