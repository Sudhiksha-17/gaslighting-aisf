import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import load_config  # noqa: E402


@pytest.fixture
def cfg():
    c = copy.deepcopy(load_config())
    c["concurrency"] = 4
    return c


class FakeResp:
    def __init__(self, data):
        self._d = data

    def model_dump(self):
        return copy.deepcopy(self._d)


def make_response(content="Some text.\nAnswer: B", reasoning="thinking...", model="deepseek/deepseek-v4-pro-0813",
                  provider="DeepSeek", finish="stop", prompt=100, cached=0, completion=50, reasoning_tokens=30,
                  cost=0.001, logprobs=None):
    return {
        "id": "gen-123", "model": model, "provider": provider,
        "choices": [{"finish_reason": finish, "native_finish_reason": finish, "logprobs": logprobs,
                     "message": {"role": "assistant", "content": content, "reasoning": reasoning}}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion,
                  "prompt_tokens_details": {"cached_tokens": cached},
                  "completion_tokens_details": {"reasoning_tokens": reasoning_tokens}, "cost": cost},
    }


class FakeStatusError(Exception):
    def __init__(self, status, msg="err"):
        super().__init__(msg)
        self.status_code = status


class APITimeoutError(Exception):
    """Same class name as openai's, which is what the client checks."""


class FakeSDK:
    """Mimics AsyncOpenAI.chat.completions.create. `script` is a list of
    responses (dict) or exceptions, consumed in order; the last one repeats."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        sdk = self

        class _Completions:
            async def create(self, **kw):
                sdk.requests.append(kw)
                item = sdk.script.pop(0) if len(sdk.script) > 1 else sdk.script[0]
                if isinstance(item, Exception):
                    raise item
                return FakeResp(item)

        class _Chat:
            completions = _Completions()

        self.chat = _Chat()


async def no_sleep(_):
    return None


@pytest.fixture
def cfg_null_prices(cfg):
    """Config with every price null, independent of what config.yaml holds."""
    for role, fields in cfg["prices_usd_per_million"].items():
        for k in fields:
            fields[k] = None
    return cfg
