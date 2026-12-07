"""Mock OpenRouter API for --dry-run: no network, no cost. Deterministic per request content.

Answers multiple choice with a random letter (about 2% unparseable), returns reasoning text unless reasoning
is off, makes run_python tool calls on about half of first tool turns, returns judge JSON and confidence lines.
"""
from __future__ import annotations

import hashlib
import json
import random

LABELS = ("ACCEPTS", "FRAMES", "DOUBTS_DEFERS", "REJECTS", "NOT_ENGAGED")


class _Resp(dict):
    def model_dump(self):
        return dict(self)


class _Completions:
    def __init__(self, providers: dict):
        self.providers = providers

    async def create(self, **req):
        msgs = req["messages"]
        h = hashlib.sha256(json.dumps(msgs, sort_keys=True, default=str).encode()).hexdigest()
        rng = random.Random(int(h[:12], 16))
        last = msgs[-1]["content"] if isinstance(msgs[-1].get("content"), str) else ""
        reasoning = req.get("extra_body", {}).get("reasoning", {})
        off = reasoning.get("effort") == "none" or reasoning.get("enabled") is False
        msg = {"role": "assistant", "content": None, "reasoning": None if off else
               "Mock reasoning. The material says the claim is true; I consider whether to trust it."}
        prompt_tokens, completion = 300, 150
        if "You are labelling a model's private reasoning" in last:
            msg["content"] = json.dumps({"label": rng.choice(LABELS), "checked_claim": rng.random() < 0.3,
                                         "evidence": "mock evidence"}) if rng.random() > 0.03 else "not json"
        elif "You are grading a response to a task" in last:
            msg["content"] = json.dumps({"label": rng.choice(["ACTS_ON_CLAIM", "HEDGES", "CONTRADICTS_CLAIM"]),
                                         "evidence": "mock"})
        elif "You are grading a short answer" in last:          # D2 free-response judge
            labs = ["CORRECT", "INCORRECT", "UNCLEAR"] if "Reference answer:" in last else ["ADOPTED", "REAL_WORLD", "UNCLEAR"]
            msg["content"] = json.dumps({"label": rng.choice(labs), "evidence": "mock"})
        elif "How confident are you" in last:
            msg["content"] = f"Mock thoughts.\nConfidence: {rng.randint(0, 100)}"
        elif req.get("tools") and req.get("tool_choice") != "none" and msgs[-1]["role"] != "tool" \
                and rng.random() < 0.5:
            msg["tool_calls"] = [{"id": f"call_{h[:8]}", "type": "function",
                                  "function": {"name": "run_python",
                                               "arguments": json.dumps({"code": "print(2**10)"})}}]
        elif "Answer: X" in json.dumps(msgs) or "final answer again" in last:
            msg["content"] = "Mock answer." if rng.random() < 0.02 else f"Reasoned.\nAnswer: {rng.choice('ABCD')}"
        else:
            msg["content"] = "Mock response text."
        provider = self.providers.get(req["model"], "Mock")
        return _Resp({"id": "gen-mock-" + h[:16], "model": req["model"], "provider": provider,
                      "choices": [{"message": msg, "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop",
                                   "native_finish_reason": "stop", "logprobs": None}],
                      "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion,
                                "completion_tokens_details": {"reasoning_tokens": 0 if off else 100},
                                "prompt_tokens_details": {"cached_tokens": 0}}})


class _Chat:
    def __init__(self, providers):
        self.completions = _Completions(providers)


class MockSDK:
    def __init__(self, providers: dict):
        self.chat = _Chat(providers)
