"""Diagnostics support for the Demiand Air Fryer integration."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_LOCAL_KEY
from .coordinator import DemiandAirFryerConfigEntry

TO_REDACT = {CONF_LOCAL_KEY}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: DemiandAirFryerConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry with the local key redacted."""
    coordinator = entry.runtime_data
    return {
        "entry": {
            "title": entry.title,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "data": dict(coordinator.data or {}),
        },
    }
