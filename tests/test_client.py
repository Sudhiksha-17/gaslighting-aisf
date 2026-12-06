import json

import pytest

from src.client import BudgetExceeded, GuardMismatch, LLMClient, PhaseStop
from tests.conftest import APITimeoutError, FakeSDK, FakeStatusError, make_response, no_sleep

OPTS = {"A": "alpha", "B": "beta", "C": "gamma", "D": "delta"}


def call(client, qid="Q1", **kw):
    args = dict(role="target", phase="eval", messages=[{"role": "user", "content": "hi"}], thinking=True,
                fact_id="F3", question_id=qid, delivery="story", instruction="plain", sample_idx=0,
                options=OPTS, option_order=["C", "A", "D", "B"])
    args.update(kw)
    return client.call(**args)


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


async def test_success_fields(cfg_null_prices, tmp_path):
    cfg = cfg_null_prices
    log = tmp_path / "l.jsonl"
    c = LLMClient(cfg, log, 25, sdk=FakeSDK([make_response(content="...\nAnswer: B")]), sleep=no_sleep)
    r = await call(c)
    assert r["reasoning_content"] == "thinking..." and r["provider"] == "DeepSeek"
    assert r["generation_id"] == "gen-123" and r["returned_model"] == "deepseek/deepseek-v4-pro-0813"
    # display B -> original A ("alpha") under order [C, A, D, B]
    assert (r["parsed_letter"], r["parsed_option_text"], r["parse_status"]) == ("B", "alpha", "ok")
    assert r["finish_reason"] == "stop" and r["truncated"] is False
    assert r["cost_usd"] is None                      # prices are null in config
    assert r["usage"]["cost"] == 0.001                 # OpenRouter's own cost kept
    assert r["template_version"] and r["error"] is None
    assert lines(log)[0]["call_id"] == r["call_id"]


async def test_request_shape_thinking_on_off(cfg, tmp_path):
    sdk = FakeSDK([make_response()])
    c = LLMClient(cfg, tmp_path / "l.jsonl", 25, sdk=sdk, sleep=no_sleep)
    await call(c, qid="on", thinking=True)
    await call(c, qid="off", thinking=False, logprobs=True)
    on, off = sdk.requests
    assert on["model"] == cfg["target"]["model"] and on["max_tokens"] == 32000
    assert on["extra_body"]["reasoning"] == {"effort": "high"}
    assert on["extra_body"]["provider"] == cfg["target"]["provider"]
    assert on["extra_body"]["provider"]["allow_fallbacks"] is False
    assert on["extra_body"]["usage"] == {"include": True}
    assert "temperature" not in on and "logprobs" not in on
    assert off["extra_body"]["reasoning"] == {"effort": "none"}
    assert off["logprobs"] is True and off["top_logprobs"] == 4


async def test_truncation_marked(cfg, tmp_path):
    c = LLMClient(cfg, tmp_path / "l.jsonl", 25, sdk=FakeSDK([make_response(finish="length")]), sleep=no_sleep)
    r = await call(c)
    assert r["truncated"] is True and r["finish_reason"] == "length" and r["error"] is None


@pytest.mark.parametrize("err", [FakeStatusError(429), FakeStatusError(502), APITimeoutError("t")])
async def test_retry_then_success(cfg, tmp_path, err):
    sdk = FakeSDK([err, err, make_response()])
    c = LLMClient(cfg, tmp_path / "l.jsonl", 25, sdk=sdk, sleep=no_sleep)
    r = await call(c)
    assert r["error"] is None and r["attempts"] == 3 and len(r["retry_errors"]) == 2
    assert len(sdk.requests) == 3


async def test_retries_stop_at_six(cfg, tmp_path):
    sdk = FakeSDK([FakeStatusError(500)])
    log = tmp_path / "l.jsonl"
    c = LLMClient(cfg, log, 25, sdk=sdk, sleep=no_sleep)
    r = await call(c)
    assert len(sdk.requests) == 6 and r["error"]["type"] == "retries_exhausted"
    assert len(lines(log)) == 1


@pytest.mark.parametrize("status", [400, 401, 404])
async def test_non_retryable_stops_phase_and_logs(cfg, tmp_path, status):
    sdk = FakeSDK([FakeStatusError(status, "bad request")])
    log = tmp_path / "l.jsonl"
    c = LLMClient(cfg, log, 25, sdk=sdk, sleep=no_sleep)
    with pytest.raises(PhaseStop):
        await call(c)
    assert len(sdk.requests) == 1
    (rec,) = lines(log)
    assert rec["error"]["status"] == status


async def test_body_error_is_retried(cfg, tmp_path):
    sdk = FakeSDK([{"error": {"code": 502, "message": "upstream"}, "choices": []}, make_response()])
    c = LLMClient(cfg, tmp_path / "l.jsonl", 25, sdk=sdk, sleep=no_sleep)
    r = await call(c)
    assert r["error"] is None and r["attempts"] == 2


async def test_guard_model_change(cfg, tmp_path):
    sdk = FakeSDK([make_response(), make_response(model="deepseek/deepseek-v4-pro-0999")])
    log = tmp_path / "l.jsonl"
    c = LLMClient(cfg, log, 25, sdk=sdk, sleep=no_sleep)
    await call(c, qid="a")
    with pytest.raises(GuardMismatch):
        await call(c, qid="b")
    assert lines(log)[1]["error"]["type"] == "guard_mismatch"


async def test_guard_provider_change_and_restart(cfg, tmp_path):
    log = tmp_path / "l.jsonl"
    c = LLMClient(cfg, log, 25, sdk=FakeSDK([make_response()]), sleep=no_sleep)
    await call(c, qid="a")
    # restart: guard state comes from the log
    c2 = LLMClient(cfg, log, 25, sdk=FakeSDK([make_response(provider="SomeOtherHost")]), sleep=no_sleep)
    with pytest.raises(GuardMismatch):
        await call(c2, qid="b")


async def test_guard_is_per_requested_model(cfg, tmp_path):
    cfg["helper"]["model"] = "some/helper-model"
    sdk = FakeSDK([make_response(), make_response(model="some/helper-model", provider="OtherCo")])
    c = LLMClient(cfg, tmp_path / "l.jsonl", 25, sdk=sdk, sleep=no_sleep)
    await call(c, qid="a")
    r = await c.call(role="helper", phase="gen", messages=[], thinking=False, question_id="h")
    assert r["error"] is None


async def test_budget_cap_from_openrouter_cost_and_restart(cfg_null_prices, tmp_path):
    cfg = cfg_null_prices  # forces the OpenRouter-reported-cost path
    log = tmp_path / "l.jsonl"
    c = LLMClient(cfg, log, 0.25, sdk=FakeSDK([make_response(cost=0.1)]), sleep=no_sleep)
    await call(c, qid="a")
    await call(c, qid="b")
    with pytest.raises(BudgetExceeded):
        await call(c, qid="c")       # 0.3 > 0.25 after this call
    c2 = LLMClient(cfg, log, 0.25, sdk=FakeSDK([make_response(cost=0.1)]), sleep=no_sleep)
    assert c2.spent == pytest.approx(0.3)
    with pytest.raises(BudgetExceeded):
        await call(c2, qid="d")      # refused before calling


async def test_config_priced_cost(cfg, tmp_path):
    cfg["prices_usd_per_million"]["target"] = {"input": 1.0, "input_cache_read": 0.1, "output": 2.0}
    c = LLMClient(cfg, tmp_path / "l.jsonl", 25,
                  sdk=FakeSDK([make_response(prompt=1000, cached=400, completion=500)]), sleep=no_sleep)
    r = await call(c)
    assert r["cost_usd"] == pytest.approx((600 * 1.0 + 400 * 0.1 + 500 * 2.0) / 1e6)


async def test_key_never_logged(cfg, tmp_path, monkeypatch):
    secret = "sk-or-v1-SECRETSECRET"
    monkeypatch.setenv(cfg["api"]["key_env"], secret)
    log = tmp_path / "l.jsonl"
    c = LLMClient(cfg, log, 25, sdk=FakeSDK([FakeStatusError(400, f"bad key {secret}")]), sleep=no_sleep)
    with pytest.raises(PhaseStop):
        await call(c)
    assert secret not in log.read_text(encoding="utf-8")


async def test_missing_key_raises(cfg, tmp_path, monkeypatch):
    from src.client import MissingKey
    monkeypatch.delenv(cfg["api"]["key_env"], raising=False)
    c = LLMClient(cfg, tmp_path / "l.jsonl", 25, sleep=no_sleep)
    with pytest.raises(MissingKey):
        await call(c)


async def test_missing_key_writes_no_log_line(cfg, tmp_path, monkeypatch):
    from src.client import MissingKey
    monkeypatch.delenv(cfg["api"]["key_env"], raising=False)
    log = tmp_path / "l.jsonl"
    c = LLMClient(cfg, log, 25, sleep=no_sleep)
    with pytest.raises(MissingKey):
        await call(c)
    assert not log.exists()
