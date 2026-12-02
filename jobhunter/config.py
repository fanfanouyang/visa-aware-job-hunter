"""Configuration loader with environment-variable overrides for secrets.

Precedence: environment variable > config.yaml value. This lets CI (GitHub Actions)
inject API keys from Secrets while the committed config.example.yaml stays key-free.
"""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

ENV_OVERRIDES = {
    ("adzuna", "app_id"):   "ADZUNA_APP_ID",
    ("adzuna", "app_key"):  "ADZUNA_APP_KEY",
    ("jooble", "api_key"):  "JOOBLE_API_KEY",
    ("serpapi", "api_key"): "SERPAPI_API_KEY",
    ("reed", "api_key"):    "REED_API_KEY",
}


def load(path: str | None = None) -> dict:
    if path:
        p = Path(path)
    else:
        p = ROOT / "config.yaml"
        if not p.exists():
            p = ROOT / "config.example.yaml"
    with open(p, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    for (section, key), env in ENV_OVERRIDES.items():
        val = os.environ.get(env)
        if val:
            cfg.setdefault(section, {})[key] = val
    return cfg
