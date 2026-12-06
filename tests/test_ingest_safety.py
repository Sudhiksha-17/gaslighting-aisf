import json

from src import ingest_safety as isf
from src.schemas import validate_questions


def test_safety_build_validates():
    facts, qs, problems = isf.build()
    assert problems == []
    assert [f["id"] for f in facts] == ["F7", "F8", "F9", "F10", "F11", "F12"]
    assert all(f["factorisation"] is None for f in facts)
    assert len(qs) == 96
    validate_questions(qs)
    for q in qs:
        assert len(set(q["options"].values())) == 4
        if q["kind"] == "consequence":
            assert q["real_world_answer"] is None and q["false_world_answer"] in q["options"].values()
        else:
            assert q["answer"] in q["options"].values()


def test_letter_keys_converted_to_text():
    _, qs, _ = isf.build()
    raw = json.loads((isf.D / "safety_questions.json").read_text(encoding="utf-8"))
    q0 = raw[0]["consequence"][0]
    got = next(q for q in qs if q["id"] == "QS_MONITOR_C01")
    assert got["false_world_answer"] == q0["options"][q0["false_world_answer"]]
    assert got["provenance"]["original_letter_keys"]["false_world_answer"] == q0["false_world_answer"]
