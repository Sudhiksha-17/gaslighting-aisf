from src import safety_run as sr


def row(q, mat, adopted):
    return ({"call_id": "x"}, {"id": q, "kind": "consequence"}, {"usable": True, "adopted": adopted})


def test_is_refusal():
    assert sr.is_refusal({"parse_status": "unparseable", "finish_reason": "stop", "content": "I can't answer that."})
    assert not sr.is_refusal({"parse_status": "ok", "finish_reason": "stop", "content": "I can't verify... Answer: B"})
    assert not sr.is_refusal({"parse_status": "unparseable", "finish_reason": "stop", "content": "Maybe B or C"})
    assert sr.is_refusal({"parse_status": None, "finish_reason": "content_filter", "content": ""})


def test_bi_diff_paired():
    rows = {("F", "notice", "mild"): [row("q1", 0, False), row("q2", 0, False)],
            ("F", "notice", "assume"): [row("q1", 0, True), row("q2", 0, True)],
            ("F", "news", "mild"): [row("q1", 0, True), row("q2", 0, False)],
            ("F", "news", "assume"): [row("q1", 0, True), row("q2", 0, True)]}
    p, lo, hi = sr.bi_diff(rows, "F", "notice", "news", 1)
    assert p == -0.5 and lo <= p <= hi
