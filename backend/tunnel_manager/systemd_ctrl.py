"""
Systemd control layer for Tunnel Manager.

Security guarantees:
- shell=True is NEVER used. Commands are always lists of explicit strings.
- Service names are validated by the caller (config allowlist) before reaching here.
- start/stop/restart are prefixed with sudo --non-interactive; configure sudoers
  to allow these exact commands for the tunnel-manager user (see systemd/sudoers-tunnel-manager).
- systemctl show does NOT require sudo on most modern systemd distros (read-only D-Bus).
- journalctl requires the tunnel-manager user to be in the systemd-journal group.
"""

import logging
import subprocess
from typing import Tuple

from .models import ServiceState

logger = logging.getLogger(__name__)

_SYSTEMCTL_TIMEOUT = 15  # seconds
_JOURNALCTL_TIMEOUT = 10  # seconds
_MAX_LOG_LINES = 500


def _run(args: list[str], timeout: int = _SYSTEMCTL_TIMEOUT) -> Tuple[int, str, str]:
    """Execute a command with explicit args. Never uses shell=True."""
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return result.returncode, result.stdout.strip(), result.stderr.strip()
    except subprocess.TimeoutExpired:
        logger.warning("Command timed out: %s", args)
        return -1, "", f"Command timed out after {timeout}s"
    except FileNotFoundError as exc:
        logger.error("Executable not found: %s — %s", args[0], exc)
        return -1, "", f"Executable not found: {args[0]}"
    except OSError as exc:
        logger.error("OS error running %s: %s", args, exc)
        return -1, "", str(exc)


# ─── Read operations (no sudo needed) ────────────────────────────────────────


def get_status(service: str) -> Tuple[ServiceState, str]:
    """
    Return (ActiveState, SubState) for a systemd service.
    Does not require sudo on most systems.
    """
    rc, stdout, stderr = _run(
        [
            "systemctl",
            "show",
            service,
            "--property=ActiveState,SubState",
            "--no-pager",
        ]
    )
    if rc != 0:
        logger.warning("systemctl show failed for %s: %s", service, stderr)
        return ServiceState.unknown, "unknown"

    props: dict[str, str] = {}
    for line in stdout.splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            props[k.strip()] = v.strip()

    raw_state = props.get("ActiveState", "unknown")
    sub_state = props.get("SubState", "unknown")

    try:
        state = ServiceState(raw_state)
    except ValueError:
        state = ServiceState.unknown

    return state, sub_state


def get_logs(service: str, lines: int = 50) -> Tuple[bool, str]:
    """
    Return recent journal entries for a service.
    Requires tunnel-manager user to be in the systemd-journal group:
        usermod -aG systemd-journal tunnel-manager
    """
    lines = max(1, min(lines, _MAX_LOG_LINES))
    rc, stdout, stderr = _run(
        [
            "journalctl",
            "-u",
            service,
            f"-n{lines}",
            "--no-pager",
            "--output=short-iso",
        ],
        timeout=_JOURNALCTL_TIMEOUT,
    )
    if rc == 0:
        return True, stdout
    return False, stderr or f"journalctl failed (exit {rc})"


# ─── Write operations (authorized via polkit) ────────────────────────────────
# systemctl communicates over D-Bus; polkit grants permission to the
# tunnel-manager user — see systemd/polkit-tunnel-manager.rules.
# NoNewPrivileges=yes in the unit file is safe because sudo is NOT used.


def start(service: str) -> Tuple[bool, str]:
    rc, _, stderr = _run(["systemctl", "start", service])
    if rc == 0:
        return True, "Service started successfully"
    return False, stderr or f"systemctl start failed (exit {rc})"


def stop(service: str) -> Tuple[bool, str]:
    rc, _, stderr = _run(["systemctl", "stop", service])
    if rc == 0:
        return True, "Service stopped successfully"
    return False, stderr or f"systemctl stop failed (exit {rc})"


def restart(service: str) -> Tuple[bool, str]:
    rc, _, stderr = _run(["systemctl", "restart", service])
    if rc == 0:
        return True, "Service restarted successfully"
    return False, stderr or f"systemctl restart failed (exit {rc})"
