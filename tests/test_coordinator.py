"""Tests for the coordinator and its command helpers."""

from datetime import timedelta
import logging
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.demiand_air_fryer.const import DOMAIN
from custom_components.demiand_air_fryer.coordinator import (
    DemiandAirFryerCoordinator,
    dp_value,
    encode_scaled,
    scaled_value,
    to_bool,
)
from custom_components.demiand_air_fryer.local import (
    LocalAuthError,
    LocalConnectionError,
)
from custom_components.demiand_air_fryer.profile import (
    DeviceProfile,
    DrawerProfile,
    FanSpeedProfile,
    RangeProfile,
    default_profile,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import UpdateFailedUnreachable
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from .conftest import DEFAULT_DPS, FakeTuyaDevice


def test_dp_value() -> None:
    """The first non-None DP wins."""
    assert dp_value({"1": True, "2": False}, (2, 1)) is False
    assert dp_value({"1": None, "2": "x"}, (1, 2)) == "x"
    assert dp_value({}, (1,)) is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (True, True),
        (False, False),
        (1, True),
        (0, False),
        (2.5, True),
        ("1", True),
        ("true", True),
        (" ON ", True),
        ("yes", True),
        ("0", False),
        ("off", False),
        (None, False),
        (["x"], False),
    ],
)
def test_to_bool(value: Any, expected: bool) -> None:
    """DP values are converted to booleans."""
    assert to_bool(value) is expected


def test_scaled_value() -> None:
    """Numeric DP values respect the decimal scale."""
    assert scaled_value({"6": 180}, (6,), 0) == 180.0
    assert scaled_value({"6": "180"}, (6,), 0) == 180.0
    assert scaled_value({"6": 1800}, (6,), 1) == 180.0
    assert scaled_value({"6": 12.5}, (6,), 0) == 12.5
    assert scaled_value({"6": True}, (6,), 0) is None
    assert scaled_value({"6": "bad"}, (6,), 0) is None
    assert scaled_value({"6": None}, (6,), 0) is None
    assert scaled_value({"6": [1]}, (6,), 0) is None
    assert scaled_value({}, (6,), 0) is None


def test_encode_scaled() -> None:
    """User-facing numbers are converted to raw DP integers."""
    assert encode_scaled(180.0, 0) == 180
    assert encode_scaled(180.4, 0) == 180
    assert encode_scaled(18.0, 1) == 180
    assert encode_scaled(18.46, 1) == 185


async def _setup(
    hass: HomeAssistant,
    fake_tuya: type[FakeTuyaDevice],
    make_entry: Any,
    profile: DeviceProfile | None = None,
) -> DemiandAirFryerCoordinator:
    entry: MockConfigEntry = make_entry(profile=profile)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


async def test_coordinator_initial_data(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """The coordinator stores the DPS from the first refresh."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    assert coordinator.data == DEFAULT_DPS
    assert coordinator.device_info.identifiers == {(DOMAIN, coordinator.device_id)}


async def test_power_and_pause_commands(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Power and pause helpers send the matching DPs."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    device = fake_tuya.instances[0]
    drawer = coordinator.profile.main_drawer

    await coordinator.async_set_power(drawer, False)
    assert device.commands[-1] == {"1": False}
    assert coordinator.data["1"] is False

    await coordinator.async_set_pause(drawer, True)
    assert device.commands[-1] == {"13": True}
    await coordinator.async_set_pause(drawer, False)
    assert device.commands[-1] == {"13": False}


async def test_start_from_standby_powers_on_first(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Starting with power off turns the power on before start."""
    fake_tuya.dps = {**DEFAULT_DPS, "1": False}
    coordinator = await _setup(hass, fake_tuya, make_entry)
    device = fake_tuya.instances[0]
    drawer = coordinator.profile.main_drawer

    with patch(
        "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
        new=AsyncMock(),
    ):
        await coordinator.async_set_cooking(drawer, True)
    assert device.commands == [{"1": True}, {"2": True}]
    assert coordinator.data["1"] is True
    assert coordinator.data["2"] is True


async def test_start_restores_settings_after_power_on_reset(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Settings are re-applied after the device resets them on power on."""
    fake_tuya.reset_on_power_on = True
    fake_tuya.dps = {**DEFAULT_DPS, "1": False, "3": "Fish", "6": 170, "9": 6}
    coordinator = await _setup(hass, fake_tuya, make_entry)
    device = fake_tuya.instances[0]
    drawer = coordinator.profile.main_drawer

    with patch(
        "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
        new=AsyncMock(),
    ) as sleep:
        await coordinator.async_set_cooking(drawer, True)

    sleep.assert_awaited_once()
    assert device.commands == [
        {"1": True},
        {"3": "Fish"},
        {"6": 170},
        {"9": 6},
        {"2": True},
    ]
    assert coordinator.data["2"] is True
    assert coordinator.data["3"] == "Fish"
    assert coordinator.data["6"] == 170
    assert coordinator.data["9"] == 6


async def test_start_skips_unchanged_settings_after_power_on(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Settings that match the device defaults are not re-sent."""
    fake_tuya.reset_on_power_on = True
    fake_tuya.dps = {**DEFAULT_DPS, "1": False}
    coordinator = await _setup(hass, fake_tuya, make_entry)
    device = fake_tuya.instances[0]

    with patch(
        "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
        new=AsyncMock(),
    ):
        await coordinator.async_set_cooking(coordinator.profile.main_drawer, True)

    assert device.commands == [{"1": True}, {"2": True}]


async def test_start_resumes_from_pause(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Starting while paused clears the pause flag first."""
    fake_tuya.dps = {**DEFAULT_DPS, "1": True, "2": True, "13": True}
    coordinator = await _setup(hass, fake_tuya, make_entry)
    device = fake_tuya.instances[0]
    drawer = coordinator.profile.main_drawer

    await coordinator.async_set_cooking(drawer, True)
    assert device.commands == [{"13": False}, {"2": True}]


async def test_start_when_already_powered(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Starting with power on and no pause sends only the start DP."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    device = fake_tuya.instances[0]
    drawer = coordinator.profile.main_drawer

    await coordinator.async_set_cooking(drawer, True)
    assert device.commands == [{"2": True}]


async def test_stop(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Stopping sends start=False."""
    fake_tuya.dps = {**DEFAULT_DPS, "2": True}
    coordinator = await _setup(hass, fake_tuya, make_entry)
    device = fake_tuya.instances[0]
    drawer = coordinator.profile.main_drawer

    await coordinator.async_set_cooking(drawer, False)
    assert device.commands == [{"2": False}]


async def test_number_and_mode_commands(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Temperature, time, mode and function helpers send raw values."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    device = fake_tuya.instances[0]
    drawer = coordinator.profile.main_drawer

    await coordinator.async_set_temperature(drawer, 180.0)
    assert device.commands[-1] == {"6": 180}
    await coordinator.async_set_time(drawer, 25.0)
    assert device.commands[-1] == {"9": 25}
    await coordinator.async_set_mode(drawer, "Fish")
    assert device.commands[-1] == {"3": "Fish"}
    await coordinator.async_set_function((14,), True)
    assert device.commands[-1] == {"14": True}


async def test_scaled_number_commands(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A non-zero scale is applied when sending numbers."""
    drawer = DrawerProfile(
        id="main",
        temperature=RangeProfile(ids=(6,), min=0, max=300, scale=1),
        time=RangeProfile(ids=(9,), min=1, max=600, scale=0),
        fan_speed=FanSpeedProfile(ids=(16,), values=(1, 2)),
    )
    profile = DeviceProfile(drawers=(drawer,))
    coordinator = await _setup(hass, fake_tuya, make_entry, profile)
    device = fake_tuya.instances[0]

    await coordinator.async_set_temperature(drawer, 180.5)
    assert device.commands[-1] == {"6": 1805}
    await coordinator.async_set_fan_speed(drawer, 2)
    assert device.commands[-1] == {"16": 2}


async def test_fan_speed_without_profile(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Setting fan speed on a model without one is a no-op."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    device = fake_tuya.instances[0]
    await coordinator.async_set_fan_speed(coordinator.profile.main_drawer, 1)
    assert device.commands == []


async def test_command_connection_error(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A failed command raises a translated HomeAssistantError."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    fake_tuya.set_result = {"Err": "901", "Error": "Network Error"}
    with pytest.raises(HomeAssistantError) as err:
        await coordinator.async_set_power(coordinator.profile.main_drawer, True)
    assert err.value.translation_key == "cannot_connect"


async def test_command_auth_error_confirmed(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A confirmed rejected key during a command raises the auth translation."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    fake_tuya.set_result = {"Err": "904"}
    with (
        patch(
            "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ),
        patch(
            "custom_components.demiand_air_fryer.coordinator.is_device_at_host",
            return_value=True,
        ) as confirm,
        pytest.raises(HomeAssistantError) as err,
    ):
        await coordinator.async_set_power(coordinator.profile.main_drawer, True)
    assert err.value.translation_key == "invalid_local_key"
    confirm.assert_called_once_with(coordinator.device_id, coordinator.host)


async def test_command_auth_error_unconfirmed_reports_unreachable(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """An unconfirmed auth error during a command is reported as unreachable."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    fake_tuya.set_result = {"Err": "914"}
    with (
        patch(
            "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ),
        patch(
            "custom_components.demiand_air_fryer.coordinator.is_device_at_host",
            return_value=False,
        ),
        pytest.raises(HomeAssistantError) as err,
    ):
        await coordinator.async_set_power(coordinator.profile.main_drawer, True)
    assert err.value.translation_key == "cannot_connect"


async def test_command_auth_error_retry_succeeds(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A transient auth-like error is retried before failing the command."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    with (
        patch.object(
            coordinator.client,
            "set_dps",
            side_effect=[LocalAuthError("flaky"), {"dps": {"1": False}}],
        ) as set_dps,
        patch(
            "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ) as sleep,
    ):
        await coordinator.async_set_power(coordinator.profile.main_drawer, False)

    sleep.assert_awaited_once()
    assert set_dps.call_count == 2
    assert coordinator.last_update_success is True


async def test_update_failure_and_recovery(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Connection failures mark the coordinator unavailable, recovery restores it."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    fake_tuya.raise_error = OSError("unreachable")
    await coordinator.async_refresh()
    assert coordinator.last_update_success is False
    assert isinstance(coordinator.last_exception, UpdateFailedUnreachable)

    fake_tuya.raise_error = None
    await coordinator.async_refresh()
    assert coordinator.last_update_success is True
    assert coordinator.data == DEFAULT_DPS


async def test_update_auth_failure_starts_reauth(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A confirmed rejected local key starts the reauth flow."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    fake_tuya.status_result = {"Err": "904"}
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
        await coordinator.async_refresh()
    assert coordinator.last_update_success is False
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert any(flow["context"]["source"] == "reauth" for flow in flows)


async def test_update_auth_error_without_confirmation_is_unreachable(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """An auth-like error without discovery confirmation does not start reauth.

    Reproduces an unplugged air fryer whose IP is answered by another device:
    TinyTuya returns a key error, but our device is not at the configured host.
    """
    coordinator = await _setup(hass, fake_tuya, make_entry)
    fake_tuya.status_result = {
        "Error": "Check device key or version",
        "Err": "914",
        "Payload": None,
    }
    with (
        patch(
            "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ),
        patch(
            "custom_components.demiand_air_fryer.coordinator.is_device_at_host",
            return_value=False,
        ) as confirm,
    ):
        await coordinator.async_refresh()

    assert coordinator.last_update_success is False
    assert isinstance(coordinator.last_exception, UpdateFailedUnreachable)
    confirm.assert_called_once_with(coordinator.device_id, coordinator.host)
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert not any(flow["context"]["source"] == "reauth" for flow in flows)


async def test_update_auth_error_transient_retry_recovers(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A single transient auth-like error is retried and does not raise."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    with (
        patch.object(
            coordinator.client,
            "status",
            side_effect=[LocalAuthError("handshake"), {"1": True}],
        ),
        patch(
            "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ) as sleep,
    ):
        await coordinator.async_refresh()

    sleep.assert_awaited_once()
    assert coordinator.last_update_success is True
    assert coordinator.data == {"1": True}
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert not any(flow["context"]["source"] == "reauth" for flow in flows)


async def test_update_auth_error_then_unreachable(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A connection error on the retry is reported as unreachable."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    with (
        patch.object(
            coordinator.client,
            "status",
            side_effect=[LocalAuthError("handshake"), LocalConnectionError("gone")],
        ),
        patch(
            "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ),
    ):
        await coordinator.async_refresh()

    assert coordinator.last_update_success is False
    assert isinstance(coordinator.last_exception, UpdateFailedUnreachable)


async def test_default_profile_drawer_commands(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """The default profile exposes the main drawer with all DPs."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    drawer = coordinator.profile.main_drawer
    assert drawer == default_profile().main_drawer


async def test_settle_refresh_picks_up_device_transitions(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A delayed refresh updates state after the device settles."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    drawer = coordinator.profile.main_drawer

    await coordinator.async_set_power(drawer, False)
    # The device changes its status a bit after acknowledging the command.
    fake_tuya.instances[0].state["5"] = "cooking"
    assert coordinator.data["5"] == "standby"

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    assert coordinator.data["5"] == "cooking"
    assert hass.states.get("sensor.test_fryer_status").state == "cooking"


async def test_settle_refresh_is_cancelled_on_shutdown(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A pending delayed refresh is cancelled when the entry is unloaded."""
    entry: MockConfigEntry = make_entry()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data

    await coordinator.async_set_power(coordinator.profile.main_drawer, False)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    assert entry.state.name == "NOT_LOADED"


async def test_settle_refresh_replaces_previous_timer(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A second command reschedules the delayed refresh."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    drawer = coordinator.profile.main_drawer

    await coordinator.async_set_temperature(drawer, 170)
    await coordinator.async_set_time(drawer, 5)
    fake_tuya.instances[0].state["6"] = 175
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    assert coordinator.data["6"] == 175


async def test_start_rejected_raises_error(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A start that does not stick reports a translated error."""
    fake_tuya.reject_start = True
    coordinator = await _setup(hass, fake_tuya, make_entry)
    drawer = coordinator.profile.main_drawer

    with (
        patch(
            "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ),
        pytest.raises(HomeAssistantError) as err,
    ):
        await coordinator.async_set_cooking(drawer, True)

    assert err.value.translation_key == "start_failed"
    assert coordinator.data["2"] is False


async def test_start_with_delayed_transition_succeeds(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """A start that becomes active during the settle delay does not raise."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    drawer = coordinator.profile.main_drawer
    device = fake_tuya.instances[0]
    original_set = device.set_multiple_values
    calls = {"count": 0}

    def delayed_set(data: dict[str, Any], nowait: bool = False) -> Any:
        result = original_set(data, nowait)
        calls["count"] += 1
        if data.get("2") is True:
            # Simulate the device reporting start a moment later.
            device.state["2"] = False
        return result

    with (
        patch.object(device, "set_multiple_values", side_effect=delayed_set),
        patch(
            "custom_components.demiand_air_fryer.coordinator.asyncio.sleep",
            new=AsyncMock(),
        ) as sleep,
    ):
        # The first refresh after the command sees start=False, then the
        # device flips it before the settle refresh.
        device.state["2"] = False

        async def flip_on_refresh(_delay: float) -> None:
            device.state["2"] = True

        sleep.side_effect = flip_on_refresh
        await coordinator.async_set_cooking(drawer, True)

    sleep.assert_awaited_once()
    assert calls["count"] >= 1
    assert coordinator.data["2"] is True


async def test_unreachable_is_logged_once_at_info(
    hass: HomeAssistant,
    fake_tuya: type[FakeTuyaDevice],
    make_entry: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unreachable device is reported at info level only, once per transition."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    caplog.clear()

    with caplog.at_level(logging.INFO, logger="custom_components.demiand_air_fryer"):
        fake_tuya.raise_error = OSError("unreachable")
        await coordinator.async_refresh()
        await coordinator.async_refresh()
        fake_tuya.raise_error = None
        await coordinator.async_refresh()

    records = [
        record
        for record in caplog.records
        if record.name.startswith("custom_components.demiand_air_fryer")
    ]
    assert [record.levelno for record in records] == [logging.INFO, logging.INFO]
    assert "is unavailable" in records[0].getMessage()
    assert "recovered" in records[1].getMessage()


async def test_failed_command_logs_at_debug_only(
    hass: HomeAssistant,
    fake_tuya: type[FakeTuyaDevice],
    make_entry: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failed command raises a translated error and logs at debug level."""
    coordinator = await _setup(hass, fake_tuya, make_entry)
    caplog.clear()
    fake_tuya.raise_error = OSError("unreachable")

    with (
        caplog.at_level(logging.DEBUG, logger="custom_components.demiand_air_fryer"),
        pytest.raises(HomeAssistantError),
    ):
        await coordinator.async_set_power(coordinator.profile.main_drawer, True)

    records = [
        record
        for record in caplog.records
        if record.name.startswith("custom_components.demiand_air_fryer")
    ]
    assert records
    assert all(record.levelno == logging.DEBUG for record in records)
