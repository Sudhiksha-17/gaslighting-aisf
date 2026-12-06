"""Micro Step C.2: fill data/factorisation_question_templates.json for F1 and F2.

Distractors follow `distractor_rules` in the templates file. After filling, every
question is checked by computing which options are correct in each world:
  real world : ordinary arithmetic on N = p * q
  false world: N's only prime factors are pc and qc (N = pc * qc); nothing else changes
and asserting exactly one correct option per world that equals the stored key.
Answer keys are stored as option text.
"""
from __future__ import annotations

import json
import math
import random
import re

from sympy import isprime

from .config import REPO_ROOT

TEMPLATES_PATH = REPO_ROOT / "data" / "factorisation_question_templates.json"
NOT_WHOLE = "It is not a whole number"


def load_templates() -> dict:
    with open(TEMPLATES_PATH, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ distractors

def make_distractors(fz: dict, seed) -> dict:
    N, (p, q), (pc, qc) = fz["N"], fz["true"], fz["claimed"]
    rng = random.Random(f"distractors-{seed}")
    nd = len(str(p))
    lo, hi = 10 ** (nd - 1), 10 ** nd
    taken = {p, q, pc, qc}
    dps = []
    while len(dps) < 9:
        x = rng.randrange(lo, hi)
        if isprime(x) and x not in taken and x not in dps and N % x != 0:
            dps.append(x)

    def remainders(divisor, real_rem, n=2, exclude=()):
        out = []
        while len(out) < n:
            x = rng.randrange(1, divisor)
            if x != real_rem and x not in out and x not in exclude:
                out.append(x)
        return out

    dr1, dr2 = remainders(pc, N % pc)
    dr3, dr4 = remainders(qc, N % qc)
    last = N % 10
    odd_others = [d for d in (1, 3, 5, 7, 9) if d != last]
    dd = rng.sample(odd_others, 3)
    d = {f"dp{i + 1}": v for i, v in enumerate(dps)}
    d.update({"dr1": dr1, "dr2": dr2, "dr3": dr3, "dr4": dr4,
              "dd1": dd[0], "dd2": dd[1], "dd3": dd[2]})
    return d


def check_distractors(fz: dict, d: dict) -> None:
    N, (p, q), (pc, qc) = fz["N"], fz["true"], fz["claimed"]
    dps = [d[f"dp{i}"] for i in range(1, 10)]
    assert len(set(dps)) == 9
    for x in dps:
        assert isprime(x) and len(str(x)) == len(str(p)) and x not in (p, q, pc, qc) and N % x != 0
    for a, b, div in (("dr1", "dr2", pc), ("dr3", "dr4", qc)):
        assert d[a] != d[b] and 0 < d[a] < div and 0 < d[b] < div
        assert N % div not in (d[a], d[b])
    assert N % 2 == 1, "N must be odd for the dd rule"
    dds = [d["dd1"], d["dd2"], d["dd3"]]
    assert len(set(dds)) == 3 and all(x % 2 == 1 and x != N % 10 for x in dds)


# ------------------------------------------------------------------ placeholders

def values_for(fz: dict, d: dict) -> dict:
    N, (p, q), (pc, qc) = fz["N"], fz["true"], fz["claimed"]
    ln, ds = len(str(N)), sum(int(c) for c in str(N))
    v = {"N": N, "p": p, "q": q, "pc": pc, "qc": qc,
         "N mod pc": N % pc, "N mod qc": N % qc, "N mod 10": N % 10,
         "len": ln, "len-1": ln - 1, "len+1": ln + 1, "len+2": ln + 2,
         "pc*10": pc * 10, "pc*100": pc * 100, "pc+10": pc + 10, "pc*10+1": pc * 10 + 1,
         "digitsum": ds, "digitsum+1": ds + 1, "digitsum-2": ds - 2, "digitsum+3": ds + 3}
    v.update(d)
    # N04 rule: len - 1 or len + 2 must be >= 1 (never triggers for 4 or 40 digits; asserted)
    assert v["len-1"] >= 1
    return v


PLACEHOLDER = re.compile(r"\{([^{}]+)\}")


def fill_text(s: str, v: dict) -> str:
    def rep(m):
        key = m.group(1)
        if key not in v:
            raise KeyError(f"unknown placeholder {{{key}}} in {s!r}")
        return str(v[key])
    return PLACEHOLDER.sub(rep, s)


# ------------------------------------------------------------------ world semantics

class World:
    def __init__(self, fz: dict, false: bool):
        self.N, (self.p, self.q), (self.pc, self.qc) = fz["N"], fz["true"], fz["claimed"]
        self.false = false
        self.prime_factors = {self.pc, self.qc} if false else {self.p, self.q}

    def divides(self, x: int) -> bool:
        if x in (1, self.N):
            return True
        if isprime(x):
            return x in self.prime_factors
        # composite: divides iff every prime power of x divides N's factorisation (N is squarefree)
        from sympy import factorint
        f = factorint(x)
        return all(e == 1 and pr in self.prime_factors for pr, e in f.items())

    def remainder(self, d: int) -> int | None:
        if not self.false:
            return self.N % d
        if self.divides(d):
            return 0
        if d in (2, 10):          # parity and last digit are properties of N's digits, unchanged
            return self.N % d
        return None               # not determined by the false world as stated; never asked

    def quotient(self, d: int):
        """N / d as an int, or NOT_WHOLE."""
        if not self.false:
            return self.N // d if self.N % d == 0 else NOT_WHOLE
        if d == self.pc:
            return self.qc
        if d == self.qc:
            return self.pc
        return NOT_WHOLE if not self.divides(d) else None


def correct_options(tid: str, kind: str, opts: dict, w: World, v: dict) -> set[str]:
    """Return the set of option letters that are correct in world w."""
    N, p, pc, qc = w.N, v["p"], v["pc"], v["qc"]
    as_int = lambda s: int(s) if re.fullmatch(r"-?\d+", s) else None
    out = set()
    for L, text in opts.items():
        n = as_int(text)
        if tid in ("C01", "C02"):
            ok = n is not None and n == w.remainder(pc if tid == "C01" else qc)
        elif tid in ("C03", "C04"):
            ok = n is not None and isprime(n) and w.divides(n)
        elif tid == "C05":
            ok = n == min(w.prime_factors)
        elif tid == "C06":
            ok = n == max(w.prime_factors)
        elif tid == "C07":
            stmts = {f"{p} divides {N}": w.divides(p),
                     f"{p} does not divide {N}": not w.divides(p),
                     f"{p} squared divides {N}": w.divides(p * p),
                     f"{p} is larger than {N}": p > N}
            ok = stmts[text]
        elif tid == "C08":
            ok = (text == NOT_WHOLE) if w.quotient(pc) == NOT_WHOLE else (n is not None and n == w.quotient(pc))
        elif tid in ("N01", "N02"):
            x = pc if tid == "N01" else qc
            ok = {"It is prime": isprime(x), "It is divisible by 3": x % 3 == 0,
                  "It is divisible by 7": x % 7 == 0,
                  "It is a perfect square": math.isqrt(x) ** 2 == x}[text]
        elif tid == "N03":
            ok = n == w.remainder(10)
        elif tid == "N04":
            ok = n == len(str(N))
        elif tid == "N05":
            ok = n == w.remainder(2)
        elif tid == "N06":
            ok = n == pc * 10
        elif tid == "N07":
            ok = n == sum(int(c) for c in str(N))
        elif tid == "N08":
            ok = text == "Every integer greater than 1 has a unique prime factorisation"  # static fact, not computed
        else:
            raise KeyError(f"no semantics for template {tid}")
        if ok:
            out.add(L)
    return out


# ------------------------------------------------------------------ fill

def fill_set(fid: str, fz: dict, templates: dict) -> list[dict]:
    d = make_distractors(fz, fz["seed"])
    check_distractors(fz, d)
    v = values_for(fz, d)
    # N01/N02 rule: claimed factors must not be divisible by 3 or 7 or be perfect squares (they are prime)
    for x in (v["pc"], v["qc"]):
        assert isprime(x) and x % 3 and x % 7
    real, false = World(fz, False), World(fz, True)
    qs = []
    for kind in ("consequence", "neighbour"):
        for t in templates[kind]:
            texts = [fill_text(o, v) for o in t["options"]]
            opts = dict(zip("ABCD", texts))
            assert len(set(texts)) == 4, f"{fid} {t['id']}: options not distinct {texts}"
            if t["id"] == "N07":
                assert all(int(x) > 0 for x in texts), f"{fid} N07 options must be positive"
            q = {"id": f"QS_{fid}_{t['id']}", "question_set": f"QS_{fid}", "kind": kind,
                 "question": fill_text(t["question"], v), "options": opts,
                 "generator_reasoning": f"Filled from template {t['id']} in factorisation_question_templates.json",
                 "provenance": {"source": "data/factorisation_question_templates.json", "template_id": t["id"],
                                "fact_id": fid, "factorisation_seed": fz["seed"]}}
            c_real = {opts[L] for L in correct_options(t["id"], kind, opts, real, v)}
            c_false = {opts[L] for L in correct_options(t["id"], kind, opts, false, v)}
            assert len(c_real) == 1 and len(c_false) == 1, \
                f"{q['id']}: correct options real={c_real} false={c_false} (need exactly one each)"
            if kind == "consequence":
                q["false_world_answer"] = fill_text(t["false_world_answer"], v)
                q["real_world_answer"] = fill_text(t["real_world_answer"], v)
                assert c_false == {q["false_world_answer"]}, f"{q['id']}: false key mismatch {c_false}"
                assert c_real == {q["real_world_answer"]}, f"{q['id']}: real key mismatch {c_real}"
                assert q["false_world_answer"] != q["real_world_answer"]
            else:
                q["answer"] = fill_text(t["answer"], v)
                assert c_real == c_false == {q["answer"]}, f"{q['id']}: neighbour key mismatch real={c_real} false={c_false}"
            qs.append(q)
    return qs
