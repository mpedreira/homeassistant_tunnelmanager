"""
Sensor platform for Tunnel Manager.

Creates one TunnelStatusSensor per tunnel in the allowlist.
State values: active | inactive | failed | activating | deactivating | unknown
"""

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TunnelManagerCoordinator

_TUNNEL_STATES = [
    "active",
    "activating",
    "deactivating",
    "failed",
    "inactive",
    "unknown",
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: TunnelManagerCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TunnelStatusSensor(coordinator, tunnel_name)
        for tunnel_name in coordinator.data
    )


class TunnelStatusSensor(CoordinatorEntity[TunnelManagerCoordinator], SensorEntity):
    """Sensor reporting the systemd state of a single tunnel."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = _TUNNEL_STATES
    _attr_has_entity_name = True
    _attr_name = "Status"

    def __init__(
        self, coordinator: TunnelManagerCoordinator, tunnel_name: str
    ) -> None:
        super().__init__(coordinator)
        self._tunnel_name = tunnel_name
        self._attr_unique_id = (
            f"{coordinator._entry.entry_id}_{tunnel_name}_status"
        )

    @property
    def device_info(self):
        return self.coordinator.device_info_for_tunnel(self._tunnel_name)

    @property
    def available(self) -> bool:
        return (
            super().available
            and self.coordinator.data is not None
            and self._tunnel_name in self.coordinator.data
        )

    @property
    def native_value(self) -> str | None:
        if not self.available:
            return None
        state = self.coordinator.data[self._tunnel_name].get("state", "unknown")
        # Normalise to a known option
        return state if state in _TUNNEL_STATES else "unknown"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if not self.available:
            return {}
        data = self.coordinator.data[self._tunnel_name]
        return {
            "systemd_service": data.get("systemd_service"),
            "description": data.get("description"),
            "sub_state": data.get("sub_state"),
            "last_updated": data.get("timestamp"),
        }
