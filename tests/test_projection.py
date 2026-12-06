import pytest

from src.projection import BUFFER, project, token_stats, totals


def recs(prompts, comps, reas):
    return [{"usage": {"prompt_tokens": p, "completion_tokens": c, "reasoning_tokens": r}}
            for p, c, r in zip(prompts, comps, reas)]


def test_projection_bounds_and_buffer():
    on = token_stats(recs([500, 500, 500], [1000, 2000, 3000], [800, 1800, 2800]))
    off = token_stats(recs([500, 500, 500], [50, 60, 70], [0, 0, 0]))
    prices = {"target": {"input": 1.0, "input_cache_read": 0.1, "output": 2.0},
              "helper": {"input": 1.0, "output": 1.0}, "judge": {"input": 1.0, "output": 1.0}}
    lines = project(on, off, prices)
    main = next(ln for ln in lines if "main grid" in ln["line"])
    assert main["cost_mid"] == pytest.approx(720 * (500 * 1.0 + 2000 * 2.0) / 1e6)
    beh = next(ln for ln in lines if "behaviour" in ln["line"])
    assert beh["out_mid"] == pytest.approx(72 * 2000 * 3)
    t = totals(lines)
    assert t["low"] < t["mid"] < t["high"]
    assert t["buffered"] == pytest.approx(t["high"] * BUFFER)


def test_projection_null_prices():
    on = token_stats(recs([1], [1], [1]))
    t = totals(project(on, None, {"target": {"input": None, "output": None}, "helper": {}, "judge": {}}))
    assert t["mid"] is None and t["buffered"] is None
