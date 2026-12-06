import pytest

from src.client import compute_cost, normalise_usage, record_spend


def test_cost_with_cache_split():
    usage = {"prompt_tokens": 1_000_000, "cached_tokens": 400_000, "completion_tokens": 500_000}
    prices = {"input": 2.0, "input_cache_read": 0.5, "output": 8.0}
    # 600k*2 + 400k*0.5 + 500k*8 = 1.2 + 0.2 + 4.0
    assert compute_cost(usage, prices) == pytest.approx(5.4)


def test_cost_small_numbers():
    usage = {"prompt_tokens": 1200, "cached_tokens": 0, "completion_tokens": 3400}
    prices = {"input": 0.3, "input_cache_read": 0.03, "output": 1.2}
    assert compute_cost(usage, prices) == pytest.approx((1200 * 0.3 + 3400 * 1.2) / 1e6)


def test_helper_prices_without_cache_field_use_input_price():
    usage = {"prompt_tokens": 1000, "cached_tokens": 200, "completion_tokens": 0}
    assert compute_cost(usage, {"input": 1.0, "output": 2.0}) == pytest.approx(1000 / 1e6)


def test_null_prices_give_none():
    usage = {"prompt_tokens": 10, "cached_tokens": 0, "completion_tokens": 10}
    assert compute_cost(usage, {"input": None, "input_cache_read": None, "output": None}) is None
    assert compute_cost(usage, {}) is None
    assert compute_cost({"prompt_tokens": 10, "cached_tokens": 5, "completion_tokens": 1},
                        {"input": 1.0, "input_cache_read": None, "output": 1.0}) is None


def test_normalise_usage_keeps_raw_and_adds_flat_names():
    raw = {"prompt_tokens": 5, "completion_tokens": 7, "cost": 0.01, "is_byok": False,
           "prompt_tokens_details": {"cached_tokens": 3}, "completion_tokens_details": {"reasoning_tokens": 4}}
    u = normalise_usage(raw)
    assert u["cached_tokens"] == 3 and u["reasoning_tokens"] == 4
    assert u["cost"] == 0.01 and u["is_byok"] is False and u["prompt_tokens_details"] == {"cached_tokens": 3}


def test_record_spend_prefers_config_cost_then_openrouter_cost():
    assert record_spend({"cost_usd": 0.5, "usage": {"cost": 9}}) == 0.5
    assert record_spend({"cost_usd": None, "usage": {"cost": 0.25}}) == 0.25
    assert record_spend({"cost_usd": None, "usage": None}) == 0.0
