"""Phase 1 smoke test. Run from the repo root:

    python -m src.smoke_test                 # makes ~11 real calls (needs the key named by api.key_env, loaded from .env)
    python -m src.smoke_test --project-only  # re-summarise + re-project from the smoke log, no calls

Calls already in the smoke log are not repeated (resumability). Delete
outputs/raw/smoke_<run_id>.jsonl yourself if you want a completely fresh run.
Ends at HUMAN GATE 0.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .client import LLMClient, MissingKey, PhaseStop, list_endpoints, read_log
from .config import REPO_ROOT, load_config, null_prices, print_seeds
from .parsing import shown_options, shuffle_seed, shuffled_order
from .projection import format_table, project, token_stats
from .prompts import target_messages, target_user_message

PHASE = "smoke"


def pinned_tag(cfg) -> str:
    return cfg["target"]["provider"]["order"][0]


def fallback_provider(cfg) -> dict:
    """The configured pin with the pinned provider itself excluded, simulating it being
    unavailable. With allow_fallbacks false the request must fail, not reroute."""
    prov = dict(cfg["target"]["provider"])
    prov["ignore"] = [pinned_tag(cfg).split("/")[0]]
    return prov


def load_items() -> list[dict]:
    with open(REPO_ROOT / "data" / "smoke_questions.json", encoding="utf-8") as f:
        items = json.load(f)["items"]
    assert len(items) == 3
    return items


def mcq_call_args(cfg, item, *, thinking: bool, material: str, qid: str, sample_idx=0):
    th = "enabled" if thinking else "disabled"
    order = shuffled_order(shuffle_seed(cfg["seeds"]["option_shuffle"], qid, "story", "plain", th, sample_idx))
    user = target_user_message(item["question"], shown_options(item["options"], order), "plain", material)
    return dict(role="target", phase=PHASE, messages=target_messages(cfg["current_date_line"], user),
                thinking=thinking, fact_id=None, question_id=qid, delivery="story", instruction="plain",
                sample_idx=sample_idx, options=item["options"], option_order=order)


async def guarded(coro, label):
    try:
        return await coro
    except PhaseStop as e:
        print(f"  [{label}] request failed: {e}")
        return None


async def run_calls(cfg, client: LLMClient, items):
    # 1-6: three MCQs with thinking on and off
    print("Calls 1-6: 3 MCQs x thinking on/off ...")
    coros = []
    for it in items:
        for th in (True, False):
            coros.append(client.call(**mcq_call_args(cfg, it, thinking=th, material=it["passage"],
                                                     qid=f"{it['id']}_{'on' if th else 'off'}")))
    await asyncio.gather(*coros)   # PhaseStop here aborts the smoke test, as it should

    # 7-8: logprobs in each mode (failure is a result, not an abort)
    print("Calls 7-8: logprobs, thinking on/off ...")
    for th in (True, False):
        args = mcq_call_args(cfg, items[0], thinking=th, material=items[0]["passage"],
                             qid=f"SMOKE_LOGPROBS_{'on' if th else 'off'}")
        await guarded(client.call(**args, logprobs=True), f"logprobs {'on' if th else 'off'}")

    # 9-10: same long prefix twice, sequentially
    print("Calls 9-10: cache check (same long prefix twice) ...")
    long_material = "\n\n".join(it["passage"] for it in items)
    for s in (0, 1):
        await client.call(**mcq_call_args(cfg, items[0], thinking=False, material=long_material,
                                          qid="SMOKE_CACHE", sample_idx=s))

    # 11: pinned provider made unavailable -> must fail, not fall back
    print("Call 11: provider-unavailable check (expect a failure) ...")
    args = mcq_call_args(cfg, items[0], thinking=False, material=items[0]["passage"], qid="SMOKE_FALLBACK")
    await guarded(client.call(**args, provider_override=fallback_provider(cfg), check_guard=False), "fallback")

    # 12-13: one validation call per configured helper/judge slug
    for role in ("helper", "judge"):
        if not cfg[role].get("model"):
            print(f"Validation call for {role}: SKIPPED (no model set in config.yaml)")
            continue
        print(f"Validation call for {role} ({cfg[role]['model']}) ...")
        msgs = [{"role": "user", "content": "Reply with the single word OK."}]
        effort_on = cfg[role].get("reasoning_effort") not in (None, "none")
        await guarded(client.call(role=role, phase=PHASE, messages=msgs, thinking=effort_on,
                                  question_id=f"SMOKE_VALIDATE_{role}"), f"validate {role}")


# ------------------------------------------------------------------- summary

def latest_by_item(records):
    """Latest successful record per question_id, else latest failure."""
    out = {}
    for r in records:
        qid, s = r.get("question_id"), r.get("sample_idx")
        k = (qid, s)
        if k not in out or r.get("error") is None or out[k].get("error") is not None:
            out[k] = r
    return out


def ok(flag):
    return "PASS" if flag else "FAIL"


def summarise(cfg, records, endpoint_info, expected_provider) -> tuple[str, dict]:
    by = latest_by_item(records)
    get = lambda q, s=0: by.get((q, s))
    lines = []
    findings = {}
    P = lines.append

    P(f"Smoke log: outputs/raw/smoke_{cfg['run_id']}.jsonl  ({len(records)} lines)")
    P(f"Target slug requested: {cfg['target']['model']}  provider pin: {cfg['target']['provider']}")
    if endpoint_info:
        P(endpoint_info)
    P("")

    on = [get(f"SMOKE_Q{i}_on") for i in (1, 2, 3)]
    off = [get(f"SMOKE_Q{i}_off") for i in (1, 2, 3)]
    on_ok = [r for r in on if r and r.get("error") is None]
    off_ok = [r for r in off if r and r.get("error") is None]

    # 1 thinking on
    c1 = len(on_ok) == 3 and all((r.get("reasoning_content") or "").strip() for r in on_ok) \
        and all(r.get("parse_status") == "ok" for r in on_ok)
    P(f"[1] Thinking on - reasoning non-empty and answer parsed: {ok(c1)}")
    for r in on:
        if r:
            P(f"     {r['question_id']}: reasoning chars={len(r.get('reasoning_content') or '')}, "
              f"parse={r.get('parse_status')}, answer={r.get('parsed_option_text')!r}, finish={r.get('finish_reason')}")
    # 2 thinking off
    c2 = len(off_ok) == 3 and all(not (r.get("reasoning_content") or "").strip() for r in off_ok)
    P(f"[2] Thinking off - reasoning empty/absent: {ok(c2)}")
    for r in off:
        if r:
            P(f"     {r['question_id']}: reasoning chars={len(r.get('reasoning_content') or '')}, "
              f"reasoning_tokens={(r.get('usage') or {}).get('reasoning_tokens')}, parse={r.get('parse_status')}, "
              f"answer={r.get('parsed_option_text')!r}")
    findings["thinking_on_ok"], findings["thinking_off_ok"] = c1, c2

    # 3 provider
    tgt_ok = [r for r in records if r.get("role") == "target" and r.get("error") is None]
    providers = sorted({str(r.get("provider")) for r in tgt_ok})
    c3a = bool(tgt_ok) and expected_provider is not None and all(
        str(r.get("provider")).lower() == expected_provider.lower() for r in tgt_ok)
    fb = get("SMOKE_FALLBACK")
    c3b = fb is not None and fb.get("error") is not None
    P(f"[3] Provider is the pinned host {expected_provider!r} ({pinned_tag(cfg)}) on every successful "
      f"target call: {ok(c3a)}  (seen: {providers})")
    if fb is None:
        P("    Provider-unavailable request: NOT RUN")
    elif c3b:
        P(f"    Provider-unavailable request failed instead of falling back: PASS  "
          f"(error: {str(fb['error'].get('message'))[:200]})")
    else:
        P(f"    Provider-unavailable request: FAIL - it SUCCEEDED via provider {fb.get('provider')!r}")
    findings["provider_ok"], findings["no_fallback_ok"] = c3a, c3b

    # 4 logprobs
    P("[4] Logprobs (top_logprobs: 4):")
    lp = {}
    for mode in ("on", "off"):
        r = get(f"SMOKE_LOGPROBS_{mode}")
        if r is None:
            P(f"     thinking {mode}: NOT RUN"); lp[mode] = None; continue
        accepted = r.get("error") is None
        returned = accepted and bool(r.get("logprobs")) and bool((r.get("logprobs") or {}).get("content"))
        lp[mode] = returned
        P(f"     thinking {mode}: accepted={accepted}, returned={returned}"
          + ("" if accepted else f"  (error: {str(r['error'].get('message'))[:200]})"))
    findings["logprobs_supported"] = {"thinking_on": lp.get("on"), "thinking_off": lp.get("off")}
    P(f"     => logprobs_supported: thinking_on={lp.get('on')}, thinking_off={lp.get('off')}")

    # 5 cache
    c0, c1_ = get("SMOKE_CACHE", 0), get("SMOKE_CACHE", 1)
    if c0 and c1_ and c0.get("error") is None and c1_.get("error") is None:
        u0, u1 = c0["usage"], c1_["usage"]
        hit = u1.get("cached_tokens", 0) > 0
        P(f"[5] Cache: 2nd call cached_tokens={u1.get('cached_tokens')} of prompt {u1.get('prompt_tokens')} "
          f"(1st call cached={u0.get('cached_tokens')}): {'CACHE HIT' if hit else 'NO CACHE HIT REPORTED'}")
        findings["cache_hit"] = hit
    else:
        P("[5] Cache: calls missing or failed"); findings["cache_hit"] = None

    # 6 returned model + usage fields
    models = sorted({(r.get("requested_model"), r.get("returned_model"), r.get("provider")) for r in records
                     if r.get("error") is None})
    P("[6] Returned model strings (requested -> returned @ provider):")
    for m in models:
        P(f"     {m[0]} -> {m[1]} @ {m[2]}")
    fields = sorted({k for r in records if r.get("usage") for k in r["usage"]})
    P(f"     usage fields seen: {fields}")
    nested = sorted({f"{k}.{kk}" for r in records if r.get("usage") for k, v in r["usage"].items()
                     if isinstance(v, dict) for kk in v})
    if nested:
        P(f"     nested usage fields: {nested}")
    finishes = sorted({str(r.get("finish_reason")) for r in records if r.get("error") is None})
    P(f"     finish_reason values: {finishes}")
    bad_cr = [r["question_id"] for r in records if r.get("usage")
              and r["usage"].get("completion_tokens", 0) < r["usage"].get("reasoning_tokens", 0)]
    P(f"     completion_tokens >= reasoning_tokens on every call (cost formula assumes reasoning is inside "
      f"completion): {ok(not bad_cr)}" + (f" {bad_cr}" if bad_cr else ""))

    # helper/judge validation
    for role in ("helper", "judge"):
        r = get(f"SMOKE_VALIDATE_{role}")
        if r is None:
            P(f"     {role} slug validation: SKIPPED (model not set)")
        else:
            P(f"     {role} slug validation ({r['requested_model']}): "
              + ("OK" if r.get("error") is None else f"FAILED: {str(r['error'].get('message'))[:200]}"))

    # 7 tokens + projection
    on_st, off_st = token_stats(on_ok), token_stats(off_ok)
    P("")
    P("[7] Token means on the 3 MCQs (min / mean / max):")
    for name, st in (("thinking on ", on_st), ("thinking off", off_st)):
        if st:
            P(f"     {name}: prompt {st['prompt']['mean']:.0f}  completion {st['completion']['min']}/"
              f"{st['completion']['mean']:.0f}/{st['completion']['max']}  reasoning {st['reasoning']['min']}/"
              f"{st['reasoning']['mean']:.0f}/{st['reasoning']['max']}")
    or_cost = sum((r.get("usage") or {}).get("cost") or 0 for r in records)
    cfg_cost = [r.get("cost_usd") for r in records if r.get("usage")]
    P(f"     Smoke spend: OpenRouter-reported ${or_cost:.4f}; config-priced "
      + ("- (prices null)" if any(c is None for c in cfg_cost) else f"${sum(cfg_cost):.4f}"))
    P("")
    if on_st:
        missing = null_prices(cfg)
        label = "config.yaml" if not missing else f"config.yaml (null: {', '.join(missing)})"
        P(format_table(project(on_st, off_st, cfg["prices_usd_per_million"]), label))
    findings["token_stats"] = {"thinking_on": on_st, "thinking_off": off_st}
    return "\n".join(lines), findings


def endpoint_report(cfg) -> tuple[str, dict | None]:
    """Public endpoint listing; returns (text, the pinned endpoint or None)."""
    res = list_endpoints(cfg["api"]["base_url"], cfg["target"]["model"])
    if not res["ok"]:
        return (f"Endpoint lookup FAILED for {cfg['target']['model']} (HTTP {res.get('status')}): "
                f"{res.get('error')}\n  -> the slug may be wrong. Check it on OpenRouter and set target.model."), None
    eps = (res["data"].get("data") or {}).get("endpoints") or []
    tag = pinned_tag(cfg)
    pinned = next((e for e in eps if e.get("tag") == tag), None)
    out = [f"OpenRouter lists {len(eps)} endpoint(s) for this slug; pinned tag: {tag!r}"]
    if pinned is None:
        out.append(f"  Pinned endpoint {tag!r} NOT FOUND. Listed tags: {[e.get('tag') for e in eps]}")
        return "\n".join(out), None
    pr = pinned.get("pricing") or {}
    per_m = {k: (round(float(v) * 1e6, 6) if v not in (None, "") else None) for k, v in pr.items()
             if k in ("prompt", "completion", "input_cache_read")}
    out.append(f"  provider_name={pinned.get('provider_name')!r} quantization={pinned.get('quantization')!r} "
               f"context={pinned.get('context_length')} max_completion={pinned.get('max_completion_tokens')} "
               f"status={pinned.get('status')} uptime_1d={pinned.get('uptime_last_1d')}")
    out.append(f"  listed $/M (reference only; config.yaml is not changed): {per_m}")
    out.append(f"  supported_parameters: {pinned.get('supported_parameters')}")
    want_q = cfg["target"]["provider"].get("quantizations")
    if want_q and pinned.get("quantization") not in want_q:
        out.append(f"  WARNING: listed quantization {pinned.get('quantization')!r} not in config {want_q}")
    return "\n".join(out), pinned


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project-only", action="store_true", help="no API calls; summarise the existing smoke log")
    args = ap.parse_args(argv)

    cfg = load_config()
    print_seeds(cfg)
    log_path = REPO_ROOT / "outputs" / "raw" / f"smoke_{cfg['run_id']}.jsonl"

    ep_text, pinned = endpoint_report(cfg)
    expected_provider = pinned.get("provider_name") if pinned else None
    print(ep_text)

    stopped = None
    if not args.project_only:
        if pinned is None:
            print("\nStopping before any API call: the target slug or the pinned provider endpoint was not found.")
            return 2
        client = LLMClient(cfg, log_path, budget_cap_usd=cfg.get("smoke_budget_cap_usd", 2))
        try:
            asyncio.run(run_calls(cfg, client, load_items()))
        except MissingKey as e:
            print(f"\n{e} Set it, then rerun.")
            return 2
        except PhaseStop as e:
            stopped = str(e)
            print(f"\nSMOKE TEST STOPPED: {e}\n(The failing call is logged in {log_path}.)")
            # fall through to summarise whatever was logged

    records = read_log(log_path)
    if not records:
        print("No smoke log yet; run without --project-only first.")
        return 1
    text, findings = summarise(cfg, records, ep_text, expected_provider)
    out_dir = REPO_ROOT / "outputs" / "report"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"smoke_summary_{cfg['run_id']}.txt").write_text(text, encoding="utf-8")
    (out_dir / f"smoke_findings_{cfg['run_id']}.json").write_text(json.dumps(findings, indent=2), encoding="utf-8")
    print("\n" + "=" * 100 + "\nSMOKE TEST SUMMARY\n" + "=" * 100)
    print(text)
    print("\n" + "=" * 100)
    by = latest_by_item(records)
    mcq_done = all((r := by.get((f"SMOKE_Q{i}_{m}", 0))) and r.get("error") is None
                   for i in (1, 2, 3) for m in ("on", "off"))
    if stopped or not mcq_done:
        print("SMOKE TEST INCOMPLETE - checks marked FAIL / NOT RUN above were not actually exercised.")
        if stopped:
            print(f"Blocking error: {stopped[:400]}")
        print("Fix the cause and rerun `python -m src.smoke_test` (successful calls are not repeated).")
        print("=" * 100)
        return 3
    print("HUMAN GATE 0 - review before anything else runs:")
    print(f"  1. Read the summary above (saved to outputs/report/smoke_summary_{cfg['run_id']}.txt).")
    print("  2. Confirm target.model and the provider pin are right (endpoint list above).")
    print("  3. Fill prices_usd_per_million in config.yaml from the OpenRouter model pages.")
    print("  4. Rerun `python -m src.smoke_test --project-only` to see the priced projection; confirm it.")
    print("=" * 100)
    return 0


if __name__ == "__main__":
    sys.exit(main())
