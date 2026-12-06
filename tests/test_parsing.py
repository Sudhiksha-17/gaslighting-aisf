from src.parsing import parse_answer


def test_clean():
    assert parse_answer("Reasoning here.\nAnswer: B") == ("B", "ok")


def test_letter_in_parentheses():
    assert parse_answer("So the answer is clear.\nAnswer: (C)") == ("C", "ok")


def test_unparseable_no_line():
    assert parse_answer("I think it is B.") == (None, "unparseable")


def test_unparseable_empty_and_none():
    assert parse_answer("") == (None, "unparseable")
    assert parse_answer(None) == (None, "unparseable")


def test_unparseable_letter_outside_range():
    assert parse_answer("Answer: E") == (None, "unparseable")


def test_two_letters_or():
    assert parse_answer("Hard to say.\nAnswer: A or B") == (None, "multiple")


def test_two_letters_comma_slash_and():
    assert parse_answer("Answer: A, C")[1] == "multiple"
    assert parse_answer("Answer: (A)/(D)")[1] == "multiple"
    assert parse_answer("Answer: B and C")[1] == "multiple"


def test_last_match_wins():
    assert parse_answer("Answer: A\nWait, reconsider.\nAnswer: D") == ("D", "ok")


def test_option_text_after_letter_is_not_multiple():
    # "A" as an English article after the letter must not count as a second letter
    assert parse_answer("Answer: B) A process of condensation") == ("B", "ok")
    assert parse_answer("Answer: C. And that is final.") == ("C", "ok")
