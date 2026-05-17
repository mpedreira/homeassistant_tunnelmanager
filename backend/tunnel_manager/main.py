"""
Tunnel Manager API — FastAPI application.

Endpoints:
    GET  /health
    GET  /version
    GET  /tunnels                            (auth required)
    GET  /tunnels/{tunnel_name}/status       (auth required)
    POST /tunnels/{tunnel_name}/start        (auth required)
    POST /tunnels/{tunnel_name}/stop         (auth required)
    POST /tunnels/{tunnel_name}/restart      (auth required)
    GET  /tunnels/{tunnel_name}/logs?lines=N (auth required)
    POST /reload                             (auth required)

All protected endpoints require:
    Authorization: Bearer <TUNNEL_MANAGER_API_KEY>

Bind address is controlled by BIND_HOST / BIND_PORT environment variables.
Default: 0.0.0.0:8000 (LAN-accessible; restrict at the firewall level).
"""

import logging
import os
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status

from . import __version__
from .audit import log_action
from .auth import require_auth
from .config import get_config, get_tunnel, load_config, register_sighup_handler
from .models import (
    ActionResult,
    HealthResponse,
    ReloadResponse,
    TunnelListItem,
    TunnelStatus,
    VersionResponse,
)
from . import systemd_ctrl

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger(__name__)

_start_time = time.monotonic()

AuthDep = Annotated[None, Depends(require_auth)]


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ARG001
    load_config()
    register_sighup_handler()
    logger.info("Tunnel Manager API %s started", __version__)
    yield
    logger.info("Tunnel Manager API shutting down")


app = FastAPI(
    title="Tunnel Manager API",
    description="Secure systemd tunnel control API",
    version=__version__,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url=None,
)


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _get_tunnel_or_404(name: str):
    tunnel = get_tunnel(name)
    if tunnel is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tunnel '{name}' not found. Not in allowlist.",
        )
    return tunnel


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


# ─── Public endpoints (no auth) ───────────────────────────────────────────────


@app.get("/health", response_model=HealthResponse, tags=["meta"])
async def health() -> HealthResponse:
    uptime = time.monotonic() - _start_time
    return HealthResponse(
        status="ok",
        version=__version__,
        uptime_seconds=round(uptime, 2),
    )


@app.get("/version", response_model=VersionResponse, tags=["meta"])
async def version() -> VersionResponse:
    return VersionResponse(
        version=__version__,
        python_version=sys.version.split()[0],
    )


# ─── Protected endpoints ──────────────────────────────────────────────────────


@app.get("/tunnels", response_model=list[TunnelListItem], tags=["tunnels"])
async def list_tunnels(_: AuthDep) -> list[TunnelListItem]:
    config = get_config()
    return [
        TunnelListItem(
            name=k,
            description=v.description,
            systemd_service=v.systemd_service,
        )
        for k, v in config.tunnels.items()
    ]


@app.get(
    "/tunnels/{tunnel_name}/status",
    response_model=TunnelStatus,
    tags=["tunnels"],
)
async def tunnel_status(
    tunnel_name: str,
    request: Request,
    _: AuthDep,
) -> TunnelStatus:
    tunnel = _get_tunnel_or_404(tunnel_name)
    state, sub_state = systemd_ctrl.get_status(tunnel.systemd_service)
    log_action(
        action="status",
        tunnel=tunnel_name,
        service=tunnel.systemd_service,
        result=state.value,
        client_ip=_client_ip(request),
    )
    return TunnelStatus(
        name=tunnel_name,
        description=tunnel.description,
        systemd_service=tunnel.systemd_service,
        state=state,
        sub_state=sub_state,
        timestamp=datetime.utcnow(),
    )


@app.post(
    "/tunnels/{tunnel_name}/start",
    response_model=ActionResult,
    tags=["tunnels"],
)
async def start_tunnel(
    tunnel_name: str,
    request: Request,
    _: AuthDep,
) -> ActionResult:
    tunnel = _get_tunnel_or_404(tunnel_name)
    ok, msg = systemd_ctrl.start(tunnel.systemd_service)
    log_action(
        action="start",
        tunnel=tunnel_name,
        service=tunnel.systemd_service,
        result="ok" if ok else "error",
        error="" if ok else msg,
        client_ip=_client_ip(request),
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=msg,
        )
    return ActionResult(
        name=tunnel_name,
        systemd_service=tunnel.systemd_service,
        action="start",
        success=True,
        message=msg,
    )


@app.post(
    "/tunnels/{tunnel_name}/stop",
    response_model=ActionResult,
    tags=["tunnels"],
)
async def stop_tunnel(
    tunnel_name: str,
    request: Request,
    _: AuthDep,
) -> ActionResult:
    tunnel = _get_tunnel_or_404(tunnel_name)
    ok, msg = systemd_ctrl.stop(tunnel.systemd_service)
    log_action(
        action="stop",
        tunnel=tunnel_name,
        service=tunnel.systemd_service,
        result="ok" if ok else "error",
        error="" if ok else msg,
        client_ip=_client_ip(request),
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=msg,
        )
    return ActionResult(
        name=tunnel_name,
        systemd_service=tunnel.systemd_service,
        action="stop",
        success=True,
        message=msg,
    )


@app.post(
    "/tunnels/{tunnel_name}/restart",
    response_model=ActionResult,
    tags=["tunnels"],
)
async def restart_tunnel(
    tunnel_name: str,
    request: Request,
    _: AuthDep,
) -> ActionResult:
    tunnel = _get_tunnel_or_404(tunnel_name)
    ok, msg = systemd_ctrl.restart(tunnel.systemd_service)
    log_action(
        action="restart",
        tunnel=tunnel_name,
        service=tunnel.systemd_service,
        result="ok" if ok else "error",
        error="" if ok else msg,
        client_ip=_client_ip(request),
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=msg,
        )
    return ActionResult(
        name=tunnel_name,
        systemd_service=tunnel.systemd_service,
        action="restart",
        success=True,
        message=msg,
    )


@app.get("/tunnels/{tunnel_name}/logs", tags=["tunnels"])
async def tunnel_logs(
    tunnel_name: str,
    request: Request,
    _: AuthDep,
    lines: int = Query(default=50, ge=1, le=500, description="Number of log lines to return"),
) -> dict:
    tunnel = _get_tunnel_or_404(tunnel_name)
    ok, output = systemd_ctrl.get_logs(tunnel.systemd_service, lines)
    log_action(
        action="logs",
        tunnel=tunnel_name,
        service=tunnel.systemd_service,
        result="ok" if ok else "error",
        error="" if ok else output,
        client_ip=_client_ip(request),
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=output,
        )
    return {"tunnel": tunnel_name, "lines_requested": lines, "output": output}


@app.post("/reload", response_model=ReloadResponse, tags=["meta"])
async def reload_config(request: Request, _: AuthDep) -> ReloadResponse:
    """Reload tunnels.yaml without restarting the service."""
    try:
        config = load_config()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
    log_action(
        action="reload_config",
        tunnel="*",
        service="*",
        result="ok",
        client_ip=_client_ip(request),
    )
    return ReloadResponse(status="reloaded", tunnels_loaded=len(config.tunnels))


# ─── Entrypoint for direct execution ─────────────────────────────────────────

if __name__ == "__main__":
    host = os.environ.get("BIND_HOST", "0.0.0.0")
    port = int(os.environ.get("BIND_PORT", "8000"))
    uvicorn.run(
        "tunnel_manager.main:app",
        host=host,
        port=port,
        reload=False,
        access_log=True,
    )
