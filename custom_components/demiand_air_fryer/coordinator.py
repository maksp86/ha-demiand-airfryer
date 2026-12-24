"""Coordinator for the Demiand Air Fryer integration."""

import asyncio
from collections.abc import Mapping
from datetime import datetime, timedelta
from functools import partial
import logging
import math
from typing import Any, override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailedUnreachable,
)

from .const import (
    AUTH_RETRY_DELAY,
    CONF_DEVICE_ID,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PORT,
    CONF_PROFILE,
    CONF_PROTOCOL_VERSION,
    CONF_SCAN_INTERVAL,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MANUFACTURER,
    NAME,
    POWER_ON_SETTLE_DELAY,
    SETTLE_REFRESH_DELAY,
    START_SETTLE_DELAY,
)
from .local import (
    LocalAirFryer,
    LocalAuthError,
    LocalConnectionError,
    is_device_at_host,
)
from .profile import DeviceProfile, DrawerProfile

_LOGGER = logging.getLogger(__name__)

type DemiandAirFryerConfigEntry = ConfigEntry["DemiandAirFryerCoordinator"]

_TRUE_STRINGS = frozenset({"1", "true", "on", "yes"})


def dp_value(dps: Mapping[str, Any], ids: tuple[int, ...]) -> Any:
    """Return the first non-None value for a list of DP ids."""
    for dp_id in ids:
        value = dps.get(str(dp_id))
        if value is not None:
            return value
    return None


def to_bool(value: Any) -> bool:
    """Interpret a Tuya DP value as a boolean."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in _TRUE_STRINGS
    return False


def scaled_value(
    dps: Mapping[str, Any], ids: tuple[int, ...], scale: int
) -> float | None:
    """Return a numeric DP value converted with its decimal scale."""
    value = dp_value(dps, ids)
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            return None
    else:
        return None
    if scale:
        return number / (10.0**scale)
    return number


def encode_scaled(value: float, scale: int) -> int:
    """Convert a user-facing number to the raw DP integer value."""
    number = value * (10.0**scale) if scale else value
    return math.floor(number + 0.5)


class DemiandAirFryerCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Poll the air fryer over the local network and send DP commands."""

    config_entry: DemiandAirFryerConfigEntry

    def __init__(self, hass: HomeAssistant, entry: DemiandAirFryerConfigEntry) -> None:
        """Initialize the coordinator."""
        scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=timedelta(seconds=scan_interval),
        )
        self.device_id: str = entry.data[CONF_DEVICE_ID]
        self.host: str = entry.data[CONF_HOST]
        self.profile = DeviceProfile.from_dict(entry.data[CONF_PROFILE])
        self.client = LocalAirFryer(
            device_id=self.device_id,
            host=self.host,
            local_key=entry.data[CONF_LOCAL_KEY],
            version=entry.data[CONF_PROTOCOL_VERSION],
            port=entry.data.get(CONF_PORT, DEFAULT_PORT),
        )
        self._lock = asyncio.Lock()
        self._settle_unsub: CALLBACK_TYPE | None = None
        self.device_info = DeviceInfo(
            identifiers={(DOMAIN, self.device_id)},
            manufacturer=MANUFACTURER,
            model=entry.data.get(CONF_MODEL) or NAME,
            name=entry.title,
            sw_version=self.profile.firmware_version,
        )

    @override
    async def async_shutdown(self) -> None:
        """Cancel pending delayed refreshes and shut the coordinator down."""
        if self._settle_unsub is not None:
            self._settle_unsub()
            self._settle_unsub = None
        await super().async_shutdown()

    async def _async_read_status(self) -> dict[str, Any]:
        """Read the device status once, holding the command lock."""
        async with self._lock:
            return await self.hass.async_add_executor_job(self.client.status)

    async def _async_confirm_auth_failure(self) -> bool:
        """Return True when discovery finds our device at the configured host."""
        return await self.hass.async_add_executor_job(
            partial(is_device_at_host, self.device_id, self.host)
        )

    async def _async_update_data(self) -> dict[str, Any]:
        """Read the current DPS from the air fryer."""
        try:
            return await self._async_read_status()
        except LocalConnectionError as err:
            _LOGGER.debug("Air fryer is unreachable: %s", err)
            raise UpdateFailedUnreachable(str(err)) from err
        except LocalAuthError as err:
            return await self._async_handle_auth_error(err)

    async def _async_handle_auth_error(self, err: LocalAuthError) -> dict[str, Any]:
        """Decide whether an auth-like error is a real local key rejection.

        TinyTuya reports failed session-key handshakes (for example while the
        air fryer is booting) and undecodable payloads from a foreign host on
        the configured IP as local key / version errors. Retry once and only
        ask for a new key when LAN discovery confirms that our air fryer is
        reachable at the configured address.
        """
        await asyncio.sleep(AUTH_RETRY_DELAY)
        try:
            return await self._async_read_status()
        except LocalConnectionError as retry_err:
            _LOGGER.debug("Air fryer is unreachable: %s", retry_err)
            raise UpdateFailedUnreachable(str(retry_err)) from retry_err
        except LocalAuthError as retry_err:
            if await self._async_confirm_auth_failure():
                _LOGGER.debug("Air fryer rejected the local key: %s", retry_err)
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN, translation_key="invalid_local_key"
                ) from retry_err
            _LOGGER.debug(
                "Air fryer is not confirmed at %s, treating as unreachable: %s",
                self.host,
                retry_err,
            )
            raise UpdateFailedUnreachable(str(retry_err)) from retry_err

    async def _async_settle_refresh(self, _now: datetime) -> None:
        """Refresh once more shortly after a command to catch transitions."""
        self._settle_unsub = None
        await self.async_refresh()

    def _schedule_settle_refresh(self) -> None:
        """Schedule a delayed refresh so slow device transitions are picked up."""
        if self._settle_unsub is not None:
            self._settle_unsub()
        self._settle_unsub = async_call_later(
            self.hass, SETTLE_REFRESH_DELAY, self._async_settle_refresh
        )

    async def _async_set_dps_once(self, payload: dict[str, Any]) -> None:
        """Send one control frame, holding the command lock."""
        async with self._lock:
            await self.hass.async_add_executor_job(
                partial(self.client.set_dps, payload)
            )

    async def _async_set_dps(self, payload: dict[str, Any]) -> None:
        """Send DPS with one retry and discovery confirmation for auth errors."""
        try:
            await self._async_set_dps_once(payload)
        except LocalConnectionError as err:
            _LOGGER.debug("Failed to send command to the air fryer: %s", err)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="cannot_connect"
            ) from err
        except LocalAuthError:
            # See _async_handle_auth_error: an auth-like error may come from a
            # foreign host on the configured IP or a transient handshake issue.
            await asyncio.sleep(AUTH_RETRY_DELAY)
            try:
                await self._async_set_dps_once(payload)
            except LocalConnectionError as err:
                _LOGGER.debug("Failed to send command to the air fryer: %s", err)
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="cannot_connect"
                ) from err
            except LocalAuthError as err:
                if await self._async_confirm_auth_failure():
                    _LOGGER.debug("Air fryer rejected the command: %s", err)
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="invalid_local_key"
                    ) from err
                _LOGGER.debug(
                    "Air fryer is not confirmed at %s, treating as unreachable: %s",
                    self.host,
                    err,
                )
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="cannot_connect"
                ) from err

    async def async_send_dps(self, dps: Mapping[str, Any]) -> None:
        """Send DPS to the air fryer and refresh the state."""
        payload = {str(key): value for key, value in dps.items()}
        await self._async_set_dps(payload)
        optimistic = dict(self.data or {})
        optimistic.update(payload)
        self.async_set_updated_data(optimistic)
        await self.async_refresh()
        self._schedule_settle_refresh()

    async def async_set_power(self, drawer: DrawerProfile, on: bool) -> None:
        """Turn the drawer power on or off."""
        await self.async_send_dps({str(dp_id): on for dp_id in drawer.switch_ids})

    async def async_set_cooking(self, drawer: DrawerProfile, on: bool) -> None:
        """Start or stop cooking.

        Starting mirrors the mobile app: resume from pause, make sure the
        power is on, then set the start DP. Without power the device ignores
        the start command.
        """
        if not on:
            await self.async_send_dps({str(dp_id): False for dp_id in drawer.start_ids})
            return

        data = self.data or {}
        desired: tuple[tuple[tuple[int, ...], Any], ...] = (
            (drawer.mode_ids, dp_value(data, drawer.mode_ids)),
            (drawer.temperature.ids, dp_value(data, drawer.temperature.ids)),
            (drawer.time.ids, dp_value(data, drawer.time.ids)),
        )
        if drawer.pause_ids and to_bool(dp_value(data, drawer.pause_ids)):
            await self.async_send_dps({str(dp_id): False for dp_id in drawer.pause_ids})
        if drawer.switch_ids and not to_bool(dp_value(data, drawer.switch_ids)):
            await self.async_send_dps({str(dp_id): True for dp_id in drawer.switch_ids})
            # The device resets mode, temperature and time to defaults right
            # after powering on. Wait for that and restore the desired values
            # one DP at a time (multi-DP frames are not reliable on all models).
            await asyncio.sleep(POWER_ON_SETTLE_DELAY)
            await self.async_refresh()
            current = self.data or {}
            for ids, value in desired:
                if not ids or value is None:
                    continue
                if all(current.get(str(dp_id)) == value for dp_id in ids):
                    continue
                await self.async_send_dps({str(dp_id): value for dp_id in ids})
        await self.async_send_dps({str(dp_id): True for dp_id in drawer.start_ids})
        if not self._is_cooking(drawer):
            # The device may need a moment before the start DP sticks. If it
            # still is not running afterwards, the start was rejected (for
            # example because the door or drawer is open).
            await asyncio.sleep(START_SETTLE_DELAY)
            await self.async_refresh()
            if not self._is_cooking(drawer):
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="start_failed"
                )

    def _is_cooking(self, drawer: DrawerProfile) -> bool:
        """Return True when the start DP reports an active program."""
        return to_bool(dp_value(self.data or {}, drawer.start_ids))

    async def async_set_pause(self, drawer: DrawerProfile, paused: bool) -> None:
        """Pause or resume cooking."""
        await self.async_send_dps({str(dp_id): paused for dp_id in drawer.pause_ids})

    async def async_set_temperature(self, drawer: DrawerProfile, value: float) -> None:
        """Set the target temperature."""
        raw = encode_scaled(value, drawer.temperature.scale)
        await self.async_send_dps({str(dp_id): raw for dp_id in drawer.temperature.ids})

    async def async_set_time(self, drawer: DrawerProfile, value: float) -> None:
        """Set the cooking time in minutes."""
        raw = encode_scaled(value, drawer.time.scale)
        await self.async_send_dps({str(dp_id): raw for dp_id in drawer.time.ids})

    async def async_set_mode(self, drawer: DrawerProfile, mode: str) -> None:
        """Select a cooking program."""
        await self.async_send_dps({str(dp_id): mode for dp_id in drawer.mode_ids})

    async def async_set_fan_speed(
        self, drawer: DrawerProfile, value: int | str
    ) -> None:
        """Select a fan speed."""
        if drawer.fan_speed is None:
            return
        await self.async_send_dps({str(dp_id): value for dp_id in drawer.fan_speed.ids})

    async def async_set_function(self, ids: tuple[int, ...], on: bool) -> None:
        """Set a boolean function DP."""
        await self.async_send_dps({str(dp_id): on for dp_id in ids})
