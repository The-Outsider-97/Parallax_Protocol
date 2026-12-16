"""Parallax configuration facade using SLAI's canonical ConfigBinding.

Matches the public API of the Control and Prediction subsystem loaders in
SLAI-v.2.5. This module owns only the default Parallax YAML path and binding.
Parsing, duplicate-key handling, caching, locking, path resolution and
defensive copying remain in src.utils.configuration.

Requires the maintained SLAI checkout to be importable; intentionally no
independent YAML loader or silently substituted defaults.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from src.utils.configuration import (
    DEFAULT_CACHE_TTL_SECONDS,
    ConfigBinding,
    bind_config,
)
from logs.logger import get_logger

logger = get_logger("Parallax Config Loader")

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[1] / "configs" / "parallax_config.yaml"
_CONFIG_BINDING: ConfigBinding = bind_config(DEFAULT_CONFIG_PATH)


def resolve_config_path(config_path: str | Path | None = None) -> Path:
    """Resolve the default or explicitly supplied YAML path without reading it."""
    selected = DEFAULT_CONFIG_PATH if config_path is None else Path(config_path)
    return _CONFIG_BINDING.repository.resolve(selected)


def load_global_config(
    config_path: str | Path | None = None,
    *,
    force_reload: bool = False,
    cache_ttl: float = DEFAULT_CACHE_TTL_SECONDS,
) -> dict[str, Any]:
    """Read YAML through the shared repository; preserve its native exceptions.

    An empty YAML document yields the shared repository's metadata-only
    mapping; it is not a validated game configuration. Consumers must validate
    their required sections and freeze effective values at match creation.
    """
    resolved = resolve_config_path(config_path)
    config = _CONFIG_BINDING.load(
        resolved, force_reload=force_reload, cache_ttl=cache_ttl
    )
    logger.debug("Parallax configuration loaded | force_reload=%s", force_reload)
    return config


def reload_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Force reload using the same binding, without replacing live match settings."""
    config = _CONFIG_BINDING.reload(resolve_config_path(config_path))
    logger.info("Parallax configuration reloaded")
    return config


def clear_config_cache() -> None:
    """Clear entries known to this binding, not the global shared cache."""
    _CONFIG_BINDING.clear()
    logger.debug("Parallax configuration cache cleared")


def get_config_cache_info() -> dict[str, Any]:
    """Return shared binding diagnostics; do not expose these to game clients."""
    return _CONFIG_BINDING.cache_info()


def get_config_section(
    section_name: str,
    config: Mapping[str, Any] | None = None,
    *,
    config_path: str | Path | None = None,
    default: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a defensive section copy, or the supplied default mapping."""
    if not isinstance(section_name, str) or not section_name.strip():
        raise ValueError("section_name must be a non-empty string")
    return _CONFIG_BINDING.section(
        section_name.strip(),
        config=config,
        config_path=config_path,
        default=default,
    )


__all__ = [
    "DEFAULT_CACHE_TTL_SECONDS",
    "DEFAULT_CONFIG_PATH",
    "clear_config_cache",
    "get_config_cache_info",
    "get_config_section",
    "load_global_config",
    "reload_config",
    "resolve_config_path",
]
