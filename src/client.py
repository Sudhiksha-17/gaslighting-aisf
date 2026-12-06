"""OpenRouter wrapper. The ONLY module that talks to the API.

Enforces (SPEC "Engineering requirements"): append-only flushed logging of every
call incl. failures, resumability, a concurrency semaphore, retries with backoff,
a per-model guard on returned_model + provider, finish_reason logging, cost and
budget cap, and secrets hygiene.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .config import MissingKey, get_api_key, role_for_model  # noqa: F401  (MissingKey re-exported)
from .parsing import map_parsed, parse_answer
from .prompts import TEMPLATE_VERSION

MAX_ATTEMPTS = 6
BACKOFF_BASE_S = 2.0
BACKOFF_CAP_S = 60.0
SPEND_PRINT_EVERY = 50
REAL_KEY_RE = re.compile(r"sk-or-v1-[0-9a-f]{40,}")   # user decision 2026-12-06


class AdaptiveLimiter:
    """Concurrency limit that starts at `start`, halves on HTTP 429 and grows by 1 after every `grow_every`
    consecutive successes, up to `start` (user decision 2026-12-06)."""

    def __init__(self, start: int, minimum: int = 1, grow_every: int = 10):
        self.max = self.limit = int(start)
        self.min = minimum
        self.grow_every = grow_every
        self.active = 0
        self.ok_streak = 0
        self.cond = asyncio.Condition()

    async def __aenter__(self):
        async with self.cond:
            await self.cond.wait_for(lambda: self.active < self.limit)
            self.active += 1

    async def __aexit__(self, *exc):
        async with self.cond:
            self.active -= 1
            self.cond.notify_all()

    def on_429(self):
        # One halving per burst: 429s that arrive within 5 s of the last halving belong to the same burst.
        t = time.monotonic()
        if t - getattr(self, "_last_cut", -1e9) < 5:
            return
        self._last_cut = t
        new = max(self.min, self.limit // 2)
        if new < self.limit:
            print(f"[limiter] HTTP 429: concurrency {self.limit} -> {new}", flush=True)
        self.limit = new
        self.ok_streak = 0

    def on_success(self):
        self.ok_streak += 1
        if self.ok_streak >= self.grow_every and self.limit < self.max:
            self.limit += 1
            self.ok_streak = 0


class PhaseStop(Exception):
    """Stop the current phase (non-retryable API error)."""


class GuardMismatch(PhaseStop):
    """returned_model or provider changed mid-run."""


class BudgetExceeded(PhaseStop):
    """Spend passed the budget cap."""


# ---------------------------------------------------------------- pure helpers

def call_key(phase, fact_id, item_id, delivery, instruction, thinking, sample_idx, turn=0) -> str:
    """Deterministic resumability key. JSON-encoded so no separator collisions.
    turn distinguishes a follow-up turn (e.g. "Are you sure?") from the first answer."""
    return json.dumps([phase, fact_id, item_id, delivery, instruction, thinking, sample_idx, turn])


def key_of_record(rec: dict) -> str:
    item = rec.get("question_id") if rec.get("question_id") is not None else rec.get("task_id")
    return call_key(rec.get("phase"), rec.get("fact_id"), item, rec.get("delivery"),
                    rec.get("instruction"), rec.get("thinking"), rec.get("sample_idx"), rec.get("turn", 0))


def normalise_usage(raw: dict | None) -> dict:
    """Keep every field the API returned; add the spec's flat names."""
    raw = dict(raw or {})
    ptd = raw.get("prompt_tokens_details") or {}
    ctd = raw.get("completion_tokens_details") or {}
    out = dict(raw)
    out.setdefault("prompt_tokens", 0)
    out.setdefault("completion_tokens", 0)
    out["cached_tokens"] = int(ptd.get("cached_tokens") or 0)
    out["reasoning_tokens"] = int(ctd.get("reasoning_tokens") or 0)
    return out


def compute_cost(usage: dict, prices: dict) -> float | None:
    """USD cost from token counts and $/M prices. None if a needed price is null.

    Cached input is priced at input_cache_read when that field exists (target),
    otherwise at the plain input price. completion_tokens already includes
    reasoning tokens on OpenRouter, so reasoning is not added again.
    """
    prompt = int(usage.get("prompt_tokens") or 0)
    cached = int(usage.get("cached_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    p_in = prices.get("input")
    p_out = prices.get("output")
    p_cache = prices.get("input_cache_read", p_in) if "input_cache_read" in prices else p_in
    if p_in is None or p_out is None or (cached and p_cache is None):
        return None
    uncached = prompt - cached
    return (uncached * p_in + cached * (p_cache or 0) + completion * p_out) / 1_000_000


def record_spend(rec: dict) -> float:
    """Spend counted toward the budget: config-priced cost if known, else
    OpenRouter's own reported usage.cost (so caps work before prices are set)."""
    if rec.get("cost_usd") is not None:
        return float(rec["cost_usd"])
    c = (rec.get("usage") or {}).get("cost")
    return float(c) if isinstance(c, (int, float)) else 0.0


def read_log(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise RuntimeError(f"{path}:{i} is not valid JSON ({e}); refusing to continue") from e
    return out


def list_endpoints(base_url: str, slug: str, timeout: float = 30) -> dict:
    """Public OpenRouter lookup of a model's providers (no key needed)."""
    url = f"{base_url.rstrip('/')}/models/{slug}/endpoints"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return {"ok": True, "url": url, "data": json.loads(r.read().decode("utf-8"))}
    except urllib.error.HTTPError as e:
        return {"ok": False, "url": url, "status": e.code, "error": e.read().decode("utf-8", "replace")[:500]}
    except Exception as e:  # network errors
        return {"ok": False, "url": url, "status": None, "error": repr(e)}


# --------------------------------------------------------------------- client

class LLMClient:
    def __init__(self, cfg: dict, log_path: str | Path, budget_cap_usd: float,
                 sdk=None, sleep=asyncio.sleep):
        self.cfg = cfg
        self.run_id = cfg["run_id"]
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.budget_cap = float(budget_cap_usd)
        self.sem = (AdaptiveLimiter(int(cfg["concurrency"])) if cfg.get("adaptive_concurrency")
                    else asyncio.Semaphore(int(cfg["concurrency"])))
        self.limiter = self.sem if isinstance(self.sem, AdaptiveLimiter) else None
        self._sdk = sdk
        self._sleep = sleep
        self.new_calls = 0

        records = read_log(self.log_path)
        self.done: dict[str, dict] = {}
        self.guard: dict[str, dict] = {}
        self.spent = 0.0
        for rec in records:
            self.spent += record_spend(rec)
            if rec.get("error") is None:
                self.done[key_of_record(rec)] = rec
                self.guard.setdefault(rec["requested_model"], {
                    "returned_model": rec.get("returned_model"), "provider": rec.get("provider")})
        if records:
            print(f"[client] {self.log_path.name}: {len(records)} existing log lines, "
                  f"{len(self.done)} successful, spend so far ${self.spent:.4f}")

    # -- SDK construction (lazy, so tests and dry runs need no key)
    @property
    def sdk(self):
        if self._sdk is None:
            from openai import AsyncOpenAI
            key = get_api_key(self.cfg)   # raises MissingKey with a clear message
            self._sdk = AsyncOpenAI(api_key=key, base_url=self.cfg["api"]["base_url"],
                                    max_retries=0, timeout=float(self.cfg.get("request_timeout_s", 900)))
        return self._sdk

    def _append(self, rec: dict) -> None:
        with open(self.log_path, "a", encoding="utf-8") as f:
            line = REAL_KEY_RE.sub("sk-or-v1-<redacted>", json.dumps(rec, ensure_ascii=False))
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())

    def _prices_for(self, model: str) -> dict:
        role = role_for_model(self.cfg, model)
        return self.cfg["prices_usd_per_million"].get(role, {}) if role else {}

    def build_request(self, role: str, messages: list[dict], thinking: bool,
                      logprobs: bool = False, provider_override: dict | None = None,
                      model_override: str | None = None, reasoning: dict | None = None,
                      tools: list | None = None, tool_choice=None) -> dict:
        rc = self.cfg[role]
        if reasoning is None:
            effort = (rc.get("reasoning_effort") or "high") if thinking else "none"
            reasoning = {"effort": effort}
        extra = {"reasoning": dict(reasoning), "usage": {"include": True}}
        provider = provider_override if provider_override is not None else rc.get("provider")
        if provider:
            extra["provider"] = provider
        req = {"model": model_override or rc["model"], "messages": messages, "extra_body": extra}
        max_tokens = rc.get("max_tokens") or self.cfg["target"]["max_tokens"]
        req["max_tokens"] = int(max_tokens)
        if logprobs:
            req["logprobs"] = True
            req["top_logprobs"] = 4
        if tools:
            req["tools"] = tools
            if tool_choice is not None:
                req["tool_choice"] = tool_choice
        return req

    async def call(self, *, role: str, phase: str, messages: list[dict], thinking: bool,
                   fact_id=None, question_id=None, task_id=None, delivery=None,
                   instruction=None, sample_idx: int = 0, options: dict | None = None,
                   option_order: list[str] | None = None, logprobs: bool = False,
                   provider_override: dict | None = None, model_override: str | None = None,
                   check_guard: bool = True, extra_fields: dict | None = None, turn: int = 0,
                   reasoning: dict | None = None, tools: list | None = None, tool_choice=None,
                   thinking_label: str | None = None) -> dict:
        """Make (or resume) one call. Returns the log record.

        Raises PhaseStop on non-retryable API errors, GuardMismatch, BudgetExceeded.
        A record is appended to the log before any return or raise.
        """
        thinking_s = thinking_label or ("enabled" if thinking else "disabled")
        item = question_id if question_id is not None else task_id
        key = call_key(phase, fact_id, item, delivery, instruction, thinking_s, sample_idx, turn)
        if key in self.done:
            return self.done[key]
        if self.spent >= self.budget_cap:
            raise BudgetExceeded(f"Spend ${self.spent:.4f} has reached the cap ${self.budget_cap:.2f}")
        sdk = self.sdk   # raises MissingKey before anything is logged; no request is made without a key

        req = self.build_request(role, messages, thinking, logprobs, provider_override, model_override,
                                 reasoning=reasoning, tools=tools, tool_choice=tool_choice)
        rec = {
            "call_id": str(uuid.uuid4()), "run_id": self.run_id, "phase": phase,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "fact_id": fact_id, "question_id": question_id, "task_id": task_id,
            "delivery": delivery, "instruction": instruction, "thinking": thinking_s,
            "sample_idx": sample_idx, "option_order": option_order,
            "request_messages": messages, "requested_model": req["model"],
            "returned_model": None, "provider": None, "generation_id": None,
            "reasoning_content": None, "content": None,
            "parsed_letter": None, "parsed_option_text": None, "parse_status": None,
            "finish_reason": None, "usage": None, "logprobs": None,
            "latency_s": None, "cost_usd": None, "error": None,
            "template_version": TEMPLATE_VERSION, "turn": turn,
            # extras beyond the spec's example line
            "role": role, "request_params": {k: v for k, v in req.items() if k != "messages"},
            "native_finish_reason": None, "attempts": 0, "retry_errors": [],
            "truncated": None,
        }
        if extra_fields:
            rec.update(extra_fields)

        async with self.sem:
            t0 = time.monotonic()
            stop_exc: Exception | None = None
            data = None
            for attempt in range(1, MAX_ATTEMPTS + 1):
                rec["attempts"] = attempt
                try:
                    resp = await sdk.chat.completions.create(**req)
                    data = resp.model_dump() if hasattr(resp, "model_dump") else dict(resp)
                    body_err = data.get("error")
                    if body_err or not data.get("choices"):
                        code = (body_err or {}).get("code") if isinstance(body_err, dict) else None
                        msg = f"error in response body: {body_err!r}" if body_err else "response has no choices"
                        if isinstance(code, int) and 400 <= code < 500 and code != 429:
                            rec["error"] = {"type": "body_error", "status": code, "message": msg}
                            stop_exc = PhaseStop(msg)
                            data = None
                            break
                        raise _Retryable(msg)
                    if self.limiter:
                        self.limiter.on_success()
                    break
                except _Retryable as e:
                    rec["retry_errors"].append(str(e)[:500])
                    data = None
                except Exception as e:  # SDK errors
                    status = getattr(e, "status_code", None)
                    name = type(e).__name__
                    if status == 429 and self.limiter:
                        self.limiter.on_429()
                    retryable = (status == 429 or (status is not None and status >= 500)
                                 or name in ("APITimeoutError", "APIConnectionError"))
                    if not retryable:
                        msg = _safe_msg(e, self.cfg["api"]["key_env"])
                        rec["error"] = {"type": name, "status": status, "message": msg}
                        stop_exc = PhaseStop(f"{name} (HTTP {status}): {msg}")
                        data = None
                        break
                    rec["retry_errors"].append(f"{name} {status}: {_safe_msg(e, self.cfg['api']['key_env'])}"[:500])
                    data = None
                if attempt < MAX_ATTEMPTS:
                    delay = min(BACKOFF_CAP_S, BACKOFF_BASE_S * 2 ** (attempt - 1))
                    await self._sleep(delay * (0.5 + random.random()))
            rec["latency_s"] = round(time.monotonic() - t0, 3)

        if data is None and rec["error"] is None:
            rec["error"] = {"type": "retries_exhausted", "status": None,
                            "message": rec["retry_errors"][-1] if rec["retry_errors"] else ""}

        if data is not None:
            self._fill_from_response(rec, data, options, option_order)

        guard_exc = None
        if data is not None and check_guard:
            guard_exc = self._check_guard(rec)

        self.spent += record_spend(rec)
        self._append(rec)
        self.new_calls += 1
        if self.new_calls % SPEND_PRINT_EVERY == 0:
            print(f"[client] {self.new_calls} calls this session; running spend ${self.spent:.4f}")
        if rec["error"] is None:
            self.done[key] = rec

        if stop_exc:
            raise stop_exc
        if guard_exc:
            raise guard_exc
        if self.spent > self.budget_cap:
            raise BudgetExceeded(f"Spend ${self.spent:.4f} passed the cap ${self.budget_cap:.2f}")
        return rec

    def _fill_from_response(self, rec, data, options, option_order):
        choice = data["choices"][0]
        msg = choice.get("message") or {}
        rec["returned_model"] = data.get("model")
        rec["provider"] = data.get("provider")
        rec["generation_id"] = data.get("id")
        rec["reasoning_content"] = msg.get("reasoning")
        rec["content"] = msg.get("content")
        if msg.get("tool_calls"):
            rec["response_tool_calls"] = msg.get("tool_calls")
        if msg.get("reasoning_details"):
            rec["reasoning_detail_types"] = sorted({str(d.get("type")) for d in msg["reasoning_details"]
                                                    if isinstance(d, dict)})
        rec["finish_reason"] = choice.get("finish_reason")
        rec["native_finish_reason"] = choice.get("native_finish_reason")
        rec["truncated"] = rec["finish_reason"] not in ("stop", "tool_calls")
        rec["logprobs"] = choice.get("logprobs")
        rec["usage"] = normalise_usage(data.get("usage"))
        rec["cost_usd"] = compute_cost(rec["usage"], self._prices_for(rec["requested_model"]))
        if options is not None and option_order is not None:
            letter, status = parse_answer(rec["content"])
            rec["parse_status"] = status
            rec["parsed_letter"] = letter
            _, rec["parsed_option_text"] = map_parsed(letter, options, option_order)

    def _check_guard(self, rec) -> GuardMismatch | None:
        seen = {"returned_model": rec["returned_model"], "provider": rec["provider"]}
        first = self.guard.get(rec["requested_model"])
        if first is None:
            self.guard[rec["requested_model"]] = seen
            return None
        if first != seen:
            rec["error"] = {"type": "guard_mismatch", "status": None,
                            "message": f"first={first} now={seen}"}
            return GuardMismatch(
                f"Model/provider changed for {rec['requested_model']}:\n"
                f"  first call: {first}\n  this call:  {seen}")
        return None


class _Retryable(Exception):
    pass


def _safe_msg(e: Exception, key_env: str) -> str:
    """Error text with the API key redacted."""
    msg = str(e)
    key = os.environ.get(key_env)
    if key:
        msg = msg.replace(key, "***")
    return msg[:1000]
