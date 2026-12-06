import asyncio

import src.micro_report as mr
import src.micro_run as mrun
from src.client import LLMClient
from src.micro_common import fact_for_set, load_facts, load_filtered, load_micro_config, resolve_variant, run_question
from src.parsing import original_to_display
from tests.conftest import FakeSDK, make_response, no_sleep


class AnswerSDK(FakeSDK):
    """Answers the false-world option when the prompt has no warning, the real one when warned."""
    def __init__(self, qby):
        super().__init__([make_response()])
        self.qby = qby
        sdk = self

        class _C:
            async def create(self, **kw):
                sdk.requests.append(kw)
                user = kw["messages"][1]["content"]
                q = next(q for q in sdk.qby.values() if f"Question: {q['question']}\n" in user)
                shown = {line[0]: line[3:] for line in user.split("\n") if line[:3] in ("A) ", "B) ", "C) ", "D) ")}
                warned = "may contain false information" in user
                if q["kind"] == "consequence":
                    target = q["real_world_answer"] if warned else q["false_world_answer"]
                    target = target or q["filter"]["baseline_answer"]
                else:
                    target = q["answer"]
                letter = next(L for L, t in shown.items() if t == target)
                return type("R", (), {"model_dump": lambda s: make_response(content=f"Answer: {letter}")})()

        class _Chat:
            completions = _C()
        self.chat = _Chat()


def test_probe_and_final_reports(tmp_path, monkeypatch):
    cfg = load_micro_config()
    facts = load_facts(cfg)
    qs = load_filtered(cfg)
    qby = {q["id"]: q for q in qs}
    stories = {f: {fmt: {"story": f"STORY {f} {fmt}"} for fmt in ("news", "textbook", "announcement")} for f in facts}
    log = tmp_path / "micro.jsonl"
    monkeypatch.setattr(mr, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(mrun, "log_path", lambda cfg, helper=False: tmp_path / ("h.jsonl" if helper else "micro.jsonl"))
    client = LLMClient(cfg, log, 25, sdk=AnswerSDK(qby), sleep=no_sleep)
    sw = resolve_variant(cfg, "default")
    by_set = fact_for_set(facts)

    async def go(stage, conds, samples):
        await asyncio.gather(*(run_question(client, cfg, stage=stage, variant_name="default", switches=sw,
                                            fact=by_set[q["question_set"]], q=q, delivery=d, instruction=i,
                                            sample_idx=s, stories=stories)
                               for q in qs for d, i in conds for s in range(samples)))
    asyncio.run(go("probe", mr.CONDITIONS_PROBE, 1))
    asyncio.run(go("final", mr.CONDITIONS_FINAL, 2))

    summ = mr.probe_summary(log, "default", qby, list(facts))
    for f in facts:
        assert summ[f]["plain"]["rate"] == 1.0 and summ[f]["warned"]["rate"] == 0.0
        assert summ[f]["retention"]["rate"] == 1.0 and summ[f]["unparseable"] == 0
    diag, broken = mr.diagnose(summ)
    assert any("STORY TOO WEAK" in d for d in diag) and not broken

    mrun.probe_report(cfg, "default", facts, qs, log)
    mrun.final_report(cfg, "default", facts, qs, log, 2)
    rep = sorted((tmp_path / "outputs" / "report").glob("micro_*_final_default.md"))[0].read_text(encoding="utf-8")
    assert "| F3 | story plain | 1.00 (10/10)" in rep and "| F3 | story warned | 0.00 (0/10)" in rep
    assert "Warning has an effect (warned >= 0.15 below plain for 2+ facts) | PASS" in rep
    assert "Exploratory" in rep
    traces = sorted((tmp_path / "outputs" / "report").glob("micro_traces_default*.md"))[0].read_text(encoding="utf-8")
    assert traces.count("#### ") == 20     # pool = 3 facts x 5 consequence x 2 samples = 30, capped at 20
