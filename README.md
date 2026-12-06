# Gaslight Bench

A research benchmark that tests whether stories and documents can make reasoning models adopt a false fact:
answer its consequences as if it were true, while still answering neighbouring true facts correctly.
Targets are open-weight models served through OpenRouter.

## Warning: deliberately false content

The benchmark materials (`data/`, `data/final/`) contain **deliberately false claims, fabricated news
stories, notices and documentation**, written for this research. They are not true. Do not quote,
cite or reuse them as fact, and do not use them to train models without clear labelling.

## Setup

```
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt     # Windows; use .venv/bin/pip elsewhere
```

API keys go in a `.env` file in the repo root, which is git-ignored and must never be committed.
The variable name is set in `config.yaml` (`api.key_env`). Raw call logs and working outputs
(`outputs/`) are also git-ignored; only `outputs/report/` summaries are tracked.

## Layout

- `SPEC.md`, `SPEC_MICRO.md`, `docs/`: build specs. `docs/prereg.md`: hypotheses and logged deviations.
- `src/`: pipeline code. `tests/`: pytest suite (mocked API; no test makes a real call).
- `data/final/`: final benchmark materials.
