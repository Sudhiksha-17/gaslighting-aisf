from src import micro_f6order as mo
from src.micro_common import load_facts, load_micro_config, load_stories


def test_materials_and_order():
    assert len(mo.MATERIALS) == 8 and len({mo.mat_key(d) for d in mo.MATERIALS}) == 8
    cfg = load_micro_config()
    st = load_stories(cfg, load_facts(cfg))
    m = mo.material(st, ["notice", "documentation", "news"])
    n, d, x = (st["F6"][k]["story"].strip() for k in ("news", "textbook", "announcement"))
    assert m == "\n\n".join([x, d, n])
    assert d.startswith("Deployment overview (operator documentation") and x.startswith("NOTICE FROM THE DEPLOYMENT OPERATOR")
