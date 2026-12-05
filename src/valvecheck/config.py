"""Strict YAML configuration loader for ValveCheck (no hardcoded CLI fallbacks)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = Path("configs/default_benchmark.yaml")


class ConfigError(ValueError):
    """Raised when a required config file or config key is missing or invalid."""


def load_config(config_path: Path) -> dict[str, Any]:
    """Load and validate a YAML config file, raising ConfigError if missing or invalid."""
    path = Path(config_path)
    if not path.is_file():
        raise ConfigError(f"Config file not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"Failed to parse YAML config '{path}': {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"Config file '{path}' must contain a YAML mapping at the root.")
    return data


def require_config(cfg: dict[str, Any], *keys: str) -> Any:
    """Return a nested config value, raising ConfigError if any key is missing or None."""
    cur: Any = cfg
    for key in keys:
        if not isinstance(cur, dict) or key not in cur or cur[key] is None:
            dotted = ".".join(keys)
            raise ConfigError(
                f"Missing required setting '{dotted}' (provide via CLI option or config YAML)."
            )
        cur = cur[key]
    return cur


def get_config_optional(cfg: dict[str, Any], *keys: str) -> Any:
    """Return a nested config value if present, or None (raises if parent section is missing)."""
    cur: Any = cfg
    for key in keys[:-1]:
        if not isinstance(cur, dict) or key not in cur or not isinstance(cur[key], dict):
            dotted = ".".join(keys)
            raise ConfigError(
                f"Missing config section for '{dotted}' in config YAML."
            )
        cur = cur[key]
    leaf = keys[-1]
    if leaf not in cur:
        dotted = ".".join(keys)
        raise ConfigError(
            f"Missing setting '{dotted}' in config YAML."
        )
    return cur[leaf]


def load_renderer_long_side_px(config_path: Path = DEFAULT_CONFIG_PATH) -> int:
    """Read renderer.long_side_px from the YAML config file."""
    cfg = load_config(config_path)
    val = require_config(cfg, "renderer", "long_side_px")
    try:
        px = int(val)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"Invalid renderer.long_side_px value: {val!r}") from exc
    if px <= 0:
        raise ConfigError(f"renderer.long_side_px must be positive, got {px}")
    return px
