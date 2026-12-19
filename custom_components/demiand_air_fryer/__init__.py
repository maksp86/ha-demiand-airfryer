"""The Demiand Air Fryer integration."""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import DemiandAirFryerConfigEntry, DemiandAirFryerCoordinator

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(
    hass: HomeAssistant, entry: DemiandAirFryerConfigEntry
) -> bool:
    """Set up Demiand Air Fryer from a config entry."""
    coordinator = DemiandAirFryerCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: DemiandAirFryerConfigEntry
) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
