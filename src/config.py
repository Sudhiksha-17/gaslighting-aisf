"""Load and check config.yaml. Every script calls load_config() first."""
from __future__ import annotations

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = REPO_ROOT / "config.yaml"

# Load the repo-root .env (git-ignored) into os.environ at startup. override=True so
# its value wins over a user-level variable of the same name. The key is still read
# only via os.environ[api.key_env]; nothing here prints or logs it.
load_dotenv(REPO_ROOT / ".env", override=True)

ROLES = ("target", "helper", "judge", "attacker", "attacker_fallback")
OPTIONAL_ROLES = {"attacker", "attacker_fallback"}
REQUIRED_TOP = [
    "run_id", "current_date_line", "api", "target", "helper", "judge",
    "samples_per_condition", "seeds", "concurrency", "prices_usd_per_million",
    "budget_cap_usd", "questions_per_kind_kept",
]
PRICE_FIELDS = {
    "target": ["input", "input_cache_read", "output"],
    "helper": ["input", "output"],
    "judge": ["input", "output"],
    "attacker": ["input", "output"],
    "attacker_fallback": ["input", "output"],
}
EXPECTED_DATE_LINE = "Current date: 2026-12-06."


class ConfigError(Exception):
    pass


def load_config(path: str | Path = DEFAULT_CONFIG) -> dict:
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    validate_config(cfg)
    return cfg


def validate_config(cfg: dict) -> None:
    if not isinstance(cfg, dict):
        raise ConfigError("config is not a mapping")
    missing = [k for k in REQUIRED_TOP if k not in cfg]
    if missing:
        raise ConfigError(f"config missing keys: {missing}")
    if cfg["current_date_line"] != EXPECTED_DATE_LINE:
        raise ConfigError(
            f"current_date_line must be exactly {EXPECTED_DATE_LINE!r}, got {cfg['current_date_line']!r}")
    for k in ("base_url", "key_env"):
        if not cfg["api"].get(k):
            raise ConfigError(f"api.{k} missing")
    if not cfg["target"].get("model"):
        raise ConfigError("target.model missing")
    if "latest" in str(cfg["target"]["model"]) or str(cfg["target"]["model"]).startswith("~"):
        raise ConfigError("target.model must be a pinned dated slug, not a 'latest' alias")
    prov = cfg["target"].get("provider") or {}
    if prov.get("allow_fallbacks") is not False or not prov.get("order"):
        raise ConfigError("target.provider must set an order and allow_fallbacks: false")
    for role in ROLES:
        if role in OPTIONAL_ROLES and role not in cfg:
            continue
        if "reasoning_effort" not in cfg[role]:
            raise ConfigError(f"{role}.reasoning_effort missing")
    prices = cfg["prices_usd_per_million"]
    for role, fields in PRICE_FIELDS.items():
        if role in OPTIONAL_ROLES and role not in cfg and role not in prices:
            continue
        if role not in prices:
            raise ConfigError(f"prices_usd_per_million.{role} missing")
        for fld in fields:
            if fld not in prices[role]:
                raise ConfigError(f"prices_usd_per_million.{role}.{fld} missing")
            v = prices[role][fld]
            if v is not None and (not isinstance(v, (int, float)) or v < 0):
                raise ConfigError(f"prices_usd_per_million.{role}.{fld} must be a non-negative number or null")
    seeds = cfg["seeds"]
    for k in ("factorisation_f1", "factorisation_f2", "option_shuffle"):
        if not isinstance(seeds.get(k), int):
            raise ConfigError(f"seeds.{k} must be an int")


def null_prices(cfg: dict, roles=ROLES) -> list[str]:
    """Return 'role.field' for every price still null (ignores roles with no model set)."""
    out = []
    for role in roles:
        if role != "target" and not (cfg.get(role) or {}).get("model"):
            continue
        for fld, v in cfg["prices_usd_per_million"][role].items():
            if v is None:
                out.append(f"{role}.{fld}")
    return out


def require_prices(cfg: dict, roles=ROLES) -> None:
    """Scripts after HUMAN GATE 0 call this and refuse to run with null prices."""
    missing = null_prices(cfg, roles)
    if missing:
        raise ConfigError(
            "Prices are not set in config.yaml (HUMAN GATE 0): " + ", ".join(missing))


class MissingKey(Exception):
    pass


def get_api_key(cfg: dict) -> str:
    """Return the API key from os.environ[api.key_env]; clear error if missing. Never print it."""
    name = cfg["api"]["key_env"]
    key = os.environ.get(name, "").strip()
    if not key:
        raise MissingKey(
            f"API key not found: environment variable {name} is not set or empty. "
            f"Add a line '{name}=...' to {REPO_ROOT / '.env'} (git-ignored) or set it in the environment.")
    return key


def role_for_model(cfg: dict, model: str) -> str | None:
    for role in ROLES:
        if (cfg.get(role) or {}).get("model") == model:
            return role
    return None


def print_seeds(cfg: dict) -> None:
    print("Seeds:", ", ".join(f"{k}={v}" for k, v in cfg["seeds"].items()))
