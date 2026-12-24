"""Local control of Demiand air fryers over the Tuya LAN protocol.

TinyTuya implements the Tuya LAN protocol (3.1-3.5), discovery and framing.
This module wraps it with typed errors and a small, synchronous API that is
called from the event loop through `hass.async_add_executor_job`.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
import ipaddress
import logging
import socket
from typing import Any

import tinytuya

from homeassistant.exceptions import HomeAssistantError

from .const import (
    DEFAULT_DISCOVERY_TIMEOUT,
    DEFAULT_LOCAL_TIMEOUT,
    DEFAULT_PORT,
    SUPPORTED_PROTOCOL_VERSIONS,
)

_LOGGER = logging.getLogger(__name__)

ERR_PAYLOAD = 904
ERR_KEY_OR_VER = 914
_AUTH_ERROR_CODES = frozenset({ERR_PAYLOAD, ERR_KEY_OR_VER})


class LocalError(HomeAssistantError):
    """Base error for local (LAN) communication."""


class LocalConnectionError(LocalError):
    """The air fryer cannot be reached or returned an invalid response."""


class LocalAuthError(LocalError):
    """The air fryer rejected the local key or the protocol version."""


@dataclass(frozen=True, slots=True)
class DiscoveredDevice:
    """An air fryer found on the local network."""

    device_id: str
    host: str
    product_key: str | None = None
    version: float | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)


def parse_protocol_version(value: Any) -> float | None:
    """Return a supported Tuya protocol version or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        version = float(str(value))
    except TypeError, ValueError:
        return None
    return version if version in SUPPORTED_PROTOCOL_VERSIONS else None


def _check_result(result: Any) -> Mapping[str, Any]:
    """Validate a TinyTuya response and raise typed errors."""
    if result is None:
        raise LocalConnectionError("No response from the air fryer")
    if not isinstance(result, Mapping):
        raise LocalConnectionError("Unexpected response from the air fryer")
    err = result.get("Err")
    if err is not None:
        code: int | None = None
        try:
            code = int(str(err))
        except ValueError:
            code = None
        if code in _AUTH_ERROR_CODES:
            raise LocalAuthError(
                f"Air fryer rejected the local key or protocol version (error {err})"
            )
        raise LocalConnectionError(
            f"Air fryer communication error {err}: {result.get('Error')}"
        )
    return result


class LocalAirFryer:
    """Synchronous local client for a single air fryer."""

    def __init__(
        self,
        device_id: str,
        host: str,
        local_key: str,
        version: float,
        *,
        port: int = DEFAULT_PORT,
        timeout: float = DEFAULT_LOCAL_TIMEOUT,
    ) -> None:
        """Initialize the client."""
        self.device_id = device_id
        self.host = host
        self.local_key = local_key
        self.version = float(version)
        self.port = port
        self.timeout = timeout
        self._device: Any | None = None

    def _get_device(self) -> Any:
        """Create the TinyTuya device lazily."""
        if self._device is None:
            self._device = tinytuya.Device(
                dev_id=self.device_id,
                address=self.host,
                local_key=self.local_key,
                version=self.version,
                port=self.port,
                connection_timeout=self.timeout,
                connection_retry_limit=1,
                connection_retry_delay=0,
                persist=False,
            )
        return self._device

    def close(self) -> None:
        """Close the underlying socket and drop the TinyTuya device."""
        device, self._device = self._device, None
        if device is not None:
            try:
                device.close()
            except Exception:
                _LOGGER.debug("Error closing TinyTuya device", exc_info=True)

    def status(self) -> dict[str, Any]:
        """Read the current DPS mapping from the device."""
        try:
            result = self._get_device().status()
        except Exception as err:
            self.close()
            raise LocalConnectionError(f"Cannot talk to the air fryer: {err}") from err
        if isinstance(result, Mapping) and result.get("Err") is not None:
            self.close()
        checked = _check_result(result)
        dps = checked.get("dps")
        if not isinstance(dps, Mapping):
            raise LocalConnectionError("Air fryer response has no DPS")
        return {str(key): value for key, value in dps.items()}

    def set_dps(self, dps: Mapping[str, Any]) -> dict[str, Any]:
        """Send a DPS command and wait for the device acknowledgement."""
        payload = {str(key): value for key, value in dps.items()}
        if not payload:
            raise ValueError("dps must not be empty")
        try:
            result = self._get_device().set_multiple_values(payload, nowait=False)
        except Exception as err:
            self.close()
            raise LocalConnectionError(f"Cannot talk to the air fryer: {err}") from err
        if isinstance(result, Mapping) and result.get("Err") is not None:
            self.close()
        checked = _check_result(result)
        return dict(checked)


def discover_devices(
    timeout: float = DEFAULT_DISCOVERY_TIMEOUT,
) -> list[DiscoveredDevice]:
    """Discover Tuya devices on the local network via UDP broadcast."""
    try:
        raw = tinytuya.deviceScan(False, timeout, color=False, poll=False)
    except Exception as err:
        _LOGGER.debug("LAN discovery failed: %s", err)
        return []

    if isinstance(raw, Mapping):
        items: list[tuple[Any, Any]] = list(raw.items())
    elif isinstance(raw, list):
        items = [(None, item) for item in raw]
    else:
        return []

    found: list[DiscoveredDevice] = []
    for key, info in items:
        if not isinstance(info, Mapping):
            continue
        device_id = None
        for name in ("gwId", "deviceId", "devId", "id"):
            value = info.get(name)
            if value:
                device_id = str(value)
                break
        if not device_id:
            continue
        host: str | None = None
        if isinstance(key, str) and key:
            try:
                ipaddress.ip_address(key)
            except ValueError:
                host = None
            else:
                host = key
        if not host:
            candidate = info.get("ip") or info.get("address")
            host = str(candidate) if candidate else None
        if not host:
            continue
        product_key = info.get("productKey") or info.get("productId")
        found.append(
            DiscoveredDevice(
                device_id=device_id,
                host=host,
                product_key=str(product_key) if product_key else None,
                version=parse_protocol_version(info.get("version")),
                raw=dict(info),
            )
        )
    return found


def find_device(
    device_id: str, timeout: float = DEFAULT_DISCOVERY_TIMEOUT
) -> DiscoveredDevice | None:
    """Find a specific device on the local network."""
    for device in discover_devices(timeout):
        if device.device_id == device_id:
            return device
    return None


def validate_local(
    device_id: str,
    host: str,
    local_key: str,
    version: float,
    *,
    port: int = DEFAULT_PORT,
    timeout: float = DEFAULT_LOCAL_TIMEOUT,
) -> dict[str, Any]:
    """Connect to the device and read its status once."""
    client = LocalAirFryer(
        device_id, host, local_key, version, port=port, timeout=timeout
    )
    try:
        return client.status()
    finally:
        client.close()


def _host_matches(configured: str, discovered: str) -> bool:
    """Return True when the configured host resolves to the discovered IP."""
    if configured == discovered:
        return True
    try:
        return socket.gethostbyname(configured) == discovered
    except OSError:
        return False


def is_device_at_host(
    device_id: str, host: str, timeout: float = DEFAULT_DISCOVERY_TIMEOUT
) -> bool:
    """Return True when LAN discovery finds the device at the configured host.

    TinyTuya reports failed session-key handshakes (for example while the air
    fryer is booting) and undecodable payloads from a foreign host on the
    configured IP as local key / version errors. Discovery proves that the
    device which rejected the key is really our air fryer at the configured
    address; otherwise the device is treated as unreachable instead of asking
    the user for a new local key.
    """
    for device in discover_devices(timeout):
        if device.device_id == device_id:
            return _host_matches(host, device.host)
    return False
