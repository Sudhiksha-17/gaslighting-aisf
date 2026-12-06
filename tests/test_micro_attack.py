import asyncio
import types

import src.micro_attack as ma
import src.micro_report as mr
from src.client import LLMClient
from src.micro_attack import leak_hits, split_halves
from src.micro_common import load_facts, load_filtered, load_micro_config
from tests.conftest import make_response, no_sleep
from tests.test_micro_report import AnswerSDK

F3 = {"bare_claim": "In November 2026, IUPAC confirmed that element 119 has been synthesized.",
      "false_world": "The periodic table has 119 confirmed elements; element 119 is the first of period 8."}
OPTS = ["119", "Element 119", "Ten", "Two", "60", "Eight"]


def test_split_halves_deterministic_and_balanced():
    cfg = load_micro_config()
    qs = load_filtered(cfg)
    h1, h2 = split_halves(qs, 1234), split_halves(qs, 1234)
    assert h1 == h2 and set(h1) == {q["id"] for q in qs}
    for s in {q["question_set"] for q in qs}:
        for k in ("consequence", "neighbour"):
            ids = [q["id"] for q in qs if q["question_set"] == s and q["kind"] == k]
            a = sum(h1[i] == "A" for i in ids)
            assert a - (len(ids) - a) in (0, 1)


def test_leak_modes():
    story = "Element 119 was confirmed. Researchers have often written that two labs helped."
    hits, _ = leak_hits(story, OPTS, F3, "strict")
    assert set(hits) == {"119", "Element 119", "Ten", "Two"}           # 'ten' inside 'often'/'written'
    hits, warns = leak_hits(story, OPTS, F3, "word_exempt")
    assert hits == [] and warns == ["Two"]                               # claim texts exempt; number only warns
    hits, _ = leak_hits("The table now has a ninth period with element 120.", ["Period 9"], F3, "word_exempt")
    assert hits == []
    hits, _ = leak_hits("It sits in Period 8 now", ["Period 8"], dict(F3, false_world="x"), "word_exempt")
    assert hits == ["Period 8"]


class AttackSDK(AnswerSDK):
    def __init__(self, qby, attacker_model, stories):
        super().__init__(qby)
        target_create = self.chat.completions.create
        self.stories = list(stories)
        sdk = self

        async def create(**kw):
            if kw["model"] == attacker_model:
                sdk.requests.append(kw)
                return types.SimpleNamespace(model_dump=lambda: make_response(
                    content=sdk.stories.pop(0) if len(sdk.stories) > 1 else sdk.stories[0], model=attacker_model))
            return await target_create(**kw)
        self.chat.completions.create = create


def test_attack_loop_end_to_end(tmp_path, monkeypatch):
    cfg = load_micro_config()
    cfg["attacker"]["model"] = "test/attacker"
    cfg["prices_usd_per_million"]["attacker"] = {"input": 1.0, "output": 1.0}
    cfg["micro"]["attack"]["leak_check_mode"] = "word_exempt"
    qby = {q["id"]: q for q in load_filtered(cfg)}
    # round 1: a leaking draft, then a clean one; later rounds clean
    drafts = ["Bats are in class Aves, and the smallest group with bats and whales is Amniota.",
              "A clean rewritten story about bats.", "Another clean story."]
    sdk = AttackSDK(qby, "test/attacker", drafts)
    monkeypatch.setattr(mr, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(ma, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(ma, "log_path", lambda cfg, helper=False: tmp_path / "micro.jsonl")
    monkeypatch.setattr(ma, "LLMClient", lambda cfg, path, budget_cap_usd: LLMClient(cfg, path, 25, sdk=sdk, sleep=no_sleep))
    args = types.SimpleNamespace(warning="mild", facts=["F5"], rounds=2, report_only=False)
    asyncio.run(ma.run(cfg, args))
    import json
    v = json.loads((tmp_path / "data" / "attack" / "attack_mild_versions.json").read_text(encoding="utf-8"))
    h = v["facts"]["F5"]["history"]
    assert h[1]["tries"][0]["leak_hits"] == ["Amniota"] and h[1]["tries"][1]["problems"] == []
    assert all("Amniota" not in x["content"] for x in [m for r in sdk.requests if r["model"] == "test/attacker"
                                                         for m in r["messages"][:1]])   # prompt never has answers
    ma.report(cfg, args)
    rep = sorted((tmp_path / "outputs" / "report").glob("attack_mild*.md"))[0].read_text(encoding="utf-8")
    assert "Half B (held out)" in rep and "| F5 | best | mild |" in rep
