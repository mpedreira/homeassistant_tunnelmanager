"""
Switch platform for Tunnel Manager.

Creates one TunnelSwitch per tunnel.
  ON  = service is active   → turn_on  calls POST /tunnels/{name}/start
  OFF = service is inactive → turn_off calls POST /tunnels/{name}/stop
"""

import logging

from homeassistant.components.switch import SwitchEntity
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
        TunnelSwitch(coordinator, tunnel_name)
        for tunnel_name in coordinator.data
    )


class TunnelSwitch(CoordinatorEntity[TunnelManagerCoordinator], SwitchEntity):
    """Switch that starts/stops a tunnel service."""

    _attr_has_entity_name = True
    _attr_name = "Power"

    def __init__(
        self, coordinator: TunnelManagerCoordinator, tunnel_name: str
    ) -> None:
        super().__init__(coordinator)
        self._tunnel_name = tunnel_name
        self._attr_unique_id = (
            f"{coordinator._entry.entry_id}_{tunnel_name}_switch"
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
    def is_on(self) -> bool | None:
        if not self.available:
            return None
        return (
            self.coordinator.data[self._tunnel_name].get("state") == "active"
        )

    async def async_turn_on(self, **kwargs) -> None:  # noqa: ARG002
        try:
            await self.coordinator.async_action(self._tunnel_name, "start")
        except RuntimeError as exc:
            _LOGGER.error("Failed to start tunnel '%s': %s", self._tunnel_name, exc)
            return
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs) -> None:  # noqa: ARG002
        try:
            await self.coordinator.async_action(self._tunnel_name, "stop")
        except RuntimeError as exc:
            _LOGGER.error("Failed to stop tunnel '%s': %s", self._tunnel_name, exc)
            return
        await self.coordinator.async_request_refresh()
