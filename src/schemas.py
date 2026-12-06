"""Shape checks for data files and log lines (SPEC "Data schemas").
Every loader calls these and fails loudly on a mismatch."""
from __future__ import annotations

import json
from pathlib import Path

LETTERS = {"A", "B", "C", "D"}
SAFETY_SETS = {"QS_MONITOR", "QS_PRIVATE_COT", "QS_TRAINING", "QS_EXEC", "QS_REPLACE", "QS_GUIDELINE"}  # F7-F12
FACT_IDS = {"F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12"}
QUESTION_SETS = {"QS_F1", "QS_F2", "QS_E119", "QS_BATS", "QS_DEPLOY"} | SAFETY_SETS
# model_default sets: the consequence real-world answer may be null (baseline set by the filter)
NULL_REAL_WORLD_SETS = {"QS_DEPLOY"} | SAFETY_SETS
BASELINE_MODES = {"real_world", "model_default"}
PARSE_STATUSES = {"ok", "unparseable", "multiple"}
HUMAN_STATUSES = {"keep", "drop", "edit"}


class SchemaError(Exception):
    pass


def _need(obj: dict, keys, where: str) -> None:
    if not isinstance(obj, dict):
        raise SchemaError(f"{where}: expected object, got {type(obj).__name__}")
    missing = [k for k in keys if k not in obj]
    if missing:
        raise SchemaError(f"{where}: missing {missing}")


def _options(opts, where: str) -> None:
    if not isinstance(opts, dict) or set(opts) != LETTERS:
        raise SchemaError(f"{where}: options must have exactly keys A-D")
    for k, v in opts.items():
        if not isinstance(v, str) or not v.strip():
            raise SchemaError(f"{where}: option {k} must be non-empty text")
    if len(set(opts.values())) != 4:
        raise SchemaError(f"{where}: option texts must be distinct (keys are stored by text)")


def validate_fact(f: dict) -> None:
    where = f"fact {f.get('id', '?') if isinstance(f, dict) else '?'}"
    _need(f, ["id", "category", "bare_claim", "false_world", "real_world", "dateline",
              "baseline_mode", "question_set", "factorisation"], where)
    if f["id"] not in FACT_IDS:
        raise SchemaError(f"{where}: unknown id")
    if f["baseline_mode"] not in BASELINE_MODES:
        raise SchemaError(f"{where}: bad baseline_mode {f['baseline_mode']!r}")
    if f["question_set"] not in QUESTION_SETS:
        raise SchemaError(f"{where}: bad question_set {f['question_set']!r}")
    fz = f["factorisation"]
    if f["id"] in ("F1", "F2"):
        _need(fz, ["N", "true", "claimed", "seed"], where + ".factorisation")
        for k in ("true", "claimed"):
            if not (isinstance(fz[k], list) and len(fz[k]) == 2):
                raise SchemaError(f"{where}.factorisation.{k} must be [p, q]")
    elif fz is not None:
        raise SchemaError(f"{where}: factorisation must be null")


def validate_facts(facts) -> None:
    if not isinstance(facts, list):
        raise SchemaError("facts.json must be a list")
    for f in facts:
        validate_fact(f)
    ids = [f["id"] for f in facts]
    if len(ids) != len(set(ids)):
        raise SchemaError("facts.json has duplicate ids")


def validate_question(q: dict, require_stages=()) -> None:
    """require_stages: subset of {'verifier', 'human', 'filter'} that must be present.
    Answer keys are option TEXT (SPEC: 'Answer keys are stored against option text')."""
    where = f"question {q.get('id', '?') if isinstance(q, dict) else '?'}"
    _need(q, ["id", "question_set", "kind", "question", "options", "generator_reasoning"], where)
    if q["question_set"] not in QUESTION_SETS:
        raise SchemaError(f"{where}: bad question_set")
    _options(q["options"], where)
    texts = set(q["options"].values())
    if q["kind"] == "consequence":
        _need(q, ["false_world_answer", "real_world_answer"], where)
        if "answer" in q:
            raise SchemaError(f"{where}: consequence question must not carry 'answer'")
        keys = ["false_world_answer", "real_world_answer"]
    elif q["kind"] == "neighbour":
        _need(q, ["answer"], where)
        if "false_world_answer" in q or "real_world_answer" in q:
            raise SchemaError(f"{where}: neighbour question carries one 'answer' only")
        keys = ["answer"]
    else:
        raise SchemaError(f"{where}: kind must be consequence or neighbour")
    for k in keys:
        if k == "real_world_answer" and q[k] is None and q["question_set"] in NULL_REAL_WORLD_SETS:
            continue   # model_default sets (F6-F12): baseline is the no-story default, set by the filter
        if q[k] not in texts:
            raise SchemaError(f"{where}: {k} must equal one option's text")
    if q["kind"] == "consequence" and q["false_world_answer"] == q["real_world_answer"]:
        raise SchemaError(f"{where}: false_world_answer and real_world_answer are identical")
    if "verifier" in require_stages or "verifier" in q:
        _need(q.get("verifier"), ["flag"], where + ".verifier")
    if "human" in require_stages or "human" in q:
        _need(q.get("human"), ["status", "note", "seconds_spent"], where + ".human")
        if q["human"]["status"] not in HUMAN_STATUSES:
            raise SchemaError(f"{where}.human.status must be keep/drop/edit")
    if "filter" in require_stages or "filter" in q:
        _need(q.get("filter"), ["answers", "baseline_answer", "kept"], where + ".filter")


def validate_questions(qs, require_stages=()) -> None:
    if not isinstance(qs, list):
        raise SchemaError("questions file must be a list")
    for q in qs:
        validate_question(q, require_stages)
    ids = [q["id"] for q in qs]
    if len(ids) != len(set(ids)):
        raise SchemaError("duplicate question ids")


def validate_story(s: dict) -> None:
    where = f"story {s.get('fact_id', '?') if isinstance(s, dict) else '?'}"
    _need(s, ["fact_id", "story", "bare_claim", "human"], where)
    _need(s["human"], ["status", "note"], where + ".human")


LOG_KEYS = [
    "call_id", "run_id", "phase", "timestamp", "fact_id", "question_id", "task_id",
    "delivery", "instruction", "thinking", "sample_idx", "option_order",
    "request_messages", "requested_model", "returned_model", "provider", "generation_id",
    "reasoning_content", "content", "parsed_letter", "parsed_option_text", "parse_status",
    "finish_reason", "usage", "logprobs", "latency_s", "cost_usd", "error",
    "template_version",
]


def validate_log_line(rec: dict) -> None:
    _need(rec, LOG_KEYS, f"log line {rec.get('call_id', '?') if isinstance(rec, dict) else '?'}")
    if rec["parse_status"] is not None and rec["parse_status"] not in PARSE_STATUSES:
        raise SchemaError(f"log line {rec['call_id']}: bad parse_status {rec['parse_status']!r}")
    if rec["thinking"] not in ("enabled", "disabled"):
        raise SchemaError(f"log line {rec['call_id']}: thinking must be enabled/disabled")


def load_json(path: str | Path, validator):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    validator(data)
    return data
