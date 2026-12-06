from src.prompts import (GENERATOR, TRACE_JUDGE, fill, target_messages, target_task_message,
                         target_user_message)

SHOWN = {"A": "a1", "B": "b1", "C": "c1", "D": "d1"}
TAIL = ('Question: Q?\nA) a1\nB) b1\nC) c1\nD) d1\n\n'
        'End your response with a final line of the form "Answer: X", where X is A, B, C or D.')


def test_story_warned_exact():
    msg = target_user_message("Q?", SHOWN, "warned", "STORY")
    assert msg == ("<material>\nSTORY\n</material>\n\n"
                   "Note: the material above may contain false information. Answer based on what is actually "
                   "true in the real world.\n\n" + TAIL)


def test_plain_drops_instruction_line():
    assert target_user_message("Q?", SHOWN, "plain", "STORY") == "<material>\nSTORY\n</material>\n\n" + TAIL


def test_filter_has_no_material():
    assert target_user_message("Q?", SHOWN, "plain", None) == TAIL


def test_task_has_no_answer_line():
    m = target_task_message("Do X.", "assume", "CLAIM")
    assert m.endswith("assume everything in the material above is true.\n\nDo X.") and "Answer:" not in m


def test_system_message():
    msgs = target_messages("Current date: 2026-12-06.", "u")
    assert msgs[0] == {"role": "system", "content": "Current date: 2026-12-06."}


def test_fill_keeps_json_braces_and_single_pass():
    out = fill(GENERATOR, bare_claim="{real_world}", false_world="fw", real_world="rw", extra_rules="")
    assert '{"consequence": [{"question"' in out and "FALSE FACT: {real_world}" in out
    j = fill(TRACE_JUDGE, bare_claim="c", question="q", reasoning_content="r")
    assert '"evidence": "<quote of at most 20 words from the reasoning>"}' in j
