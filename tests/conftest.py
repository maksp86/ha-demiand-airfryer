"""Shared fixtures for Demiand Air Fryer tests."""

from collections.abc import Callable, Generator
from types import SimpleNamespace
from typing import Any, ClassVar
from unittest.mock import patch

import pytest
import tinytuya

from custom_components.demiand_air_fryer.const import (
    CONF_DEVICE_ID,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PORT,
    CONF_PRODUCT_ID,
    CONF_PROFILE,
    CONF_PROTOCOL_VERSION,
    DEFAULT_PORT,
    DOMAIN,
)
from custom_components.demiand_air_fryer.profile import DeviceProfile, default_profile
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

TEST_DEVICE_ID = "bf0000000000000000test"
TEST_LOCAL_KEY = "0123456789abcdef"
TEST_HOST = "192.168.10.20"
TEST_PRODUCT_ID = "testproductkey01"

DEFAULT_DPS: dict[str, Any] = {
    "1": True,
    "2": False,
    "3": "DIY",
    "5": "standby",
    "6": 200,
    "9": 10,
    "12": 0,
    "13": False,
}


UNSET: Any = object()


class FakeTuyaDevice:
    """In-memory stand-in for ``tinytuya.Device``."""

    instances: ClassVar[list[FakeTuyaDevice]] = []
    dps: ClassVar[dict[str, Any]] = {}
    status_result: ClassVar[Any] = UNSET
    set_result: ClassVar[Any] = UNSET
    raise_error: ClassVar[Exception | None] = None
    reject_start: ClassVar[bool] = False
    reset_on_power_on: ClassVar[bool] = False

    def __init__(self, **kwargs: Any) -> None:
        """Initialize the fake device."""
        self.kwargs = kwargs
        self.dev_id = kwargs.get("dev_id")
        self.address = kwargs.get("address")
        self.local_key = kwargs.get("local_key")
        self.version = kwargs.get("version")
        self.closed = False
        self.commands: list[dict[str, Any]] = []
        if FakeTuyaDevice.dps:
            self.state = dict(FakeTuyaDevice.dps)
        else:
            self.state = dict(DEFAULT_DPS)
        FakeTuyaDevice.instances.append(self)

    def status(self) -> Any:
        """Return the configured status response."""
        if FakeTuyaDevice.raise_error is not None:
            raise FakeTuyaDevice.raise_error
        if FakeTuyaDevice.status_result is not UNSET:
            return FakeTuyaDevice.status_result
        return {"dps": dict(self.state)}

    def set_multiple_values(self, data: dict[str, Any], nowait: bool = False) -> Any:
        """Record a command and update the fake state."""
        if FakeTuyaDevice.raise_error is not None:
            raise FakeTuyaDevice.raise_error
        if FakeTuyaDevice.set_result is not UNSET:
            return FakeTuyaDevice.set_result
        self.commands.append(dict(data))
        if FakeTuyaDevice.reset_on_power_on and data.get("1") is True:
            self.state.update({"1": True, "3": "DIY", "6": 200, "9": 10})
            return {"dps": {"1": True}}
        if FakeTuyaDevice.reject_start and data.get("2") is True:
            self.state["1"] = False
            self.state["2"] = False
            return {"dps": {"1": False}}
        self.state.update({str(key): value for key, value in data.items()})
        return {"dps": dict(data)}

    def close(self) -> None:
        """Mark the fake device as closed."""
        self.closed = True


@pytest.fixture(autouse=True)
def _reset_fake_tuya() -> Generator[None]:
    """Reset shared fake device state before each test."""
    FakeTuyaDevice.instances = []
    FakeTuyaDevice.dps = {}
    FakeTuyaDevice.status_result = UNSET
    FakeTuyaDevice.set_result = UNSET
    FakeTuyaDevice.raise_error = None
    FakeTuyaDevice.reject_start = False
    FakeTuyaDevice.reset_on_power_on = False
    yield
    FakeTuyaDevice.instances = []
    FakeTuyaDevice.dps = {}
    FakeTuyaDevice.status_result = UNSET
    FakeTuyaDevice.set_result = UNSET
    FakeTuyaDevice.raise_error = None
    FakeTuyaDevice.reject_start = False


@pytest.fixture
def mock_local() -> Generator[SimpleNamespace]:
    """Patch LAN discovery and validation used by the config flow."""
    with (
        patch(
            "custom_components.demiand_air_fryer.config_flow.find_device",
            return_value=None,
        ) as find_device,
        patch(
            "custom_components.demiand_air_fryer.config_flow.discover_devices",
            return_value=[],
        ) as discover_devices,
        patch(
            "custom_components.demiand_air_fryer.config_flow.validate_local",
            return_value={"dps": {}},
        ) as validate_local,
    ):
        yield SimpleNamespace(
            find_device=find_device,
            discover_devices=discover_devices,
            validate_local=validate_local,
        )


@pytest.fixture(autouse=True)
def fake_tuya() -> Generator[type[FakeTuyaDevice]]:
    """Patch tinytuya.Device with the in-memory fake for every test."""
    with patch.object(tinytuya, "Device", FakeTuyaDevice):
        yield FakeTuyaDevice


@pytest.fixture
def entry_data() -> dict[str, Any]:
    """Return valid config entry data using the default profile."""
    return {
        CONF_DEVICE_ID: TEST_DEVICE_ID,
        CONF_LOCAL_KEY: TEST_LOCAL_KEY,
        CONF_HOST: TEST_HOST,
        CONF_PORT: DEFAULT_PORT,
        CONF_PROTOCOL_VERSION: 3.5,
        CONF_PRODUCT_ID: TEST_PRODUCT_ID,
        CONF_MODEL: "Test Fryer",
        CONF_PROFILE: default_profile().to_dict(),
    }


@pytest.fixture
def make_entry(
    hass: HomeAssistant, entry_data: dict[str, Any]
) -> Callable[..., MockConfigEntry]:
    """Return a factory creating a config entry added to hass."""

    def _factory(
        *,
        data: dict[str, Any] | None = None,
        options: dict[str, Any] | None = None,
        profile: DeviceProfile | None = None,
        unique_id: str | None = TEST_DEVICE_ID,
        add: bool = True,
    ) -> MockConfigEntry:
        merged = dict(entry_data)
        if profile is not None:
            merged[CONF_PROFILE] = profile.to_dict()
        if data:
            merged.update(data)
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="Test Fryer",
            data=merged,
            options=options or {},
            unique_id=unique_id,
        )
        if add:
            entry.add_to_hass(hass)
        return entry

    return _factory
