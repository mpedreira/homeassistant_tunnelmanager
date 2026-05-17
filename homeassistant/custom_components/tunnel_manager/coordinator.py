"""
DataUpdateCoordinator for Tunnel Manager.

On each poll it:
  1. Calls GET /tunnels to get the current allowlist.
  2. Calls GET /tunnels/{name}/status for each tunnel.

Data shape stored in coordinator.data:
  {
    "service1": {
      "name": "service1",
      "description": "Service1 via Cloudflare",
      "systemd_service": "service1.service",
      "state": "active",
      "sub_state": "running",
      "timestamp": "2026-05-17T12:00:00"
    },
    ...
  }
"""

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_API_KEY,
    CONF_API_URL,
    DEFAULT_TIMEOUT,
    DOMAIN,
    SCAN_INTERVAL_SECONDS,
)

_LOGGER = logging.getLogger(__name__)


class TunnelManagerCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetch and cache status for all tunnels in the allowlist."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._api_url: str = entry.data[CONF_API_URL].rstrip("/")
        self._api_key: str = entry.data[CONF_API_KEY]
        self._entry: ConfigEntry = entry
        # Use the shared HA aiohttp session — lifecycle is managed by HA.
        self._session = async_get_clientsession(hass)

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS),
        )

    # ─── Device info ─────────────────────────────────────────────────────────

    @property
    def hub_device_info(self) -> DeviceInfo:
        """Device representing the Tunnel Manager API server."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name="Tunnel Manager",
            manufacturer="Tunnel Manager",
            model="API Service",
            configuration_url=self._api_url,
        )

    def device_info_for_tunnel(self, tunnel_name: str) -> DeviceInfo:
        """One virtual device per tunnel, linked to the hub via via_device."""
        data = (self.data or {}).get(tunnel_name, {})
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._entry.entry_id}_{tunnel_name}")},
            name=f"Tunnel: {tunnel_name}",
            manufacturer="Tunnel Manager",
            model=data.get("systemd_service", tunnel_name),
            via_device=(DOMAIN, self._entry.entry_id),
            configuration_url=self._api_url,
        )

    # ─── Auth header ─────────────────────────────────────────────────────────

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"}

    # ─── Core update ─────────────────────────────────────────────────────────

    async def _async_update_data(self) -> dict[str, Any]:
        import aiohttp

        timeout = aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT)

        try:
            # Step 1 — get the list of permitted tunnels
            async with self._session.get(
                f"{self._api_url}/tunnels",
                headers=self._headers(),
                timeout=timeout,
            ) as resp:
                if resp.status == 401:
                    raise UpdateFailed("Authentication failed — check the API key")
                resp.raise_for_status()
                tunnel_list: list[dict] = await resp.json()

            # Step 2 — get status for each tunnel
            result: dict[str, Any] = {}
            for tunnel in tunnel_list:
                name: str = tunnel["name"]
                try:
                    async with self._session.get(
                        f"{self._api_url}/tunnels/{name}/status",
                        headers=self._headers(),
                        timeout=timeout,
                    ) as sresp:
                        sresp.raise_for_status()
                        result[name] = await sresp.json()
                except aiohttp.ClientError as exc:
                    _LOGGER.warning(
                        "Could not fetch status for tunnel '%s': %s", name, exc
                    )
                    # Preserve last known metadata but mark state as unknown
                    result[name] = {
                        "name": name,
                        "description": tunnel.get("description", ""),
                        "systemd_service": tunnel.get("systemd_service", ""),
                        "state": "unknown",
                        "sub_state": "unknown",
                    }

            return result

        except aiohttp.ClientConnectionError as exc:
            raise UpdateFailed(f"Cannot connect to API at {self._api_url}: {exc}") from exc
        except aiohttp.ClientResponseError as exc:
            raise UpdateFailed(f"API returned error {exc.status}: {exc.message}") from exc

    # ─── Action helper (start / stop / restart) ───────────────────────────────

    async def async_action(self, tunnel_name: str, action: str) -> dict:
        """
        Execute a control action on a tunnel and refresh coordinator data.
        Raises on error so the entity can surface it in the UI.
        """
        import aiohttp

        timeout = aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT)

        try:
            async with self._session.post(
                f"{self._api_url}/tunnels/{tunnel_name}/{action}",
                headers=self._headers(),
                timeout=timeout,
            ) as resp:
                if resp.status == 401:
                    raise RuntimeError("Authentication failed — check the API key")
                if resp.status == 404:
                    raise RuntimeError(
                        f"Tunnel '{tunnel_name}' not found in server allowlist"
                    )
                resp.raise_for_status()
                return await resp.json()
        except aiohttp.ClientConnectionError as exc:
            raise RuntimeError(f"Cannot connect to API: {exc}") from exc
        except aiohttp.ClientResponseError as exc:
            raise RuntimeError(f"API error {exc.status}: {exc.message}") from exc
