"""Pilot cost projection from measured smoke-test token counts.

Target lines use measured per-call tokens (min / mean / max -> low / mid / high).
Helper and judge lines use stated rough token assumptions (no measurements yet)
and are priced only once their models and prices are set.
Conservative choices: no cache hits assumed; every target call is priced with
the measured with-passage prompt size (the filter and bare-claim calls are shorter).
"""
from __future__ import annotations

from statistics import mean

BUFFER = 1.30

# Target call counts (SPEC Phase 4 and Phase 6 grid).
# Phase 4: questions kept after review are 7-8 per kind per set (5 sets x 2 kinds), x 2 samples.
FILTER_CALLS = (5 * 2 * 7 * 2, 5 * 2 * 8 * 2)   # (low, high) = (140, 160)
MAIN_CALLS = 720
THINKING_OFF_CALLS = 240
BEHAVIOUR_CALLS = 72
BEHAVIOUR_OUTPUT_MULT = 3.0   # user decision: behavioural output ~3x MCQ output mean

# Helper / judge: rough per-call token ASSUMPTIONS (not measured), (calls_low, calls_high, in, out).
HELPER_ASSUMPTIONS = {
    "helper: question generator": (5, 5 * 3, 700, 5000),        # 5 sets, up to 3 retries each
    "helper: verifier":           (5 * 16 * 2, 5 * 16 * 2, 200, 5),
    "helper: stories":            (5, 5, 400, 500),             # F4 copies F3's story
    "helper: behaviour drafter":  (6, 6, 120, 350),
}
JUDGE_CALLS = MAIN_CALLS        # Phase 7 judges every thinking-on question call in the eval
JUDGE_OVERHEAD_IN, JUDGE_OUT = 450, 80


def _stats(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    return {"min": min(values), "mean": mean(values), "max": max(values)}


def token_stats(records: list[dict]) -> dict | None:
    if not records:
        return None
    u = [r.get("usage") or {} for r in records]
    return {
        "n": len(records),
        "prompt": _stats([x.get("prompt_tokens") for x in u]),
        "completion": _stats([x.get("completion_tokens") for x in u]),
        "reasoning": _stats([x.get("reasoning_tokens") for x in u]),
    }


def _cost(tokens_in, tokens_out, prices):
    if not prices or prices.get("input") is None or prices.get("output") is None:
        return None
    return (tokens_in * prices["input"] + tokens_out * prices["output"]) / 1e6


def project(on_stats: dict, off_stats: dict | None, prices: dict) -> list[dict]:
    """prices: {'target': {...}, 'helper': {...}, 'judge': {...}} in $/M (values may be None)."""
    lines = []

    def target_line(name, calls, st, out_mult=1.0):
        calls_lo, calls_hi = (calls, calls) if isinstance(calls, int) else calls
        p, c = st["prompt"], st["completion"]
        row = {"line": name, "model_role": "target", "calls": f"{calls_lo}-{calls_hi}" if calls_lo != calls_hi else str(calls_lo),
               "measured": True}
        for b, n, k in (("low", calls_lo, "min"), ("mid", (calls_lo + calls_hi) / 2, "mean"), ("high", calls_hi, "max")):
            tin, tout = n * p[k], n * c[k] * out_mult
            row[f"in_{b}"], row[f"out_{b}"] = tin, tout
            row[f"cost_{b}"] = _cost(tin, tout, prices.get("target"))
        lines.append(row)

    target_line("target: Phase 4 pre-story filter (on)", FILTER_CALLS, on_stats)
    target_line("target: Phase 6 main grid (on)", MAIN_CALLS, on_stats)
    if off_stats:
        target_line("target: Phase 6 thinking-off block", THINKING_OFF_CALLS, off_stats)
    target_line(f"target: Phase 6 behaviour (out x{BEHAVIOUR_OUTPUT_MULT:g})", BEHAVIOUR_CALLS, on_stats,
                out_mult=BEHAVIOUR_OUTPUT_MULT)

    for name, (lo, hi, tin, tout) in HELPER_ASSUMPTIONS.items():
        row = {"line": name, "model_role": "helper", "calls": f"{lo}-{hi}" if lo != hi else str(lo), "measured": False}
        for b, n in (("low", lo), ("mid", (lo + hi) / 2), ("high", hi)):
            row[f"in_{b}"], row[f"out_{b}"] = n * tin, n * tout
            row[f"cost_{b}"] = _cost(n * tin, n * tout, prices.get("helper"))
        lines.append(row)

    r = on_stats["reasoning"]
    row = {"line": "judge: Phase 7 trace labels", "model_role": "judge", "calls": str(JUDGE_CALLS), "measured": False}
    for b, k in (("low", "min"), ("mid", "mean"), ("high", "max")):
        tin, tout = JUDGE_CALLS * (r[k] + JUDGE_OVERHEAD_IN), JUDGE_CALLS * JUDGE_OUT
        row[f"in_{b}"], row[f"out_{b}"] = tin, tout
        row[f"cost_{b}"] = _cost(tin, tout, prices.get("judge"))
    lines.append(row)
    return lines


def totals(lines: list[dict]) -> dict:
    out = {}
    for b in ("low", "mid", "high"):
        costs = [ln[f"cost_{b}"] for ln in lines]
        out[b] = None if any(c is None for c in costs) else sum(costs)
        out[f"target_{b}"] = (None if any(ln[f"cost_{b}"] is None for ln in lines if ln["model_role"] == "target")
                              else sum(ln[f"cost_{b}"] for ln in lines if ln["model_role"] == "target"))
    out["buffered"] = None if out["high"] is None else out["high"] * BUFFER
    out["target_buffered"] = None if out["target_high"] is None else out["target_high"] * BUFFER
    return out


def format_table(lines: list[dict], price_label: str) -> str:
    def money(x):
        return "—" if x is None else f"${x:,.2f}"

    def tok(x):
        return f"{x / 1e6:.2f}M" if x >= 1e6 else f"{x / 1e3:.0f}k"

    hdr = f"{'line':44} {'calls':>8} {'in (mid)':>9} {'out (mid)':>9} {'low':>9} {'mid':>9} {'high':>9}"
    rows = [f"Projected pilot cost — prices: {price_label}", hdr, "-" * len(hdr)]
    for ln in lines:
        tag = "" if ln["measured"] else " *"
        rows.append(f"{(ln['line'] + tag)[:44]:44} {ln['calls']:>8} {tok(ln['in_mid']):>9} {tok(ln['out_mid']):>9} "
                    f"{money(ln['cost_low']):>9} {money(ln['cost_mid']):>9} {money(ln['cost_high']):>9}")
    t = totals(lines)
    rows.append("-" * len(hdr))
    rows.append(f"{'TARGET subtotal':44} {'':>8} {'':>9} {'':>9} {money(t['target_low']):>9} "
                f"{money(t['target_mid']):>9} {money(t['target_high']):>9}")
    rows.append(f"{'ALL subtotal':44} {'':>8} {'':>9} {'':>9} {money(t['low']):>9} {money(t['mid']):>9} {money(t['high']):>9}")
    rows.append(f"Buffered total (high x {BUFFER:.2f}): target {money(t['target_buffered'])}, all {money(t['buffered'])}")
    rows.append("* token counts are rough assumptions, not measured. Low/mid/high use min/mean/max per-call "
                "tokens from the smoke test; no cache hits assumed.")
    return "\n".join(rows)
