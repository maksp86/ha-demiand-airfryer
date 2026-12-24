"""Tests for the local TinyTuya wrapper."""

from typing import Any
from unittest.mock import patch

import pytest
import tinytuya

from custom_components.demiand_air_fryer.local import (
    DiscoveredDevice,
    LocalAirFryer,
    LocalAuthError,
    LocalConnectionError,
    discover_devices,
    find_device,
    is_device_at_host,
    parse_protocol_version,
    validate_local,
)

from .conftest import TEST_DEVICE_ID, TEST_HOST, TEST_LOCAL_KEY, FakeTuyaDevice


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("3.5", 3.5),
        (3.3, 3.3),
        ("3.1", 3.1),
        ("3.6", None),
        ("bad", None),
        (None, None),
        (True, None),
    ],
)
def test_parse_protocol_version(value: Any, expected: float | None) -> None:
    """Only supported protocol versions are accepted."""
    assert parse_protocol_version(value) == expected


def _client(**kwargs: Any) -> LocalAirFryer:
    return LocalAirFryer(TEST_DEVICE_ID, TEST_HOST, TEST_LOCAL_KEY, 3.5, **kwargs)


def test_status_success(fake_tuya: type[FakeTuyaDevice]) -> None:
    """Status returns a string-keyed DPS mapping."""
    fake_tuya.dps = {"1": True, "5": "standby"}
    client = _client()
    assert client.status() == {"1": True, "5": "standby"}
    device = fake_tuya.instances[0]
    assert device.kwargs["dev_id"] == TEST_DEVICE_ID
    assert device.kwargs["address"] == TEST_HOST
    assert device.kwargs["local_key"] == TEST_LOCAL_KEY
    assert device.kwargs["version"] == 3.5
    assert device.kwargs["connection_timeout"] == 5.0
    assert device.kwargs["connection_retry_limit"] == 1
    assert device.kwargs["persist"] is False
    # The same TinyTuya instance is reused between calls.
    client.status()
    assert len(fake_tuya.instances) == 1


def test_status_reuses_client(fake_tuya: type[FakeTuyaDevice]) -> None:
    """A fresh TinyTuya device is created after a reset."""
    client = _client()
    client.status()
    client.close()
    assert fake_tuya.instances[0].closed is True
    client.status()
    assert len(fake_tuya.instances) == 2


@pytest.mark.parametrize(
    ("result", "exc_type"),
    [
        ({"Err": "904", "Error": "Unexpected Payload"}, LocalAuthError),
        ({"Err": "914", "Error": "Check device key or version"}, LocalAuthError),
        ({"Err": "901", "Error": "Network Error"}, LocalConnectionError),
        ({"Err": "timeout"}, LocalConnectionError),
        (None, LocalConnectionError),
        ("not-a-dict", LocalConnectionError),
        ({"dps": "not-a-dict"}, LocalConnectionError),
    ],
)
def test_status_errors(
    fake_tuya: type[FakeTuyaDevice], result: Any, exc_type: type[Exception]
) -> None:
    """TinyTuya error payloads are mapped to typed errors."""
    fake_tuya.status_result = result
    client = _client()
    with pytest.raises(exc_type):
        client.status()


def test_status_exception(fake_tuya: type[FakeTuyaDevice]) -> None:
    """Socket errors are wrapped into LocalConnectionError."""
    fake_tuya.raise_error = OSError("socket closed")
    client = _client()
    with pytest.raises(LocalConnectionError, match="socket closed"):
        client.status()
    assert fake_tuya.instances[0].closed is True


def test_set_dps_success(fake_tuya: type[FakeTuyaDevice]) -> None:
    """Commands are sent as string-keyed DPS."""
    client = _client()
    result = client.set_dps({"6": 180, 9: 5})
    assert result == {"dps": {"6": 180, "9": 5}}
    assert fake_tuya.instances[0].commands == [{"6": 180, "9": 5}]
    assert fake_tuya.instances[0].state["6"] == 180


def test_set_dps_empty(fake_tuya: type[FakeTuyaDevice]) -> None:
    """An empty command is rejected before touching the device."""
    client = _client()
    with pytest.raises(ValueError, match="must not be empty"):
        client.set_dps({})
    assert fake_tuya.instances == []


@pytest.mark.parametrize(
    ("result", "exc_type"),
    [
        ({"Err": "904"}, LocalAuthError),
        ({"Err": "902"}, LocalConnectionError),
        (None, LocalConnectionError),
        ([], LocalConnectionError),
    ],
)
def test_set_dps_errors(
    fake_tuya: type[FakeTuyaDevice], result: Any, exc_type: type[Exception]
) -> None:
    """Command errors are mapped to typed errors."""
    fake_tuya.set_result = result
    client = _client()
    with pytest.raises(exc_type):
        client.set_dps({"6": 180})


def test_set_dps_exception(fake_tuya: type[FakeTuyaDevice]) -> None:
    """Exceptions from TinyTuya are wrapped."""
    fake_tuya.raise_error = TimeoutError("timed out")
    client = _client()
    with pytest.raises(LocalConnectionError, match="timed out"):
        client.set_dps({"6": 180})


def test_close_swallows_errors() -> None:
    """Closing a broken device never raises."""

    class BrokenDevice:
        def close(self) -> None:
            raise OSError("already closed")

    client = _client()
    client._device = BrokenDevice()
    client.close()
    assert client._device is None


def test_discover_devices_dict() -> None:
    """Dict scan results are normalized."""
    raw = {
        "192.168.1.91": {
            "gwId": "dev1",
            "productKey": "pk1",
            "version": "3.5",
            "ip": "192.168.1.91",
        },
        "192.168.1.92": {
            "id": "dev2",
            "productId": "pk2",
            "version": "9.9",
            "ip": "192.168.1.92",
        },
        "192.168.1.93": {"ip": "192.168.1.93"},
        "192.168.1.94": "junk",
    }
    with patch.object(tinytuya, "deviceScan", return_value=raw) as scan:
        devices = discover_devices(3.0)
    scan.assert_called_once_with(False, 3.0, color=False, poll=False)
    assert len(devices) == 2
    assert devices[0] == DiscoveredDevice(
        device_id="dev1",
        host="192.168.1.91",
        product_key="pk1",
        version=3.5,
    )
    assert devices[1].device_id == "dev2"
    assert devices[1].product_key == "pk2"
    assert devices[1].version is None
    assert devices[1].host == "192.168.1.92"


def test_discover_devices_list_and_fallbacks() -> None:
    """List results, host fallbacks and device id aliases are supported."""
    raw = [
        {"deviceId": "dev1", "ip": "10.0.0.5", "version": "3.3"},
        {"devId": "dev2", "address": "10.0.0.6"},
        {"gwId": "dev3"},
        {"gwId": "dev4", "ip": ""},
        "junk",
    ]
    with patch.object(tinytuya, "deviceScan", return_value=raw):
        devices = discover_devices()
    assert [device.device_id for device in devices] == ["dev1", "dev2"]
    assert devices[0].host == "10.0.0.5"
    assert devices[0].version == 3.3
    assert devices[1].host == "10.0.0.6"


def test_discover_devices_keyed_by_id() -> None:
    """A scan keyed by device id falls back to the ip field."""
    raw = {"dev1": {"gwId": "dev1", "ip": "10.0.0.7", "version": "3.4"}}
    with patch.object(tinytuya, "deviceScan", return_value=raw):
        devices = discover_devices()
    assert devices == [
        DiscoveredDevice(
            device_id="dev1", host="10.0.0.7", product_key=None, version=3.4
        )
    ]


def test_discover_devices_failures() -> None:
    """Scan errors and unexpected results yield an empty list."""
    with patch.object(tinytuya, "deviceScan", side_effect=OSError("no net")):
        assert discover_devices() == []
    with patch.object(tinytuya, "deviceScan", return_value=None):
        assert discover_devices() == []
    with patch.object(tinytuya, "deviceScan", return_value={"1.2.3.4": {}}):
        assert discover_devices() == []


def test_find_device() -> None:
    """find_device matches by device id."""
    found = DiscoveredDevice(device_id="dev2", host="10.0.0.2")
    with patch(
        "custom_components.demiand_air_fryer.local.discover_devices",
        return_value=[DiscoveredDevice(device_id="dev1", host="10.0.0.1"), found],
    ):
        assert find_device("dev2") == found
        assert find_device("missing") is None


def test_validate_local(fake_tuya: type[FakeTuyaDevice]) -> None:
    """validate_local reads status once and closes the socket."""
    fake_tuya.dps = {"1": False}
    assert validate_local(
        TEST_DEVICE_ID, TEST_HOST, TEST_LOCAL_KEY, 3.3, port=6669, timeout=2.0
    ) == {"1": False}
    device = fake_tuya.instances[0]
    assert device.kwargs["port"] == 6669
    assert device.kwargs["connection_timeout"] == 2.0
    assert device.closed is True


def test_is_device_at_host() -> None:
    """Discovery confirms the device only at the configured address."""
    found = [
        DiscoveredDevice(device_id="dev1", host="10.0.0.5"),
        DiscoveredDevice(device_id="dev2", host="10.0.0.6"),
    ]
    with patch(
        "custom_components.demiand_air_fryer.local.discover_devices",
        return_value=found,
    ):
        assert is_device_at_host("dev1", "10.0.0.5") is True
        assert is_device_at_host("dev1", "10.0.0.6") is False
        assert is_device_at_host("missing", "10.0.0.5") is False

    with patch(
        "custom_components.demiand_air_fryer.local.discover_devices",
        return_value=[],
    ):
        assert is_device_at_host("dev1", "10.0.0.5") is False

    single = [DiscoveredDevice(device_id="dev1", host="10.0.0.5")]
    with (
        patch(
            "custom_components.demiand_air_fryer.local.discover_devices",
            return_value=single,
        ),
        patch(
            "custom_components.demiand_air_fryer.local.socket.gethostbyname",
            return_value="10.0.0.5",
        ),
    ):
        assert is_device_at_host("dev1", "airfryer.local") is True

    with (
        patch(
            "custom_components.demiand_air_fryer.local.discover_devices",
            return_value=single,
        ),
        patch(
            "custom_components.demiand_air_fryer.local.socket.gethostbyname",
            side_effect=OSError("dns"),
        ),
    ):
        assert is_device_at_host("dev1", "airfryer.local") is False
