"""
Button platform for Tunnel Manager.

Creates one TunnelRestartButton per tunnel.
Pressing it calls POST /tunnels/{name}/restart.
"""

import logging

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TunnelManagerCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: TunnelManagerCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TunnelRestartButton(coordinator, tunnel_name)
        for tunnel_name in coordinator.data
    )


class TunnelRestartButton(CoordinatorEntity[TunnelManagerCoordinator], ButtonEntity):
    """Button that restarts a tunnel service."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_has_entity_name = True
    _attr_name = "Restart"

    def __init__(
        self, coordinator: TunnelManagerCoordinator, tunnel_name: str
    ) -> None:
        super().__init__(coordinator)
        self._tunnel_name = tunnel_name
        self._attr_unique_id = (
            f"{coordinator._entry.entry_id}_{tunnel_name}_restart"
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

    async def async_press(self) -> None:
        try:
            await self.coordinator.async_action(self._tunnel_name, "restart")
        except RuntimeError as exc:
            _LOGGER.error(
                "Failed to restart tunnel '%s': %s", self._tunnel_name, exc
            )
            return
        await self.coordinator.async_request_refresh()
