"""
Config flow for Tunnel Manager.

Asks for:
  - API URL  (e.g. http://192.168.1.10:8000)
  - API Key  (Bearer token configured on the server)

Validates by calling GET /health with the provided credentials.
Aborts if the same URL is already configured.
"""

import logging
from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult

from .const import CONF_API_KEY, CONF_API_URL, DEFAULT_TIMEOUT, DOMAIN

_LOGGER = logging.getLogger(__name__)

_STEP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_URL): str,
        vol.Required(CONF_API_KEY): str,
    }
)


class TunnelManagerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow: connect Tunnel Manager API to Home Assistant."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            api_url = user_input[CONF_API_URL].rstrip("/")
            api_key = user_input[CONF_API_KEY].strip()

            # Prevent duplicate entries for the same API endpoint
            self._async_abort_entries_match({CONF_API_URL: api_url})

            errors = await self._validate_connection(api_url, api_key)

            if not errors:
                return self.async_create_entry(
                    title=f"Tunnel Manager ({api_url})",
                    data={
                        CONF_API_URL: api_url,
                        CONF_API_KEY: api_key,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_STEP_SCHEMA,
            errors=errors,
        )

    async def _validate_connection(
        self, api_url: str, api_key: str
    ) -> dict[str, str]:
        """
        Call GET /health to verify the URL is reachable and the API key is valid.
        Returns a dict of field → error_key, or empty dict on success.
        """
        timeout = aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(
                    f"{api_url}/health",
                    headers={"Authorization": f"Bearer {api_key}"},
                ) as resp:
                    if resp.status == 401:
                        return {CONF_API_KEY: "invalid_auth"}
                    if resp.status != 200:
                        _LOGGER.warning(
                            "Tunnel Manager health check returned %s", resp.status
                        )
                        return {"base": "cannot_connect"}
                    return {}
        except aiohttp.ClientConnectionError:
            return {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected error during Tunnel Manager config flow")
            return {"base": "unknown"}
