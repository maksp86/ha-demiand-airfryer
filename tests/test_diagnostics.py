"""Tests for diagnostics."""

from typing import Any

from custom_components.demiand_air_fryer.const import CONF_LOCAL_KEY
from custom_components.demiand_air_fryer.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.core import HomeAssistant

from .conftest import TEST_LOCAL_KEY, FakeTuyaDevice


async def test_diagnostics_redacts_local_key(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Diagnostics include the profile and DPS but hide the local key."""
    entry = make_entry()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["entry"]["title"] == "Test Fryer"
    assert diagnostics["entry"]["data"][CONF_LOCAL_KEY] == "**REDACTED**"
    assert diagnostics["entry"]["options"] == {}
    assert diagnostics["entry"]["data"]["device_id"] == entry.data["device_id"]
    assert "drawers" in diagnostics["entry"]["data"]["profile"]
    assert diagnostics["coordinator"]["last_update_success"] is True
    assert diagnostics["coordinator"]["data"]["5"] == "standby"
    assert TEST_LOCAL_KEY not in str(diagnostics)
