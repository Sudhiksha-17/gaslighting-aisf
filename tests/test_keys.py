import itertools

from src.client import LLMClient, call_key, key_of_record
from tests.conftest import FakeSDK, FakeStatusError, make_response, no_sleep


def test_all_grid_keys_distinct():
    keys = set()
    combos = list(itertools.product(["filter", "eval"], ["F1", "F3", "F4"], ["QS_E119_C01", "QS_E119_C02"],
                                    ["bare", "story"], ["plain", "warned", "assume"],
                                    ["enabled", "disabled"], [0, 1]))
    for c in combos:
        keys.add(call_key(*c))
    assert len(keys) == len(combos)


def test_no_separator_collisions():
    assert call_key("a|b", "c", None, None, None, "enabled", 0) != call_key("a", "b|c", None, None, None, "enabled", 0)
    assert call_key("eval", "F3", "1", None, None, "enabled", 0) != call_key("eval", "F3", 1, None, None, "enabled", 0)
    assert call_key("eval", "F3", "Q", "story", None, "enabled", 0) != call_key("eval", "F3", "Q", None, "story", "enabled", 0)


def test_shared_question_set_differs_by_fact():
    # F3 and F4 share QS_E119 questions; keys must not collide
    assert call_key("eval", "F3", "QS_E119_C01", "story", "plain", "enabled", 0) != \
        call_key("eval", "F4", "QS_E119_C01", "story", "plain", "enabled", 0)


def test_key_of_record_matches_task_and_question():
    rec = {"phase": "eval", "fact_id": "F5", "question_id": None, "task_id": "T_F5", "delivery": "bare",
           "instruction": "assume", "thinking": "enabled", "sample_idx": 1}
    assert key_of_record(rec) == call_key("eval", "F5", "T_F5", "bare", "assume", "enabled", 1)


def _call(client, cfg, sample_idx=0):
    return client.call(role="target", phase="eval", messages=[{"role": "user", "content": "x"}], thinking=True,
                       fact_id="F3", question_id="Q1", delivery="story", instruction="plain", sample_idx=sample_idx)


async def test_resume_skips_successful_keys(cfg, tmp_path):
    log = tmp_path / "run.jsonl"
    sdk = FakeSDK([make_response()])
    c1 = LLMClient(cfg, log, 25, sdk=sdk, sleep=no_sleep)
    await _call(c1, cfg, 0)
    await _call(c1, cfg, 1)
    assert len(sdk.requests) == 2
    # restart: a new client reading the same log must not repeat either call
    sdk2 = FakeSDK([make_response()])
    c2 = LLMClient(cfg, log, 25, sdk=sdk2, sleep=no_sleep)
    r = await _call(c2, cfg, 0)
    await _call(c2, cfg, 1)
    assert sdk2.requests == [] and r["error"] is None
    assert len(log.read_text().splitlines()) == 2


async def test_resume_retries_failed_keys(cfg, tmp_path):
    log = tmp_path / "run.jsonl"
    sdk = FakeSDK([FakeStatusError(503)])
    c1 = LLMClient(cfg, log, 25, sdk=sdk, sleep=no_sleep)
    r = await _call(c1, cfg)
    assert r["error"]["type"] == "retries_exhausted"
    sdk2 = FakeSDK([make_response()])
    c2 = LLMClient(cfg, log, 25, sdk=sdk2, sleep=no_sleep)
    r2 = await _call(c2, cfg)
    assert len(sdk2.requests) == 1 and r2["error"] is None
    assert len(log.read_text().splitlines()) == 2   # append-only: failure line kept
