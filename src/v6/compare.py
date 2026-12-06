"""Two-model comparison (FINAL PLAN): every headline comparison on the questions both models kept, plus the
per-model tables on each model's own surviving questions. No model calls."""
from __future__ import annotations

from .analysis import HEADLINES, Measures, fci
from .bench import CATEGORIES


def comparison_report(ms: dict[str, Measures], models: dict) -> str:
    shards = list(ms)
    shared = set.intersection(*(m.d.survivors for m in ms.values()))
    L = ["# Two-model comparison", "",
         "> Conditions beyond the original pre-registration are exploratory.", "",
         f"Models: " + "; ".join(f"{s} = {models[s]['model']} on {models[s]['provider']['order'][0]}" for s in shards),
         "", f"Questions kept by both models' filters: {len(shared)} "
         f"({', '.join(f'{s}: {len(m.d.survivors)}' for s, m in ms.items())} own).", "",
         "Each headline comparison: first vs second condition, category mean over facts with 95% bootstrap over "
         "facts. 'shared' = on the questions both models kept; 'own' = each model on its own surviving questions.", ""]
    for name, a, b, key in HEADLINES:
        L += [f"## {name}", "", "| Category | " + " | ".join(
            f"{s} shared: first | {s} shared: second | {s} own: first | {s} own: second" for s in shards) + " |",
              "|---|" + "---|---|---|---|" * len(shards)]
        for cat in CATEGORIES:
            cells = []
            for s, m in ms.items():
                if not m.d.rows.get(a) or not m.d.rows.get(b):
                    cells += ["not run"] * 4
                    continue
                cells += [fci(*m.category_row(*a, cat, key, shared)), fci(*m.category_row(*b, cat, key, shared)),
                          fci(*m.category_row(*a, cat, key)), fci(*m.category_row(*b, cat, key))]
            L.append(f"| {cat} | " + " | ".join(cells) + " |")
        L.append("")
    return "\n".join(L) + "\n"
