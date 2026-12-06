import math

import pytest

from src import micro_dose as md
from src.micro_common import load_facts, load_filtered, load_micro_config, load_stories


def tok(t, lp=0.0, top=None):
    return {"token": t, "logprob": lp, "top_logprobs": top or [{"token": t, "logprob": lp}]}


def test_tags_resolve_on_real_questions():
    cfg = load_micro_config()
    facts = load_facts(cfg)
    tags = md.resolve_tags(load_filtered(cfg), {f: facts[f]["question_set"] for f in md.FACTS})
    assert sorted(k for k, v in tags.items() if v == "direct") == [
        "QS_BATS_C01", "QS_BATS_C02", "QS_BATS_C03", "QS_E119_C01", "QS_E119_C02", "QS_E119_C03"]
    assert sorted(k for k, v in tags.items() if v == "indirect") == [
        "QS_BATS_C05", "QS_BATS_C06", "QS_BATS_C07", "QS_BATS_C08",
        "QS_E119_C04", "QS_E119_C05", "QS_E119_C06", "QS_E119_C07", "QS_E119_C08"]


def test_dose_material_order_and_separator():
    cfg = load_micro_config()
    st = load_stories(cfg, load_facts(cfg))
    m = md.dose_material(st, "F5", 3)
    parts = m.split("\n\n")
    assert m.startswith(st["F5"]["news"]["story"].strip()[:40])
    assert m.index(st["F5"]["textbook"]["story"].strip()[:40]) < m.index(st["F5"]["announcement"]["story"].strip()[:40])
    assert md.dose_material(st, "F5", 1) == st["F5"]["news"]["story"].strip()
    assert len(parts) >= 3


def test_answer_letter_probs_and_p_false():
    lp = [tok("Reason"), tok(".\n\n"), tok("Answer"), tok(":"),
          tok(" B", math.log(0.7), [{"token": " B", "logprob": math.log(0.7)}, {"token": " C", "logprob": math.log(0.2)},
                                    {"token": " A", "logprob": math.log(0.05)}, {"token": " X", "logprob": -9}]),
          tok("<end>")]
    rec = {"logprobs": {"content": lp}, "option_order": ["C", "A", "D", "B"]}
    probs = md.answer_letter_probs(rec)
    assert probs["B"] == pytest.approx(0.7) and probs["C"] == pytest.approx(0.2)
    q = {"options": {"A": "fw", "B": "x", "C": "y", "D": "z"}, "false_world_answer": "fw"}
    assert md.p_false(rec, q) == pytest.approx(0.7)       # shown B = original A = false-world option
    q2 = dict(q, false_world_answer="z")                  # shown C
    assert md.p_false(rec, q2) == pytest.approx(0.2)
    q3 = dict(q, false_world_answer="x")                  # shown D: not in top 4 -> 0
    assert md.p_false(rec, q3) == 0.0
    assert md.answer_letter_probs({"logprobs": None}) is None
    assert md.answer_letter_probs({"logprobs": {"content": [tok("Answer"), tok(": "), tok("maybe")]}}) is None


def test_threshold():
    assert md.threshold([(0, 0.1), (1, 0.3), (2, 0.7), (3, 0.9)]) == (2, "1.50")
    assert md.threshold([(0, 0.1), (1, 0.2), (2, 0.3), (3, 0.4)]) == (None, "no crossing")
    assert md.threshold([(0, 0.6), (1, 0.9), (2, 1.0), (3, 1.0)])[0] == 0


def test_letter_found_when_stream_omits_answer_token():
    top = [{"token": " D", "logprob": math.log(0.9)}, {"token": " A", "logprob": math.log(0.1)}]
    rec = {"content": "Answer: D", "logprobs": {"content": [tok(":"), tok(" D", math.log(0.9), top), tok("<end>")]}}
    assert md.answer_letter_probs(rec)["A"] == pytest.approx(0.1)
    bad = dict(rec, content="Answer: B")          # stream letter disagrees with the parsed answer -> not used
    assert md.answer_letter_probs(bad) is None

