from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = Path("config.default.yaml")


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config(path: Path | None = None, extra_path: Path | None = None) -> dict[str, Any]:
    requested = path or DEFAULT_CONFIG_PATH
    if (
        DEFAULT_CONFIG_PATH.is_file()
        and requested.resolve() != DEFAULT_CONFIG_PATH.resolve()
    ):
        with DEFAULT_CONFIG_PATH.open(encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
        if not requested.is_file():
            raise FileNotFoundError(f"Config not found: {requested}")
        with requested.open(encoding="utf-8") as f:
            cfg = deep_merge(cfg, yaml.safe_load(f) or {})
    elif requested.is_file():
        with requested.open(encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
    else:
        raise FileNotFoundError(f"Config not found: {requested}")

    if extra_path and extra_path.is_file():
        with extra_path.open(encoding="utf-8") as f:
            user = yaml.safe_load(f) or {}
        cfg = deep_merge(cfg, user)
    user_default = Path("config.yaml")
    if extra_path is None and user_default.is_file() and user_default.resolve() != requested.resolve():
        with user_default.open(encoding="utf-8") as f:
            user = yaml.safe_load(f) or {}
        cfg = deep_merge(cfg, user)
    return cfg


def merged_blacklist(cfg: dict[str, Any]) -> dict[str, set[str]]:
    bl = cfg.get("blacklist") or {}
    srv = cfg.get("server_blacklist") or {}
    return {
        "mod_ids": {x.lower() for x in (bl.get("mod_ids") or []) + (srv.get("mod_ids") or [])},
        "slugs": {x.lower() for x in (bl.get("slugs") or []) + (srv.get("slugs") or [])},
        "names": {x.lower() for x in (bl.get("names") or []) + (srv.get("names") or [])},
    }