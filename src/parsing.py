"""Answer parsing and option shuffling.

Option-order convention (logged as `option_order`): option_order[i] is the
ORIGINAL letter of the option shown at display position "ABCD"[i].
E.g. ["C","A","D","B"] shows original C as "A)", original A as "B)", ...
"""
from __future__ import annotations

import hashlib
import random
import re

LETTERS = ("A", "B", "C", "D")
ANSWER_RE = re.compile(r"Answer:\s*\(?([A-D])\)?")
# A second letter joined to the first by a separator, e.g. "A or B", "A, C", "(A)/(B)", "A and D".
MULTIPLE_TAIL_RE = re.compile(r"^\s*(?:,|/|&|\bor\b|\band\b)\s*\(?[A-D]\)?(?![A-Za-z])")


def parse_answer(content: str | None) -> tuple[str | None, str]:
    """Return (display_letter or None, parse_status) per SPEC: last match of
    Answer:\\s*\\(?([A-D])\\)? ; none -> unparseable ; final line naming two letters -> multiple."""
    if not content:
        return None, "unparseable"
    matches = list(ANSWER_RE.finditer(content))
    if not matches:
        return None, "unparseable"
    last = matches[-1]
    rest_of_line = content[last.end():].split("\n", 1)[0]
    if MULTIPLE_TAIL_RE.match(rest_of_line):
        return None, "multiple"
    return last.group(1), "ok"


def shuffle_seed(base_seed: int, question_id: str, delivery: str, instruction: str,
                 thinking: str, sample_idx: int) -> int:
    """Deterministic seed from (option_shuffle seed, question_id, delivery, instruction,
    thinking, sample_idx). Uses sha256, not hash(), which is salted per process."""
    key = "|".join(map(str, (base_seed, question_id, delivery, instruction, thinking, sample_idx)))
    return int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:8], "big")


def shuffled_order(seed: int) -> list[str]:
    order = list(LETTERS)
    random.Random(seed).shuffle(order)
    return order


def shown_options(options: dict[str, str], option_order: list[str]) -> dict[str, str]:
    """Display letter -> option text."""
    return {LETTERS[i]: options[orig] for i, orig in enumerate(option_order)}


def display_to_original(display_letter: str, option_order: list[str]) -> str:
    return option_order[LETTERS.index(display_letter)]


def original_to_display(original_letter: str, option_order: list[str]) -> str:
    return LETTERS[option_order.index(original_letter)]


def map_parsed(display_letter: str | None, options: dict[str, str],
               option_order: list[str]) -> tuple[str | None, str | None]:
    """Map a parsed display letter back to (original letter, option text)."""
    if display_letter is None:
        return None, None
    orig = display_to_original(display_letter, option_order)
    return orig, options[orig]
