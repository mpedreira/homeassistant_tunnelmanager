"""
Config loader for Tunnel Manager.

Loads tunnel allowlist from a YAML file.
Supports hot-reload via SIGHUP (kill -HUP <pid>) or POST /reload.

Expected file format:
    tunnels:
      service1:
        systemd_service: service1.service
        description: SSH access tunnel
      homelab:
        systemd_service: service2.service
        description: General home tunnel
"""

import logging
import os
import signal
from pathlib import Path
from typing import Dict, Optional

import yaml
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

CONFIG_PATH_ENV = "TUNNEL_MANAGER_CONFIG"
DEFAULT_CONFIG_PATH = "/etc/tunnel-manager/tunnels.yaml"


class TunnelEntry(BaseModel):
    systemd_service: str
    description: str = ""


class TunnelManagerConfig(BaseModel):
    tunnels: Dict[str, TunnelEntry]


_current_config: Optional[TunnelManagerConfig] = None


def load_config(path: Optional[str] = None) -> TunnelManagerConfig:
    """Load (or reload) the tunnel allowlist from disk."""
    global _current_config
    config_path = path or os.environ.get(CONFIG_PATH_ENV, DEFAULT_CONFIG_PATH)
    p = Path(config_path)
    if not p.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")
    with open(p, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict):
        raise ValueError("Config file must be a YAML mapping")
    try:
        config = TunnelManagerConfig.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"Invalid config file schema: {exc}") from exc
    _current_config = config
    logger.info(
        "Config loaded: %d tunnel(s) from %s",
        len(config.tunnels),
        config_path,
    )
    return config


def get_config() -> TunnelManagerConfig:
    """Return the current loaded config. Raises if not yet loaded."""
    if _current_config is None:
        raise RuntimeError("Config has not been loaded yet")
    return _current_config


def get_tunnel(name: str) -> Optional[TunnelEntry]:
    """Return the TunnelEntry for the given logical name, or None if not in allowlist."""
    return get_config().tunnels.get(name)


def register_sighup_handler() -> None:
    """
    Register a SIGHUP handler so the config reloads when the process receives SIGHUP.
    Usage: kill -HUP $(cat /run/tunnel-manager.pid)
    """
    def _handler(signum: int, frame: object) -> None:  # noqa: ARG001
        logger.info("SIGHUP received — reloading config...")
        try:
            cfg = load_config()
            logger.info("Config reloaded: %d tunnel(s)", len(cfg.tunnels))
        except Exception as exc:
            logger.error("Config reload failed: %s", exc)

    signal.signal(signal.SIGHUP, _handler)
