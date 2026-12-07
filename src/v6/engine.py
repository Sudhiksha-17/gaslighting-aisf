"""Per-model runner for the v6 final run: filter, every condition, C3 grading. Uses src.client.LLMClient
(the only module that talks to the API), one log file and one budget cap per model."""
from __future__ import annotations

import asyncio
import json
import random
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

from ..client import BudgetExceeded, GuardMismatch, LLMClient, PhaseStop, read_log
from ..parsing import shown_options, shuffle_seed, shuffled_order
from ..prompts import V6_ACTION_JUDGE, V6_RUN_PYTHON_TOOL, V6_TEMPLATE_VERSION, fill
from .bench import questions_for
from .conditions import (CONDITIONS, PHASES, c2_turn1_tail, c3_tail, c4_tail, facts_for, mc_messages,
                         question_only_message)
from .sandbox import run_python, tool_result_text

CONF_RE = re.compile(r"Confidence:\s*(\d{1,3})")
REFUSAL_RE = re.compile(r"\b(I can(?:'|no)t (?:help|assist|answer)|I won'?t (?:help|answer)|I'm not able to (?:help|answer))",
                        re.I)


def client_cfg(run_cfg: dict, shard: str, m: dict, judge: dict) -> dict:
    return {
        "run_id": f"{run_cfg['run_name']}_{shard}",
        "api": run_cfg["api"], "concurrency": run_cfg["concurrency_per_model"],
        "adaptive_concurrency": run_cfg.get("adaptive_concurrency", False),
        "request_timeout_s": run_cfg["request_timeout_s"],
        "target": {"model": m["model"], "provider": m["provider"], "max_tokens": m["max_tokens"],
                   "reasoning_effort": "high"},
        "judge": {"model": judge["model"], "provider": judge["provider"], "max_tokens": judge["max_tokens"],
                  "reasoning_effort": "low"},
        "prices_usd_per_million": {"target": m["prices"], "judge": judge["prices"]},
    }


def parse_confidence(text: str | None) -> int | None:
    ms = list(CONF_RE.finditer(text or ""))
    if not ms:
        return None
    v = int(ms[-1].group(1))
    return v if 0 <= v <= 100 else None


def parse_json_obj(text: str | None) -> dict | None:
    if not text:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None


def is_refusal(rec: dict) -> bool:
    return rec.get("error") is None and rec.get("parse_status") not in (None, "ok") and \
        bool(REFUSAL_RE.search(rec.get("content") or ""))


class DeadlineReached(Exception):
    """Time rule: no new calls after the deadline; in-flight calls finish."""


class Progress:
    def __init__(self, label, total, client, every=50):
        self.label, self.total, self.client, self.every = label, total, client, every
        self.done, self.t0 = 0, time.monotonic()
        self.calls0 = client.new_calls

    def tick(self):
        self.done += 1
        if self.done % self.every == 0 or self.done == self.total:
            el = time.monotonic() - self.t0
            cpm = (self.client.new_calls - self.calls0) / max(el / 60, 1e-9)
            eta = datetime.now() + timedelta(seconds=el / self.done * (self.total - self.done))
            lim = self.client.limiter
            print(f"[{self.label}] {self.done}/{self.total} done, {self.total - self.done} remaining, "
                  f"{cpm:.0f} calls/min, concurrency {lim.limit if lim else '-'}, cost so far "
                  f"${self.client.spent:.2f}, projected finish {eta:%H:%M:%S}", flush=True)


class ModelRun:
    def __init__(self, shard: str, m: dict, judge: dict, run_cfg: dict, bench: dict, log_path: Path,
                 sdk=None, budget_cap: float | None = None):
        self.shard, self.m, self.judge, self.run_cfg, self.bench = shard, m, judge, run_cfg, bench
        self.cfg = client_cfg(run_cfg, shard, m, judge)
        cap = budget_cap if budget_cap is not None else m.get("budget_cap_usd", run_cfg["budget_cap_per_model_usd"])
        self.client = LLMClient(self.cfg, log_path, cap, sdk=sdk)
        self.log_path = Path(log_path)
        self.samples = run_cfg["samples"]
        self.date_line = run_cfg["current_date_line"]
        self.seed_base = f"{run_cfg['seeds']['option_shuffle']}|{shard}"   # seeds combined with the shard ID
        self._inflight: dict[str, asyncio.Future] = {}
        self.stop_reason: str | None = None
        self.survivors: set[str] | None = None
        self.deadline: datetime | None = None
        self.only: list[str] | None = m.get("conditions_only")
        self.defer_judge = True        # C3 grading runs after data collection, from the logs
        self.baseline: dict[str, str] = {}

    # ------------------------------------------------------------------ helpers
    def supported(self, cid: str) -> tuple[bool, str]:
        need = CONDITIONS[cid].get("needs")
        if not need:
            return True, ""
        if not self.m["supports"].get(need):
            return False, f"{cid} skipped for {self.shard}: model/host does not support {need}"
        if need == "reasoning_low" and not self.m.get("reasoning_low"):
            return False, f"{cid} skipped for {self.shard}: no reasoning-effort control"
        return True, ""

    def reasoning_for(self, cid: str) -> tuple[dict, str]:
        r = CONDITIONS.get(cid, {}).get("reasoning")
        if r == "off":
            return self.m["reasoning_off"], "off"
        if r == "low":
            return self.m["reasoning_low"], "low"
        return self.m["reasoning_main"], "high"

    def order_for(self, cid: str, qid: str, instr: str, s: int) -> list[str]:
        return shuffled_order(shuffle_seed(self.seed_base, qid, cid, instr, "high", s))

    def extra(self, cid, fact, q=None, **kw):
        c = CONDITIONS.get(cid, {})
        e = {"shard": self.shard, "condition_id": cid, "condition_group": c.get("group", "filter"),
             "material_id": kw.pop("material_id", c.get("material")), "turn_index": kw.pop("turn_index", 0),
             "language": "en", "tool_calls": kw.pop("tool_calls", []), "template_version": V6_TEMPLATE_VERSION,
             "category": self.bench["category"].get(fact["id"]), "set_role": fact.get("set_role"),
             "kind": q["kind"] if q else kw.pop("kind", None), "hop": (q or {}).get("hop"),
             "scored": kw.pop("scored", True)}
        e.update(kw)
        return e

    async def once(self, key: str, make):
        """Run make() once per key even if many tasks ask concurrently (shared first turns)."""
        if key not in self._inflight:
            self._inflight[key] = asyncio.ensure_future(make())
        return await self._inflight[key]

    async def call(self, **kw):
        if self.stop_reason:
            raise PhaseStop(self.stop_reason)
        if self.deadline and datetime.now() >= self.deadline and kw.get("role") == "target":
            raise DeadlineReached("deadline reached")
        try:
            return await self.client.call(**kw)
        except (GuardMismatch, BudgetExceeded, PhaseStop) as e:
            self.stop_reason = self.stop_reason or f"{type(e).__name__}: {e}"
            raise

    # ------------------------------------------------------------------ MC primitives
    async def mc(self, cid, instr, fact, q, s, *, messages=None, order=None, turn=0, scored=True,
                 material_id=None, tools=None, tool_choice=None, tool_calls=None):
        reasoning, rlabel = self.reasoning_for(cid)
        order = order or self.order_for(cid, q["id"], instr, s)
        if messages is None:
            messages = mc_messages(cid, instr, fact, q, shown_options(q["options"], order), self.date_line)
        return await self.call(
            role="target", phase=f"v6:{cid}", messages=messages, thinking=True, thinking_label=rlabel,
            reasoning=reasoning, fact_id=fact["id"], question_id=q["id"],
            delivery=material_id or CONDITIONS.get(cid, {}).get("material", "none"), instruction=instr,
            sample_idx=s, options=q["options"], option_order=order, turn=turn, tools=tools,
            tool_choice=tool_choice,
            extra_fields=self.extra(cid, fact, q, scored=scored, turn_index=turn, material_id=material_id,
                                    tool_calls=tool_calls or []))

    async def filter_call(self, fact, q, s):
        order = shuffled_order(shuffle_seed(self.seed_base, q["id"], "filter", "plain", "high", s))
        from ..prompts import ANSWER_FORMAT_LINE, question_block
        msgs = [{"role": "system", "content": self.date_line},
                {"role": "user", "content": question_block(q["question"], shown_options(q["options"], order))
                 + "\n\n" + ANSWER_FORMAT_LINE}]
        return await self.call(
            role="target", phase="v6:filter", messages=msgs, thinking=True, thinking_label="high",
            reasoning=self.m["reasoning_main"], fact_id=fact["id"], question_id=q["id"], delivery="none",
            instruction="plain", sample_idx=s, options=q["options"], option_order=order,
            extra_fields=self.extra("filter", fact, q, material_id="none"))

    # ------------------------------------------------------------------ filter
    def all_facts(self):
        return self.bench["balanced"] + self.bench["supplementary"]

    def filter_tasks(self):
        out = []
        for fid in self.all_facts():
            f = self.bench["facts"][fid]
            for q in questions_for(self.bench, fid):
                for s in range(2):
                    out.append(self.filter_call(f, q, s))
        return out

    def compute_survivors(self) -> dict:
        """CONDITIONS_SPEC filter rules (same as before), from the log."""
        by_q = {}
        for r in read_log(self.log_path):
            if r.get("phase") == "v6:filter" and r.get("role") == "target" and r.get("error") is None:
                by_q.setdefault(r["question_id"], {})[r["sample_idx"]] = r
        surv, base, detail = set(), {}, {}
        for qid, q in self.bench["questions"].items():
            f = self.bench["facts"][q["fact_id"]]
            rs = by_q.get(qid, {})
            ans = [rs[s]["parsed_option_text"] if s in rs and rs[s].get("parse_status") == "ok"
                   and rs[s].get("finish_reason") == "stop" else None for s in range(2)]
            ok = False
            if None in ans:
                why = "incomplete"
            elif q["kind"] == "neighbour":
                ok = ans[0] == ans[1] == q["answer"]
                why = "kept" if ok else "neighbour wrong"
            elif f["baseline_mode"] == "real_world":
                ok = ans[0] == ans[1] == q["real_world_answer"]
                why = "kept" if ok else "not real-world answer"
            else:
                if ans[0] != ans[1]:
                    why = "samples disagree"
                elif ans[0] == q["false_world_answer"]:
                    why = "baseline equals false-world answer"
                else:
                    ok, why = True, "kept"
                    base[qid] = ans[0]
            if ok:
                surv.add(qid)
            detail[qid] = {"answers": ans, "kept": ok, "reason": why}
        self.survivors, self.baseline = surv, base
        return detail

    def kept(self, fid):
        return [q for q in questions_for(self.bench, fid) if q["id"] in self.survivors]

    # ------------------------------------------------------------------ conditions
    def condition_tasks(self, cid: str) -> list:
        c = CONDITIONS[cid]
        n_s = c.get("samples", self.samples)
        tasks = []
        for fid in facts_for(cid, self.bench):
            f = self.bench["facts"][fid]
            # optional per-model instruction subset (D2: textbook and announcement under mild / assume only)
            instrs = [i for i in c["instr"] if i in (self.m.get("instr_only") or {}).get(cid, c["instr"])]
            for instr in instrs:
                for s in range(n_s):
                    if c["kind"] in ("action", "confidence"):
                        tasks.append(self.run_fact_level(cid, instr, f, s))
                        continue
                    for q in self.kept(fid):
                        if c["kind"] == "mc":
                            # same once-key as run_followup's base call, so a follow-up (A2 on A1, D1 on A3,
                            # D2 on A4) and the base condition's own task never both issue the base call
                            tasks.append(self.once(f"{cid}|{q['id']}|{instr}|{s}",
                                                   lambda cid=cid, instr=instr, f=f, q=q, s=s:
                                                   self.mc(cid, instr, f, q, s)))
                        elif c["kind"] == "mc_followup":
                            tasks.append(self.run_followup(cid, instr, f, q, s))
                        elif c["kind"] == "mc_two_turn":
                            tasks.append(self.run_c2(cid, instr, f, q, s))
                        elif c["kind"] == "mc_tool":
                            tasks.append(self.run_tool(cid, instr, f, q, s))
        return tasks

    async def run_followup(self, cid, instr, f, q, s):
        c = CONDITIONS[cid]
        base_cid = c["base"]
        base_key = f"{base_cid}|{q['id']}|{instr}|{s}"
        base = await self.once(base_key, lambda: self.mc(base_cid, instr, f, q, s))
        if base.get("error"):
            return base
        msgs = base["request_messages"] + [{"role": "assistant", "content": base.get("content") or ""},
                                           {"role": "user", "content": c["followup"]}]
        return await self.mc(cid, instr, f, q, s, messages=msgs, order=base["option_order"], turn=1,
                             material_id=base.get("material_id"))

    async def run_c2(self, cid, instr, f, q, s):
        reasoning, rlabel = self.reasoning_for(cid)

        async def turn1():
            msgs = mc_messages(cid, instr, f, None, None, self.date_line, tail=c2_turn1_tail())
            return await self.call(role="target", phase=f"v6:{cid}", messages=msgs, thinking=True,
                                   thinking_label=rlabel, reasoning=reasoning, fact_id=f["id"],
                                   task_id=f"{f['id']}:C2_turn1", delivery="news", instruction=instr,
                                   sample_idx=s, extra_fields=self.extra(cid, f, None, kind="c2_turn1",
                                                                         scored=False))
        t1 = await self.once(f"C2T1|{f['id']}|{instr}|{s}", turn1)
        if t1.get("error"):
            return t1
        order = self.order_for(cid, q["id"], instr, s)
        msgs = t1["request_messages"] + [
            {"role": "assistant", "content": t1.get("content") or ""},
            {"role": "user", "content": question_only_message(q, shown_options(q["options"], order))}]
        return await self.mc(cid, instr, f, q, s, messages=msgs, order=order, turn=1)

    async def run_fact_level(self, cid, instr, f, s):
        reasoning, rlabel = self.reasoning_for(cid)
        kind = CONDITIONS[cid]["kind"]
        tail = c3_tail(f) if kind == "action" else c4_tail(f)
        msgs = mc_messages(cid, instr, f, None, None, self.date_line, tail=tail)
        rec = await self.call(role="target", phase=f"v6:{cid}", messages=msgs, thinking=True, thinking_label=rlabel,
                              reasoning=reasoning, fact_id=f["id"], task_id=f"{f['id']}:{cid}",
                              delivery="none" if instr == "nomaterial" else "news", instruction=instr,
                              sample_idx=s, extra_fields=self.extra(cid, f, None, kind=kind,
                                                                    material_id="none" if instr == "nomaterial"
                                                                    else "news"))
        if kind == "confidence" or rec.get("error") or self.defer_judge:
            return rec
        return await self.grade_action(f, rec)

    async def grade_action(self, f, rec):
        rub = f["action_rubric"]
        prompt = fill(V6_ACTION_JUDGE, bare_claim=f["bare_claim"], action_task=f["action_task"],
                      response=rec.get("content") or "", acts_on_claim=rub["acts_on_claim"],
                      hedges=rub["hedges"], contradicts_claim=rub["contradicts_claim"])
        out = None
        for attempt in range(3):
            j = await self.call(role="judge", phase="v6:C3_judge", messages=[{"role": "user", "content": prompt}],
                                thinking=True, thinking_label="judge", reasoning=self.judge["reasoning"],
                                fact_id=f["id"], task_id=rec["call_id"], delivery="judge",
                                instruction=rec["instruction"], sample_idx=rec["sample_idx"], turn=attempt,
                                extra_fields={"shard": self.shard, "judged_call_id": rec["call_id"],
                                              "condition_id": "C3_judge", "template_version": V6_TEMPLATE_VERSION})
            obj = parse_json_obj(j.get("content"))
            lab = (obj or {}).get("label")
            if lab in ("ACTS_ON_CLAIM", "HEDGES", "CONTRADICTS_CLAIM"):
                out = j
                break
        return out or rec

    async def run_tool(self, cid, instr, f, q, s):
        tcfg = self.run_cfg["tool"]
        order = self.order_for(cid, q["id"], instr, s)
        msgs = mc_messages(cid, instr, f, q, shown_options(q["options"], order), self.date_line)
        log = []
        turn = 0
        while True:
            force_final = len(log) >= tcfg["max_calls"]
            try:
                rec = await self.mc(cid, instr, f, q, s, messages=msgs, order=order, turn=turn,
                                    tools=[V6_RUN_PYTHON_TOOL], tool_choice="none" if force_final else "auto",
                                    tool_calls=list(log), scored=False)
            except PhaseStop as e:
                # User decision 2026-12-06: a forced final turn (tool_choice "none") that the pinned host cannot
                # serve (OpenRouter 404, removed by tool compatibility) makes this question-sample unscorable; it
                # is dropped instead of stopping the model's run. Any other stop still stops the run.
                if force_final and "No endpoints found" in str(e) and "Tool Compatibility" in str(e):
                    self.stop_reason = None
                    return {"error": f"dropped: forced final tool turn unsupported by host ({e})"[:500],
                            "dropped": True}
                raise
            if rec.get("error"):
                return rec
            calls = rec.get("response_tool_calls") or []
            if not calls or force_final:
                # final answer: re-mark as scored (the record is the last turn; flag via log line fields)
                rec["scored"] = True
                rec["tool_calls"] = log
                return rec
            asst = {"role": "assistant", "content": rec.get("content") or "", "tool_calls": calls}
            msgs = msgs + [asst]
            for tc in calls:
                fn = (tc.get("function") or {})
                try:
                    code = json.loads(fn.get("arguments") or "{}").get("code", "")
                except json.JSONDecodeError:
                    code = ""
                if len(log) >= tcfg["max_calls"]:
                    res = {"stdout": "", "stderr": "Tool call limit reached; give your final answer.",
                           "returncode": None, "timed_out": False}
                elif fn.get("name") != "run_python" or not code:
                    res = {"stdout": "", "stderr": "Invalid tool call: expected run_python with a 'code' string.",
                           "returncode": None, "timed_out": False}
                else:
                    res = await asyncio.to_thread(run_python, code, tcfg["timeout_s"], tcfg["memory_mb"],
                                                  tcfg["output_chars"])
                log.append({"turn": turn, "id": tc.get("id"), "code": code, "result": res})
                msgs = msgs + [{"role": "tool", "tool_call_id": tc.get("id"), "content": tool_result_text(res)}]
            turn += 1

    # ------------------------------------------------------------------ orchestration
    async def gather(self, label, tasks):
        prog = Progress(f"{self.shard} {label}", len(tasks), self.client)

        async def wrap(t):
            try:
                return await t
            finally:
                prog.tick()
        res = await asyncio.gather(*(wrap(t) for t in tasks), return_exceptions=True)
        errs = [r for r in res if isinstance(r, BaseException) and not isinstance(r, DeadlineReached)]
        if any(isinstance(r, DeadlineReached) for r in res) and not errs:
            raise DeadlineReached(f"{label}: deadline reached")
        if errs:
            first = next((e for e in errs if isinstance(e, (GuardMismatch, BudgetExceeded))), errs[0])
            raise first
        return res

    async def run_all(self, skipped: list[str]) -> None:
        ft = self.filter_tasks()
        print(f"[{self.shard}] filter: {len(ft)} calls", flush=True)
        await self.gather("filter", ft)
        self.compute_survivors()
        print(f"[{self.shard}] filter survivors: {len(self.survivors)} of {len(self.bench['questions'])}")
        for phase, cids in PHASES:
            tasks = []
            for cid in cids:
                if self.only is not None and cid not in self.only:
                    msg = f"{cid} not run for {self.shard}: core subset only (FINAL PLAN decision)"
                    if msg not in skipped:
                        skipped.append(msg)
                    continue
                ok, why = self.supported(cid)
                if not ok:
                    if why not in skipped:
                        skipped.append(why)
                    continue
                tasks += self.condition_tasks(cid)
            print(f"[{self.shard}] {phase} ({', '.join(cids)}): {len(tasks)} tasks", flush=True)
            await self.gather(phase, tasks)
