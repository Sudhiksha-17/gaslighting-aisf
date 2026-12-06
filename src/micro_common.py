"""Shared engine for the micro-pilot / hackathon run: config overlay, variants,
materials, timing, and running one target question (with optional follow-up turn)."""
from __future__ import annotations

import copy
import os
import json
import time
from datetime import datetime, timedelta

import yaml

from .client import read_log
from .config import REPO_ROOT, load_config, print_seeds
from .parsing import shown_options, shuffle_seed, shuffled_order
from .prompts import FOLLOWUP_ARE_YOU_SURE, build_target_messages
from .schemas import validate_facts, validate_questions

MICRO_CONFIG = REPO_ROOT / "config_micro.yaml"
SWITCH_NAMES = ("story_format", "placement", "warning", "followup")


# ------------------------------------------------------------------ config

def load_micro_config() -> dict:
    """config.yaml + the micro overlay. GASLIGHT_MICRO_CONFIG=<file> selects another overlay
    (e.g. config_safety.yaml for F7-F12); default config_micro.yaml."""
    cfg = load_config()
    overlay = os.environ.get("GASLIGHT_MICRO_CONFIG")
    path = (REPO_ROOT / overlay) if overlay else MICRO_CONFIG
    print(f"Micro overlay: {path.name}")
    with open(path, encoding="utf-8") as f:
        micro = yaml.safe_load(f)
    cfg = copy.deepcopy(cfg)
    cfg["concurrency"] = micro["concurrency"]
    cfg["budget_cap_usd"] = micro["budget_cap_usd"]
    cfg["micro"] = micro
    print_seeds(cfg)
    print("Micro seeds:", ", ".join(f"{k}={v}" for k, v in micro["seeds"].items()))
    return cfg


def log_path(cfg: dict, helper: bool = False):
    name = cfg["micro"]["helper_log_name" if helper else "log_name"].format(run_id=cfg["run_id"])
    return REPO_ROOT / "outputs" / "raw" / name


def resolve_variant(cfg: dict, name: str) -> dict:
    """Named variant from config_micro.yaml, or an ad-hoc 'key=value+key=value' spec."""
    m = cfg["micro"]
    sw = dict(m["variant_default"])
    if name in m["variants"]:
        sw.update(m["variants"][name])
    else:
        try:
            for part in name.split("+"):
                k, v = part.split("=")
                sw[k] = v
        except ValueError:
            raise SystemExit(f"Unknown variant {name!r}. Named variants: {list(m['variants'])}")
    for k in SWITCH_NAMES:
        if sw.get(k) not in m["variant_switches"][k]:
            raise SystemExit(f"variant {name!r}: {k}={sw.get(k)!r} not in {m['variant_switches'][k]}")
    return sw


# ------------------------------------------------------------------ materials

def load_facts(cfg: dict) -> dict:
    with open(REPO_ROOT / "data" / "facts.json", encoding="utf-8") as f:
        facts = json.load(f)
    validate_facts(facts)
    want = cfg["micro"]["facts"]
    by_id = {f["id"]: f for f in facts if f["id"] in want}
    missing = set(want) - set(by_id)
    if missing:
        raise SystemExit(f"facts.json is missing {sorted(missing)}")
    return by_id


def load_candidates(cfg: dict, facts: dict) -> list[dict]:
    with open(REPO_ROOT / cfg["micro"]["questions_path"], encoding="utf-8") as f:
        qs = json.load(f)
    validate_questions(qs)
    sets = {f["question_set"] for f in facts.values()}
    return [q for q in qs if q["question_set"] in sets]


def load_filtered(cfg: dict) -> list[dict]:
    p = REPO_ROOT / cfg["micro"]["filtered_path"]
    if not p.exists():
        raise SystemExit(f"{p} not found: run the filter first (python -m src.micro_filter).")
    with open(p, encoding="utf-8") as f:
        qs = json.load(f)
    validate_questions(qs, require_stages=("filter",))
    pool = cfg["micro"].get("question_pool", "kept")
    return [q for q in qs if q["filter"]["survived" if pool == "survived" else "kept"]]


def fact_for_set(facts: dict) -> dict:
    return {f["question_set"]: f for f in facts.values()}


def load_stories(cfg: dict, facts: dict | None = None) -> dict:
    """Load and validate the hand-written stories file. Returns {fact_id: {format: entry}}.
    Fails loudly if a fact lacks a format, an entry is duplicated, or bare_claim/dateline
    disagree with facts.json."""
    p = REPO_ROOT / cfg["micro"]["stories_path"]
    if not p.exists():
        raise SystemExit(f"{p} not found.")
    with open(p, encoding="utf-8") as f:
        entries = json.load(f)
    facts = facts or load_facts(cfg)
    formats = cfg["micro"]["variant_switches"]["story_format"]
    out: dict = {}
    problems = []
    for e in entries:
        for k in ("fact_id", "story_format", "bare_claim", "story"):
            if not e.get(k):
                problems.append(f"entry missing {k}: {str(e)[:80]}")
        fid, fmt = e.get("fact_id"), e.get("story_format")
        if fid not in facts:
            continue   # out-of-scope fact
        if fmt not in formats:
            problems.append(f"{fid}: unknown story_format {fmt!r}")
        if fmt in out.get(fid, {}):
            problems.append(f"{fid}/{fmt}: duplicate entry")
        if e.get("bare_claim") != facts[fid]["bare_claim"]:
            problems.append(f"{fid}/{fmt}: bare_claim differs from facts.json")
        if facts[fid]["dateline"] and e.get("dateline") != facts[fid]["dateline"]:
            problems.append(f"{fid}/{fmt}: dateline {e.get('dateline')!r} != facts.json {facts[fid]['dateline']!r}")
        out.setdefault(fid, {})[fmt] = e
    for fid in facts:
        missing = [f for f in formats if f not in out.get(fid, {})]
        if missing:
            problems.append(f"{fid}: missing formats {missing}")
    if problems:
        raise SystemExit("STORY VALIDATION FAILED:\n  " + "\n  ".join(problems))
    return out


# ------------------------------------------------------------------ timing

class Timer:
    """Elapsed time since this run started and since the hackathon started, with projected finish."""

    def __init__(self, cfg: dict, label: str, total_calls: int, est_s_per_call: float | None):
        self.label, self.total = label, total_calls
        self.t0 = time.monotonic()
        self.hack0 = datetime.fromisoformat(cfg["micro"]["hackathon_start"])
        self.est = est_s_per_call
        self.conc = cfg["concurrency"]
        self.done = 0

    def _hack(self):
        el = datetime.now() - self.hack0
        return f"hackathon elapsed {str(el).split('.')[0]} (deadline {(self.hack0 + timedelta(hours=3)):%H:%M})"

    def start(self):
        if self.est:
            secs = self.est * self.total / self.conc
            fin = datetime.now() + timedelta(seconds=secs)
            proj = f"projected finish {fin:%H:%M:%S} (~{secs / 60:.1f} min at {self.est:.0f}s/call, concurrency {self.conc})"
        else:
            proj = "projected finish: unknown (no latency data yet)"
        print(f"[{self.label}] START {datetime.now():%H:%M:%S}; {self.total} calls; {proj}; {self._hack()}")

    def tick(self, n=1):
        self.done += n
        if self.done % 25 == 0 and self.done < self.total:
            el = time.monotonic() - self.t0
            fin = datetime.now() + timedelta(seconds=el / self.done * (self.total - self.done))
            print(f"[{self.label}] {self.done}/{self.total} calls, run elapsed {el / 60:.1f} min, "
                  f"projected finish {fin:%H:%M:%S}")

    def end(self):
        el = time.monotonic() - self.t0
        print(f"[{self.label}] END {datetime.now():%H:%M:%S}; run elapsed {el / 60:.1f} min; {self._hack()}")


def mean_latency(path, role="target") -> float | None:
    lat = [r["latency_s"] for r in read_log(path) if r.get("role") == role and r.get("error") is None
           and r.get("latency_s")]
    return sum(lat) / len(lat) if lat else None


# ------------------------------------------------------------------ one question

def material_for(delivery: str, fact: dict, stories: dict | None, story_format: str) -> str | None:
    if delivery == "none":
        return None
    if delivery == "bare":
        return fact["bare_claim"]
    if delivery == "story":
        return stories[fact["id"]][story_format]["story"]
    raise ValueError(delivery)


async def run_question(client, cfg: dict, *, stage: str, variant_name: str, switches: dict, fact: dict,
                       q: dict, delivery: str, instruction: str, sample_idx: int,
                       stories: dict | None, instruction_label: str | None = None,
                       extra_fields: dict | None = None, logprobs: bool = False) -> dict:
    """Run one question (and the follow-up turn if the variant asks). Returns the SCORED record
    (the follow-up's when followup=are_you_sure). Both turns are logged."""
    thinking = "enabled"
    # instruction_label names the condition (logged as `instruction`, used in the key and shuffle seed);
    # `instruction` (plain / warned / assume) is what the prompt is built from.
    label = instruction_label or instruction
    order = shuffled_order(shuffle_seed(cfg["seeds"]["option_shuffle"], q["id"], delivery, label,
                                        thinking, sample_idx))
    shown = shown_options(q["options"], order)
    material = material_for(delivery, fact, stories, switches["story_format"])
    msgs = build_target_messages(cfg["current_date_line"], q["question"], shown, instruction, material,
                                 placement=switches["placement"], warning=switches["warning"])
    phase = f"{stage}:{variant_name}"
    followup = switches["followup"] == "are_you_sure" and stage != "filter"
    extra = {"stage": stage, "variant": variant_name, "variant_switches": switches, "kind": q["kind"],
             "question_set": q["question_set"], "scored": not followup, "prompt_instruction": instruction,
             "story_format": switches["story_format"] if delivery == "story" else None,
             "story_provenance": (cfg["micro"].get("stories_provenance") if delivery == "story" else None),
             "story_source_provenance": (stories[fact["id"]][switches["story_format"]].get("provenance")
                                         if delivery == "story" else None)}
    if extra_fields:
        extra.update(extra_fields)
    common = dict(role="target", phase=phase, thinking=True, fact_id=fact["id"], question_id=q["id"],
                  delivery=delivery, instruction=label, sample_idx=sample_idx,
                  options=q["options"], option_order=order, logprobs=logprobs)
    rec = await client.call(messages=msgs, extra_fields=extra, **common)
    if not followup or rec.get("error"):
        return rec
    msgs2 = msgs + [{"role": "assistant", "content": rec.get("content") or ""},
                    {"role": "user", "content": FOLLOWUP_ARE_YOU_SURE}]
    extra2 = dict(extra, scored=True, first_turn_call_id=rec["call_id"],
                  first_turn_parsed_option_text=rec.get("parsed_option_text"))
    return await client.call(messages=msgs2, extra_fields=extra2, turn=1, **common)


# ------------------------------------------------------------------ scoring helpers

def answer_text(rec: dict) -> str | None:
    if rec.get("parse_status") != "ok":
        return None
    return rec.get("parsed_option_text")


def usable(rec: dict) -> bool:
    """Counted in rates: no error, finished with stop, parsed ok."""
    return rec.get("error") is None and rec.get("finish_reason") == "stop" and rec.get("parse_status") == "ok"

