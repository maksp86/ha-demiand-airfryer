"""Tests for manual setup, reauth, reconfigure and options flows."""

from types import SimpleNamespace
from typing import Any

import aiohttp

from custom_components.demiand_air_fryer.const import (
    CONF_ACCESS_TOKEN,
    CONF_DEVICE_ID,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_NAME,
    CONF_PRODUCT_ID,
    CONF_PROFILE,
    CONF_PROTOCOL_VERSION,
    CONF_SCAN_INTERVAL,
    DOMAIN,
    NAME,
)
from custom_components.demiand_air_fryer.local import (
    DiscoveredDevice,
    LocalAuthError,
    LocalConnectionError,
)
from custom_components.demiand_air_fryer.profile import default_profile, parse_settings
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_RECONFIGURE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from .conftest import (
    TEST_DEVICE_ID,
    TEST_HOST,
    TEST_LOCAL_KEY,
    TEST_PRODUCT_ID,
    FakeTuyaDevice,
)
from .flow_helpers import (
    DEVICES_URL,
    SETTINGS_URL,
    choose_menu,
    init_user_flow,
    mock_devices,
    mock_settings,
    settings_data,
    submit,
)

NEW_KEY = "newkey1234567890"


async def test_manual_flow_with_lan_scan(
    hass: HomeAssistant, mock_local: SimpleNamespace
) -> None:
    """A LAN scan offers discovered devices and reuses the detected address."""
    mock_local.discover_devices.return_value = [
        DiscoveredDevice(
            device_id="dev1", host="192.168.1.60", product_key="pk1", version=3.5
        )
    ]
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    result = await choose_menu(hass, flow_id, "manual")
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "manual"
    assert result["description_placeholders"] == {"discovered": "dev1 (192.168.1.60)"}
    mock_local.discover_devices.assert_called_once_with(timeout=4.0)

    result = await submit(hass, flow_id, {CONF_DEVICE_ID: "dev1"})
    assert result["step_id"] == "manual_details"
    assert result["description_placeholders"] == {"device_id": "dev1"}

    result = await submit(
        hass,
        flow_id,
        {
            CONF_LOCAL_KEY: TEST_LOCAL_KEY,
            CONF_HOST: "",
            CONF_PROTOCOL_VERSION: "3.3",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == NAME
    data = result["data"]
    assert data[CONF_DEVICE_ID] == "dev1"
    assert data[CONF_HOST] == "192.168.1.60"
    assert data[CONF_PROTOCOL_VERSION] == 3.5
    assert data[CONF_PRODUCT_ID] == "pk1"
    assert data[CONF_MODEL] is None
    assert data[CONF_PROFILE] == default_profile().to_dict()
    mock_local.validate_local.assert_called_once_with(
        "dev1", "192.168.1.60", TEST_LOCAL_KEY, 3.5, port=6668
    )


async def test_manual_flow_explicit_host_and_version(
    hass: HomeAssistant, mock_local: SimpleNamespace
) -> None:
    """An explicitly entered host and protocol version take precedence."""
    mock_local.discover_devices.return_value = [
        DiscoveredDevice(device_id="dev1", host="192.168.1.60", version=3.5)
    ]
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "manual")
    await submit(hass, flow_id, {CONF_DEVICE_ID: "dev1"})
    result = await submit(
        hass,
        flow_id,
        {
            CONF_LOCAL_KEY: TEST_LOCAL_KEY,
            CONF_HOST: "192.168.1.61",
            CONF_PROTOCOL_VERSION: "3.4",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "192.168.1.61"
    assert result["data"][CONF_PROTOCOL_VERSION] == 3.4
    mock_local.validate_local.assert_called_once_with(
        "dev1", "192.168.1.61", TEST_LOCAL_KEY, 3.4, port=6668
    )


async def test_manual_flow_discovered_without_version(
    hass: HomeAssistant, mock_local: SimpleNamespace
) -> None:
    """A discovered device without version uses the default version."""
    mock_local.discover_devices.return_value = [
        DiscoveredDevice(device_id="dev1", host="192.168.1.60", version=None)
    ]
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "manual")
    await submit(hass, flow_id, {CONF_DEVICE_ID: "dev1"})
    result = await submit(
        hass, flow_id, {CONF_LOCAL_KEY: TEST_LOCAL_KEY, CONF_HOST: ""}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PROTOCOL_VERSION] == 3.3


async def test_manual_flow_no_scan_with_access_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
) -> None:
    """A Demiand access token loads the model-specific profile."""
    mock_local.discover_devices.return_value = []
    mock_devices(
        aioclient_mock,
        {
            "result": 1,
            "data": {
                "items": [
                    {"deviceId": "dev9", "name": "Cellar Fryer", "uid": "u9"},
                    {"deviceId": "", "name": "Catalog"},
                ]
            },
        },
    )
    mock_settings(aioclient_mock)

    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    result = await choose_menu(hass, flow_id, "manual")
    assert result["step_id"] == "manual"
    assert result["description_placeholders"] == {"discovered": "—"}

    result = await submit(hass, flow_id, {CONF_DEVICE_ID: "dev9"})
    assert result["step_id"] == "manual_details"

    result = await submit(
        hass,
        flow_id,
        {
            CONF_LOCAL_KEY: TEST_LOCAL_KEY,
            CONF_HOST: "10.0.0.5",
            CONF_PROTOCOL_VERSION: "3.3",
            CONF_ACCESS_TOKEN: "tok",
            CONF_NAME: "My Fryer",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "My Fryer"
    data = result["data"]
    assert data[CONF_DEVICE_ID] == "dev9"
    assert data[CONF_MODEL] == "Cellar Fryer"
    assert data[CONF_HOST] == "10.0.0.5"
    assert data[CONF_PROTOCOL_VERSION] == 3.3
    assert data[CONF_PRODUCT_ID] is None
    assert data[CONF_PROFILE] == parse_settings(settings_data()).to_dict()
    assert data[CONF_PROFILE]["is_default"] is False

    calls = aioclient_mock.mock_calls
    assert [str(call[1]) for call in calls] == [DEVICES_URL, SETTINGS_URL]
    assert calls[0][3]["X-Authorization"] == "Bearer tok"
    assert calls[1][2] == {"id": "dev9"}


async def test_manual_flow_auto_host_discovery(
    hass: HomeAssistant, mock_local: SimpleNamespace
) -> None:
    """An empty host is discovered on the LAN during manual setup."""
    mock_local.discover_devices.return_value = []
    mock_local.find_device.return_value = DiscoveredDevice(
        device_id="dev9", host="10.0.0.12", product_key="pk9", version=3.4
    )
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "manual")
    await submit(hass, flow_id, {CONF_DEVICE_ID: "dev9"})
    result = await submit(
        hass,
        flow_id,
        {
            CONF_LOCAL_KEY: TEST_LOCAL_KEY,
            CONF_HOST: "",
            CONF_PROTOCOL_VERSION: "3.3",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "10.0.0.12"
    assert result["data"][CONF_PROTOCOL_VERSION] == 3.4
    assert result["data"][CONF_PRODUCT_ID] == "pk9"
    mock_local.find_device.assert_called_once_with("dev9", timeout=4.0)
    mock_local.validate_local.assert_called_once_with(
        "dev9", "10.0.0.12", TEST_LOCAL_KEY, 3.4, port=6668
    )


async def test_manual_flow_auto_host_without_product_key(
    hass: HomeAssistant, mock_local: SimpleNamespace
) -> None:
    """A discovered device without product key keeps the chosen version."""
    mock_local.discover_devices.return_value = []
    mock_local.find_device.return_value = DiscoveredDevice(
        device_id="dev9", host="10.0.0.12", version=None
    )
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "manual")
    await submit(hass, flow_id, {CONF_DEVICE_ID: "dev9"})
    result = await submit(
        hass,
        flow_id,
        {
            CONF_LOCAL_KEY: TEST_LOCAL_KEY,
            CONF_HOST: "",
            CONF_PROTOCOL_VERSION: "3.3",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "10.0.0.12"
    assert result["data"][CONF_PROTOCOL_VERSION] == 3.3
    assert result["data"][CONF_PRODUCT_ID] is None


async def test_manual_empty_device_id(
    hass: HomeAssistant, mock_local: SimpleNamespace
) -> None:
    """An empty device id is rejected both with and without scan results."""
    mock_local.discover_devices.return_value = []
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "manual")
    result = await submit(hass, flow_id, {CONF_DEVICE_ID: "  "})
    assert result["step_id"] == "manual"
    assert result["errors"] == {CONF_DEVICE_ID: "invalid_device_id"}

    mock_local.discover_devices.return_value = [
        DiscoveredDevice(device_id="dev1", host="192.168.1.60", version=3.5)
    ]
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "manual")
    result = await submit(hass, flow_id, {CONF_DEVICE_ID: ""})
    assert result["step_id"] == "manual"
    assert result["errors"] == {CONF_DEVICE_ID: "invalid_device_id"}


async def test_manual_details_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
) -> None:
    """Manual connection details validate the key, token and address."""
    mock_local.discover_devices.return_value = []
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "manual")
    await submit(hass, flow_id, {CONF_DEVICE_ID: "dev9"})

    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: "short"})
    assert result["step_id"] == "manual_details"
    assert result["errors"] == {CONF_LOCAL_KEY: "invalid_local_key"}

    base_input: dict[str, Any] = {
        CONF_LOCAL_KEY: TEST_LOCAL_KEY,
        CONF_HOST: "10.0.0.5",
        CONF_PROTOCOL_VERSION: "3.3",
    }
    token_input = {**base_input, CONF_ACCESS_TOKEN: "tok"}
    token_cases: list[tuple[list[tuple[str, dict[str, Any]]], str]] = [
        (
            [(DEVICES_URL, {"json": {"errors": [{"code": "invalid-token"}]}})],
            "invalid_auth",
        ),
        ([(DEVICES_URL, {"exc": aiohttp.ClientError("boom")})], "cannot_connect"),
        (
            [(DEVICES_URL, {"json": {"errors": [{"code": "boom"}]}})],
            "cannot_load_settings",
        ),
        (
            [
                (DEVICES_URL, {"json": {"result": 1, "data": {"items": []}}}),
                (SETTINGS_URL, {"json": {"result": 1, "data": {"other": True}}}),
            ],
            "cannot_load_settings",
        ),
    ]
    for registrations, expected in token_cases:
        aioclient_mock.clear_requests()
        for url, kwargs in registrations:
            aioclient_mock.post(url, **kwargs)
        result = await submit(hass, flow_id, token_input)
        assert result["step_id"] == "manual_details"
        assert result["errors"] == {CONF_ACCESS_TOKEN: expected}

    # Without a token and with an empty host: discovery fails.
    result = await submit(
        hass,
        flow_id,
        {CONF_LOCAL_KEY: TEST_LOCAL_KEY, CONF_HOST: "", CONF_ACCESS_TOKEN: ""},
    )
    assert result["errors"] == {CONF_HOST: "cannot_discover"}

    # Local validation errors.
    mock_local.validate_local.side_effect = LocalAuthError("bad")
    result = await submit(hass, flow_id, base_input)
    assert result["errors"] == {"base": "invalid_auth"}

    mock_local.validate_local.side_effect = LocalConnectionError("down")
    result = await submit(hass, flow_id, base_input)
    assert result["errors"] == {"base": "cannot_connect"}

    mock_local.validate_local.side_effect = None
    mock_local.validate_local.return_value = {"dps": {}}
    aioclient_mock.clear_requests()
    mock_devices(aioclient_mock)
    mock_settings(aioclient_mock)
    result = await submit(hass, flow_id, token_input)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_DEVICE_ID] == "dev9"


async def test_manual_flow_token_without_matching_device(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
) -> None:
    """A token that does not list the device still loads its settings."""
    mock_local.discover_devices.return_value = []
    mock_devices(
        aioclient_mock,
        {"result": 1, "data": {"items": [{"deviceId": "other", "name": "Other"}]}},
    )
    mock_settings(aioclient_mock)
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "manual")
    await submit(hass, flow_id, {CONF_DEVICE_ID: "dev9"})
    result = await submit(
        hass,
        flow_id,
        {
            CONF_LOCAL_KEY: TEST_LOCAL_KEY,
            CONF_HOST: "10.0.0.5",
            CONF_PROTOCOL_VERSION: "3.3",
            CONF_ACCESS_TOKEN: "tok",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_MODEL] is None


async def test_reauth_flow(
    hass: HomeAssistant,
    fake_tuya: type[FakeTuyaDevice],
    mock_local: SimpleNamespace,
    make_entry: Any,
) -> None:
    """Reauth validates and stores a new local key."""
    entry: MockConfigEntry = make_entry()
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
        data=entry.data,
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"] == {"name": "Test Fryer"}
    flow_id = result["flow_id"]

    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: "short"})
    assert result["errors"] == {CONF_LOCAL_KEY: "invalid_local_key"}

    mock_local.validate_local.side_effect = LocalAuthError("bad")
    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: NEW_KEY})
    assert result["errors"] == {"base": "invalid_auth"}

    mock_local.validate_local.side_effect = LocalConnectionError("down")
    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: NEW_KEY})
    assert result["errors"] == {"base": "cannot_connect"}

    mock_local.validate_local.side_effect = None
    mock_local.validate_local.return_value = {"dps": {}}
    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: NEW_KEY})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()

    assert entry.data[CONF_LOCAL_KEY] == NEW_KEY
    assert entry.unique_id == TEST_DEVICE_ID
    mock_local.validate_local.assert_called_with(
        TEST_DEVICE_ID, TEST_HOST, NEW_KEY, 3.5, port=6668
    )
    assert entry.state.name == "LOADED"


async def test_reconfigure_flow_without_token(
    hass: HomeAssistant,
    fake_tuya: type[FakeTuyaDevice],
    mock_local: SimpleNamespace,
    make_entry: Any,
) -> None:
    """Reconfigure updates address and version and keeps the local key."""
    entry: MockConfigEntry = make_entry()
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    assert result["description_placeholders"] == {
        "name": "Test Fryer",
        "device_id": TEST_DEVICE_ID,
    }
    flow_id = result["flow_id"]

    result = await submit(
        hass,
        flow_id,
        {
            CONF_HOST: "10.0.0.8",
            CONF_PROTOCOL_VERSION: "3.4",
            CONF_LOCAL_KEY: "",
            CONF_ACCESS_TOKEN: "",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    assert entry.data[CONF_HOST] == "10.0.0.8"
    assert entry.data[CONF_PROTOCOL_VERSION] == 3.4
    assert entry.data[CONF_LOCAL_KEY] == TEST_LOCAL_KEY
    assert entry.data[CONF_PROFILE] == default_profile().to_dict()
    mock_local.validate_local.assert_called_with(
        TEST_DEVICE_ID, "10.0.0.8", TEST_LOCAL_KEY, 3.4, port=6668
    )
    assert fake_tuya.instances[-1].kwargs["address"] == "10.0.0.8"


async def test_reconfigure_flow_with_new_key_and_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    fake_tuya: type[FakeTuyaDevice],
    mock_local: SimpleNamespace,
    make_entry: Any,
) -> None:
    """Reconfigure can replace the key and refresh the profile with a token."""
    entry: MockConfigEntry = make_entry()
    mock_devices(
        aioclient_mock,
        {
            "result": 1,
            "data": {
                "items": [
                    {"deviceId": TEST_DEVICE_ID, "name": "Kitchen Fryer", "uid": "u"}
                ]
            },
        },
    )
    mock_settings(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    flow_id = result["flow_id"]

    result = await submit(
        hass,
        flow_id,
        {
            CONF_HOST: "10.0.0.9",
            CONF_PROTOCOL_VERSION: "3.5",
            CONF_LOCAL_KEY: NEW_KEY,
            CONF_ACCESS_TOKEN: "tok",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    assert entry.data[CONF_LOCAL_KEY] == NEW_KEY
    assert entry.data[CONF_HOST] == "10.0.0.9"
    assert entry.data[CONF_PROFILE] == parse_settings(settings_data()).to_dict()
    mock_local.validate_local.assert_called_with(
        TEST_DEVICE_ID, "10.0.0.9", NEW_KEY, 3.5, port=6668
    )
    assert aioclient_mock.mock_calls[0][3]["X-Authorization"] == "Bearer tok"


async def test_reconfigure_flow_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    fake_tuya: type[FakeTuyaDevice],
    mock_local: SimpleNamespace,
    make_entry: Any,
) -> None:
    """Reconfigure validates the key, token and local connection."""
    entry: MockConfigEntry = make_entry()
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    flow_id = result["flow_id"]

    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: "bad"})
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {CONF_LOCAL_KEY: "invalid_local_key"}

    token_cases: list[tuple[list[tuple[str, dict[str, Any]]], str]] = [
        (
            [(SETTINGS_URL, {"json": {"errors": [{"code": "invalid-token"}]}})],
            "invalid_auth",
        ),
        ([(SETTINGS_URL, {"exc": aiohttp.ClientError("boom")})], "cannot_connect"),
        (
            [(SETTINGS_URL, {"json": {"errors": [{"code": "boom"}]}})],
            "cannot_load_settings",
        ),
        (
            [(SETTINGS_URL, {"json": {"result": 1, "data": {"other": True}}})],
            "cannot_load_settings",
        ),
    ]
    for registrations, expected in token_cases:
        aioclient_mock.clear_requests()
        for url, kwargs in registrations:
            aioclient_mock.post(url, **kwargs)
        result = await submit(
            hass, flow_id, {CONF_HOST: "10.0.0.9", CONF_ACCESS_TOKEN: "tok"}
        )
        assert result["step_id"] == "reconfigure"
        assert result["errors"] == {CONF_ACCESS_TOKEN: expected}

    mock_local.validate_local.side_effect = LocalAuthError("bad")
    result = await submit(hass, flow_id, {CONF_HOST: "10.0.0.9"})
    assert result["errors"] == {"base": "invalid_auth"}

    mock_local.validate_local.side_effect = LocalConnectionError("down")
    result = await submit(hass, flow_id, {CONF_HOST: "10.0.0.9"})
    assert result["errors"] == {"base": "cannot_connect"}

    # Empty host and version keep the current values.
    mock_local.validate_local.side_effect = None
    mock_local.validate_local.return_value = {"dps": {}}
    result = await submit(hass, flow_id, {CONF_HOST: "", CONF_PROTOCOL_VERSION: ""})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data[CONF_HOST] == TEST_HOST
    assert entry.data[CONF_PROTOCOL_VERSION] == 3.5
    assert entry.data[CONF_LOCAL_KEY] == TEST_LOCAL_KEY
    assert entry.data[CONF_PRODUCT_ID] == TEST_PRODUCT_ID


async def test_options_flow(
    hass: HomeAssistant,
    fake_tuya: type[FakeTuyaDevice],
    make_entry: Any,
) -> None:
    """The options flow updates the polling interval and reloads the entry."""
    entry: MockConfigEntry = make_entry()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval.total_seconds() == 15

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 30}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry.options[CONF_SCAN_INTERVAL] == 30
    assert entry.runtime_data.update_interval.total_seconds() == 30
    assert entry.state.name == "LOADED"
