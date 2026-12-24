"""Tests for setting up and unloading the integration."""

from typing import Any
from unittest.mock import AsyncMock, patch

from custom_components.demiand_air_fryer.const import (
    CONF_DEVICE_ID,
    DOMAIN,
    MANUFACTURER,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from .conftest import TEST_DEVICE_ID, TEST_HOST, TEST_LOCAL_KEY, FakeTuyaDevice


async def test_setup_and_unload(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """The entry sets up, creates entities and unloads cleanly."""
    entry: MockConfigEntry = make_entry()

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    states = hass.states.async_entity_ids()
    assert "switch.test_fryer_power" in states
    assert "switch.test_fryer_cooking" in states
    assert "switch.test_fryer_pause" in states
    assert "number.test_fryer_temperature" in states
    assert "number.test_fryer_cooking_time" in states
    assert "select.test_fryer_mode" in states
    assert "sensor.test_fryer_status" in states
    assert "sensor.test_fryer_remaining_time" in states
    assert "binary_sensor.test_fryer_door_or_drawer_open" in states

    # Device info is registered.
    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, TEST_DEVICE_ID), entry.entry_id
    )
    assert device is not None
    assert device.manufacturer == MANUFACTURER
    assert device.model == "Test Fryer"
    assert device.name == "Test Fryer"

    # The local client was created with the stored connection parameters.
    device_obj = fake_tuya.instances[0]
    assert device_obj.kwargs["dev_id"] == TEST_DEVICE_ID
    assert device_obj.kwargs["address"] == TEST_HOST
    assert device_obj.kwargs["local_key"] == TEST_LOCAL_KEY
    assert device_obj.kwargs["version"] == 3.5
    assert device_obj.kwargs["persist"] is False

    # Entity registry entries carry unique ids and translation keys.
    entity_registry = er.async_get(hass)
    power = entity_registry.async_get("switch.test_fryer_power")
    assert power is not None
    assert power.unique_id == f"{TEST_DEVICE_ID}_power"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    remaining = {
        entity_id: hass.states.get(entity_id).state
        for entity_id in hass.states.async_entity_ids()
    }
    assert remaining
    assert set(remaining.values()) == {"unavailable"}


async def test_setup_retry_when_device_unreachable(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A connection error during first refresh schedules a setup retry."""
    fake_tuya.raise_error = OSError("network down")
    entry: MockConfigEntry = make_entry()

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_auth_error_starts_reauth(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A confirmed rejected local key starts the reauth flow."""
    fake_tuya.status_result = {"Err": "904", "Error": "Unexpected Payload"}
    entry: MockConfigEntry = make_entry()

    with (
        patch(
            "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ),
        patch(
            "custom_components.demiand_air_fryer.coordinator.is_device_at_host",
            return_value=True,
        ),
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert any(flow["context"]["source"] == "reauth" for flow in flows)


async def test_setup_unreachable_does_not_start_reauth(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """An unplugged air fryer (TinyTuya error 905) only schedules a retry."""
    fake_tuya.status_result = {
        "Error": "Network Error: Device Unreachable",
        "Err": "905",
        "Payload": None,
    }
    entry: MockConfigEntry = make_entry()

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert not any(flow["context"]["source"] == "reauth" for flow in flows)


async def test_setup_unconfirmed_auth_error_only_retries(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A key error from a foreign host on the IP does not start reauth."""
    fake_tuya.status_result = {"Err": "914", "Error": "Check device key or version"}
    entry: MockConfigEntry = make_entry()

    with (
        patch(
            "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ),
        patch(
            "custom_components.demiand_air_fryer.coordinator.is_device_at_host",
            return_value=False,
        ),
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert not any(flow["context"]["source"] == "reauth" for flow in flows)


async def test_entry_uses_custom_scan_interval(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """The polling interval option is applied to the coordinator."""
    entry: MockConfigEntry = make_entry(options={"scan_interval": 42})

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval.total_seconds() == 42


async def test_device_id_mismatch_is_not_used(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Each entry polls its own device id."""
    entry: MockConfigEntry = make_entry(data={CONF_DEVICE_ID: "another-device-id"})

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert fake_tuya.instances[0].kwargs["dev_id"] == "another-device-id"
