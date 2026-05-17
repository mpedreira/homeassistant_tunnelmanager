from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ServiceState(str, Enum):
    active = "active"
    inactive = "inactive"
    failed = "failed"
    activating = "activating"
    deactivating = "deactivating"
    unknown = "unknown"


class TunnelListItem(BaseModel):
    name: str
    description: str
    systemd_service: str


class TunnelStatus(BaseModel):
    name: str
    description: str
    systemd_service: str
    state: ServiceState
    sub_state: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ActionResult(BaseModel):
    name: str
    systemd_service: str
    action: str
    success: bool
    message: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class HealthResponse(BaseModel):
    status: str
    version: str
    uptime_seconds: float


class VersionResponse(BaseModel):
    version: str
    python_version: str


class ReloadResponse(BaseModel):
    status: str
    tunnels_loaded: int
