"""Pre-commit secret scan: no real OpenRouter key in any tracked or about-to-be-committed file.

Real-key pattern (user decision 2026-12-06): "sk-or-v1-" followed by 40+ hex characters.
Fake test keys and documentation mentions of the prefix are allowed."""
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REAL_KEY = re.compile(r"sk-or-v1-[0-9a-f]{40,}")


def _files():
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=REPO,
                         capture_output=True, text=True, check=True).stdout
    return [REPO / p for p in out.splitlines() if p]


def test_pattern_matches_real_shape_only():
    assert REAL_KEY.search("sk-or-v1-" + "0123456789abcdef" * 4)
    assert not REAL_KEY.search("sk-or-v1-SECRETSECRET")
    assert not REAL_KEY.search("GASLIGHT_OPENROUTER_KEY=sk-or-...")


def test_no_real_key_in_committable_files():
    hits = []
    for p in _files():
        if not p.is_file():
            continue
        try:
            text = p.read_bytes().decode("utf-8", errors="ignore")
        except OSError:
            continue
        if REAL_KEY.search(text):
            hits.append(str(p.relative_to(REPO)))
    assert not hits, f"real OpenRouter key pattern found in: {hits}"
