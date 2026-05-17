"""
Structured audit logger for Tunnel Manager.

Writes one line per action:
    2026-05-17T12:34:56 | action=start tunnel=service1 service=service1.service result=ok client_ip=192.168.1.50

Falls back to stderr if the log directory cannot be created.
"""

import logging
import os
from pathlib import Path
from typing import Optional

_AUDIT_LOG_PATH = os.environ.get(
    "TUNNEL_MANAGER_AUDIT_LOG", "/var/log/tunnel-manager/audit.log"
)

_audit_logger: Optional[logging.Logger] = None


def get_audit_logger() -> logging.Logger:
    global _audit_logger
    if _audit_logger is not None:
        return _audit_logger

    audit = logging.getLogger("tunnel_manager.audit")
    audit.setLevel(logging.INFO)
    audit.propagate = False

    formatter = logging.Formatter(
        "%(asctime)s | %(message)s", datefmt="%Y-%m-%dT%H:%M:%S"
    )

    try:
        log_dir = Path(_AUDIT_LOG_PATH).parent
        log_dir.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(_AUDIT_LOG_PATH, encoding="utf-8")
        fh.setFormatter(formatter)
        audit.addHandler(fh)
    except OSError as exc:
        # If we cannot write to the file, fall back to stderr so audit is not silently lost
        sh = logging.StreamHandler()
        sh.setFormatter(
            logging.Formatter(
                "%(asctime)s | AUDIT | %(message)s", datefmt="%Y-%m-%dT%H:%M:%S"
            )
        )
        audit.addHandler(sh)
        audit.warning("Cannot open audit log file (%s). Writing to stderr.", exc)

    _audit_logger = audit
    return audit


def log_action(
    *,
    action: str,
    tunnel: str,
    service: str,
    result: str,
    error: str = "",
    client_ip: str = "unknown",
) -> None:
    """Write one audit record."""
    audit = get_audit_logger()
    parts = [
        f"action={action}",
        f"tunnel={tunnel}",
        f"service={service}",
        f"result={result}",
        f"client_ip={client_ip}",
    ]
    if error:
        parts.append(f"error={error!r}")
    audit.info(" ".join(parts))
