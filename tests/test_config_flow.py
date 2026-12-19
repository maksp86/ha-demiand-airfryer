"""Tests for the Demiand account login part of the config flow."""

from types import SimpleNamespace
from typing import Any

import aiohttp
import pytest

from custom_components.demiand_air_fryer.const import (
    CONF_CODE,
    CONF_DEVICE,
    CONF_DEVICE_ID,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_PHONE,
    CONF_PORT,
    CONF_PRODUCT_ID,
    CONF_PROFILE,
    CONF_PROTOCOL_VERSION,
    DEFAULT_PORT,
    DEFAULT_PROTOCOL_VERSION,
    DOMAIN,
)
from custom_components.demiand_air_fryer.local import (
    DiscoveredDevice,
    LocalAuthError,
    LocalConnectionError,
)
from custom_components.demiand_air_fryer.profile import parse_settings
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from .conftest import TEST_LOCAL_KEY
from .flow_helpers import (
    DEVICES_URL,
    EMAIL,
    PHONE,
    SEND_EMAIL_URL,
    SEND_PHONE_URL,
    SETTINGS_URL,
    VERIFY_EMAIL_URL,
    VERIFY_PHONE_URL,
    choose_menu,
    email_login,
    go_to_host_form,
    init_user_flow,
    mock_devices,
    mock_email_send,
    mock_email_verify,
    mock_phone_send,
    mock_phone_verify,
    mock_settings,
    phone_login,
    settings_data,
    submit,
)


async def test_user_and_demiand_menus(hass: HomeAssistant) -> None:
    """The first steps are menus: login via Demiand or manual setup."""
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]

    result = await choose_menu(hass, flow_id, "demiand")
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "demiand"
    assert result["menu_options"] == ["phone", "email"]

    result = await choose_menu(hass, flow_id, "email")
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "email"


async def test_phone_flow_with_manual_host(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
) -> None:
    """Phone login, device choice, local key and manual address create an entry."""
    mock_phone_send(aioclient_mock)
    mock_phone_verify(aioclient_mock)
    mock_devices(aioclient_mock)
    mock_settings(aioclient_mock)

    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    result = await phone_login(hass, flow_id)
    assert result["description_placeholders"] == {"count": "2"}

    result = await submit(hass, flow_id, {CONF_DEVICE: "dev1"})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "local_key"
    assert result["description_placeholders"] == {
        "name": "Kitchen Fryer",
        "device_id": "dev1",
    }

    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: TEST_LOCAL_KEY})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "host"
    mock_local.find_device.assert_called_once_with("dev1", timeout=4.0)

    result = await submit(
        hass, flow_id, {CONF_HOST: "192.168.1.50", CONF_PROTOCOL_VERSION: "3.5"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Kitchen Fryer"
    data = result["data"]
    assert data[CONF_DEVICE_ID] == "dev1"
    assert data[CONF_LOCAL_KEY] == TEST_LOCAL_KEY
    assert data[CONF_HOST] == "192.168.1.50"
    assert data[CONF_PORT] == DEFAULT_PORT
    assert data[CONF_PROTOCOL_VERSION] == 3.5
    assert data[CONF_MODEL] == "Kitchen Fryer"
    assert data[CONF_PRODUCT_ID] is None
    assert data[CONF_PROFILE] == parse_settings(settings_data()).to_dict()

    mock_local.validate_local.assert_called_once_with(
        "dev1", "192.168.1.50", TEST_LOCAL_KEY, 3.5, port=DEFAULT_PORT
    )

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].unique_id == "dev1"

    calls = aioclient_mock.mock_calls
    assert [str(call[1]) for call in calls] == [
        SEND_PHONE_URL,
        VERIFY_PHONE_URL,
        DEVICES_URL,
        SETTINGS_URL,
    ]
    assert calls[0][2] == {"phone": PHONE}
    assert calls[1][2] == {"phone": PHONE, "code": "123456"}
    assert calls[2][3]["X-Authorization"] == "Bearer acc"
    assert calls[3][2] == {"id": "dev1"}


async def test_email_flow_with_auto_discovery(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
) -> None:
    """Email login and LAN auto-discovery skip the manual address step."""
    mock_email_send(aioclient_mock)
    mock_email_verify(aioclient_mock)
    mock_devices(aioclient_mock)
    mock_settings(aioclient_mock)
    mock_local.find_device.return_value = DiscoveredDevice(
        device_id="dev1", host="192.168.1.77", product_key="pk", version=3.5
    )

    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await email_login(hass, flow_id)
    result = await submit(hass, flow_id, {CONF_DEVICE: "dev2"})
    assert result["step_id"] == "local_key"
    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: TEST_LOCAL_KEY})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Garage Fryer"
    assert result["data"][CONF_HOST] == "192.168.1.77"
    assert result["data"][CONF_PROTOCOL_VERSION] == 3.5

    mock_local.validate_local.assert_called_once_with(
        "dev2", "192.168.1.77", TEST_LOCAL_KEY, 3.5, port=DEFAULT_PORT
    )
    calls = aioclient_mock.mock_calls
    assert calls[0][2] == {"email": EMAIL}
    assert calls[1][2] == {"email": EMAIL, "code": "654321"}


async def test_auto_discovery_defaults_protocol_version(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
) -> None:
    """A discovered device without version uses the default protocol version."""
    mock_phone_send(aioclient_mock)
    mock_phone_verify(aioclient_mock)
    mock_devices(aioclient_mock)
    mock_settings(aioclient_mock)
    mock_local.find_device.return_value = DiscoveredDevice(
        device_id="dev1", host="10.0.0.9", version=None
    )

    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await phone_login(hass, flow_id)
    await submit(hass, flow_id, {CONF_DEVICE: "dev1"})
    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: TEST_LOCAL_KEY})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PROTOCOL_VERSION] == DEFAULT_PROTOCOL_VERSION
    mock_local.validate_local.assert_called_once_with(
        "dev1", "10.0.0.9", TEST_LOCAL_KEY, DEFAULT_PROTOCOL_VERSION, port=DEFAULT_PORT
    )


async def test_auto_discovery_invalid_auth_bounces_to_local_key(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
) -> None:
    """A rejected local key after auto-discovery asks for the key again."""
    mock_phone_send(aioclient_mock)
    mock_phone_verify(aioclient_mock)
    mock_devices(aioclient_mock)
    mock_settings(aioclient_mock)
    mock_local.find_device.return_value = DiscoveredDevice(
        device_id="dev1", host="192.168.1.77", version=3.5
    )
    mock_local.validate_local.side_effect = [
        LocalAuthError("bad key"),
        {"dps": {"1": True}},
    ]

    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await phone_login(hass, flow_id)
    await submit(hass, flow_id, {CONF_DEVICE: "dev1"})
    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: "wrongkey12345678"})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "local_key"
    assert result["errors"] == {"base": "invalid_auth"}

    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: TEST_LOCAL_KEY})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_local.find_device.call_count == 2
    assert mock_local.validate_local.call_count == 2


async def test_auto_discovery_cannot_connect_shows_host_form(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
) -> None:
    """A failed auto-connect falls back to the manual address form."""
    mock_phone_send(aioclient_mock)
    mock_phone_verify(aioclient_mock)
    mock_devices(aioclient_mock)
    mock_settings(aioclient_mock)
    mock_local.find_device.return_value = DiscoveredDevice(
        device_id="dev1", host="192.168.1.77", version=3.5
    )
    mock_local.validate_local.side_effect = [
        LocalConnectionError("no route"),
        {"dps": {"1": True}},
    ]

    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await phone_login(hass, flow_id)
    await submit(hass, flow_id, {CONF_DEVICE: "dev1"})
    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: TEST_LOCAL_KEY})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "host"
    assert result["errors"] == {"base": "cannot_connect"}

    result = await submit(
        hass, flow_id, {CONF_HOST: "192.168.1.88", CONF_PROTOCOL_VERSION: "3.4"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "192.168.1.88"
    assert result["data"][CONF_PROTOCOL_VERSION] == 3.4


async def test_host_form_validation_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
) -> None:
    """The manual address form validates input and connection errors."""
    flow_id, result = await go_to_host_form(hass, aioclient_mock, mock_local)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    result = await submit(hass, flow_id, {CONF_HOST: "  "})
    assert result["errors"] == {CONF_HOST: "invalid_host"}

    result = await submit(
        hass, flow_id, {CONF_HOST: "192.168.1.50", CONF_PROTOCOL_VERSION: "9.9"}
    )
    assert result["errors"] == {CONF_PROTOCOL_VERSION: "invalid_version"}

    mock_local.validate_local.side_effect = LocalAuthError("bad")
    result = await submit(
        hass, flow_id, {CONF_HOST: "192.168.1.50", CONF_PROTOCOL_VERSION: "3.5"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    mock_local.validate_local.side_effect = LocalConnectionError("down")
    result = await submit(
        hass, flow_id, {CONF_HOST: "192.168.1.50", CONF_PROTOCOL_VERSION: "3.5"}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    mock_local.validate_local.side_effect = None
    mock_local.validate_local.return_value = {"dps": {}}
    result = await submit(
        hass, flow_id, {CONF_HOST: "192.168.1.50", CONF_PROTOCOL_VERSION: "3.5"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_host_form_default_protocol_version(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
) -> None:
    """The host form defaults to protocol version 3.3."""
    flow_id, _ = await go_to_host_form(hass, aioclient_mock, mock_local)
    result = await submit(hass, flow_id, {CONF_HOST: "192.168.1.50"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PROTOCOL_VERSION] == 3.3
    mock_local.validate_local.assert_called_once_with(
        "dev1", "192.168.1.50", TEST_LOCAL_KEY, 3.3, port=DEFAULT_PORT
    )


async def test_duplicate_entry_aborts_on_create(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
    make_entry: Any,
) -> None:
    """A device configured while the flow is open is not added twice."""
    flow_id, _ = await go_to_host_form(hass, aioclient_mock, mock_local)
    make_entry(unique_id="dev1", data={CONF_DEVICE_ID: "dev1"})

    result = await submit(
        hass, flow_id, {CONF_HOST: "192.168.1.50", CONF_PROTOCOL_VERSION: "3.5"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_phone_send_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Send-code errors are mapped to form errors."""
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "demiand")
    result = await choose_menu(hass, flow_id, "phone")
    assert result["step_id"] == "phone"

    result = await submit(hass, flow_id, {CONF_PHONE: "   "})
    assert result["errors"] == {CONF_PHONE: "invalid_phone"}
    assert aioclient_mock.call_count == 0

    cases: list[tuple[dict[str, Any], str]] = [
        (
            {"json": {"result": -1, "errors": [{"code": "wrong-phone"}]}},
            "invalid_phone",
        ),
        (
            {"json": {"result": -1, "errors": [{"code": "codes-limit-exceeded"}]}},
            "rate_limited",
        ),
        (
            {"json": {"result": -1, "errors": [{"code": "code-send-failed"}]}},
            "cannot_send_code",
        ),
        ({"json": {"result": -1, "errors": [{"code": "send-error"}]}}, "unknown"),
        ({"exc": aiohttp.ClientError("boom")}, "cannot_connect"),
        ({"exc": TimeoutError()}, "cannot_connect"),
    ]
    for mock_kwargs, expected in cases:
        aioclient_mock.clear_requests()
        aioclient_mock.post(SEND_PHONE_URL, **mock_kwargs)
        result = await submit(hass, flow_id, {CONF_PHONE: PHONE})
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "phone"
        assert result["errors"] == {"base": expected}

    aioclient_mock.clear_requests()
    mock_phone_send(aioclient_mock)
    result = await submit(hass, flow_id, {CONF_PHONE: PHONE})
    assert result["step_id"] == "phone_code"


async def test_phone_code_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Verify-code errors are mapped to form errors."""
    mock_phone_send(aioclient_mock)
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "demiand")
    await choose_menu(hass, flow_id, "phone")
    result = await submit(hass, flow_id, {CONF_PHONE: PHONE})
    assert result["step_id"] == "phone_code"

    result = await submit(hass, flow_id, {CONF_CODE: "  "})
    assert result["errors"] == {CONF_CODE: "invalid_code"}

    cases: list[tuple[dict[str, Any], str]] = [
        ({"json": {"result": -1, "errors": [{"code": "wrong-code"}]}}, "invalid_code"),
        (
            {"json": {"result": -1, "errors": [{"code": "code-expired"}]}},
            "code_expired",
        ),
        (
            {"json": {"result": -1, "errors": [{"code": "attempts-exceeded"}]}},
            "attempts_exceeded",
        ),
        ({"json": {"result": -1, "errors": [{"code": "verify-error"}]}}, "unknown"),
        ({"json": {"errors": [{"code": "invalid-token"}]}}, "invalid_auth"),
        ({"exc": aiohttp.ClientError("boom")}, "cannot_connect"),
    ]
    for mock_kwargs, expected in cases:
        aioclient_mock.clear_requests()
        aioclient_mock.post(VERIFY_PHONE_URL, **mock_kwargs)
        result = await submit(hass, flow_id, {CONF_CODE: "123456"})
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "phone_code"
        assert result["errors"] == {"base": expected}

    aioclient_mock.clear_requests()
    mock_phone_verify(aioclient_mock)
    mock_devices(aioclient_mock)
    result = await submit(hass, flow_id, {CONF_CODE: "123456"})
    assert result["step_id"] == "select_device"


async def test_phone_code_placeholders_without_attempts(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Missing channel and attempts show safe placeholders."""
    mock_phone_send(aioclient_mock, channel=None, attempts_left=None)
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "demiand")
    await choose_menu(hass, flow_id, "phone")
    result = await submit(hass, flow_id, {CONF_PHONE: PHONE})
    assert result["description_placeholders"] == {
        "channel": "SMS",
        "attempts_left": "—",
    }


async def test_email_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Email send and verify errors are mapped to form errors."""
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "demiand")
    result = await choose_menu(hass, flow_id, "email")
    assert result["step_id"] == "email"

    result = await submit(hass, flow_id, {"email": "  "})
    assert result["errors"] == {"email": "invalid_email"}

    send_cases: list[tuple[dict[str, Any], str]] = [
        ({"json": {"errors": [{"code": "empty-email"}]}}, "invalid_email"),
        ({"json": {"errors": [{"code": "wrong-email"}]}}, "invalid_email"),
        ({"json": {"errors": [{"code": "codes-limit-exceeded"}]}}, "rate_limited"),
        ({"json": {"errors": [{"code": "code-send-failed"}]}}, "cannot_send_code"),
        ({"json": {"errors": [{"code": "send-error"}]}}, "unknown"),
        ({"exc": aiohttp.ClientError("boom")}, "cannot_connect"),
    ]
    for mock_kwargs, expected in send_cases:
        aioclient_mock.clear_requests()
        aioclient_mock.post(SEND_EMAIL_URL, **mock_kwargs)
        result = await submit(hass, flow_id, {"email": EMAIL})
        assert result["step_id"] == "email"
        assert result["errors"] == {"base": expected}

    aioclient_mock.clear_requests()
    mock_email_send(aioclient_mock)
    result = await submit(hass, flow_id, {"email": EMAIL})
    assert result["step_id"] == "email_code"

    result = await submit(hass, flow_id, {CONF_CODE: ""})
    assert result["errors"] == {CONF_CODE: "invalid_code"}

    verify_cases: list[tuple[dict[str, Any], str]] = [
        ({"json": {"errors": [{"code": "wrong-code"}]}}, "invalid_code"),
        ({"json": {"errors": [{"code": "verify-error"}]}}, "unknown"),
        ({"json": {"errors": [{"code": "invalid-token"}]}}, "invalid_auth"),
        ({"exc": aiohttp.ClientError("boom")}, "cannot_connect"),
    ]
    for mock_kwargs, expected in verify_cases:
        aioclient_mock.clear_requests()
        aioclient_mock.post(VERIFY_EMAIL_URL, **mock_kwargs)
        result = await submit(hass, flow_id, {CONF_CODE: "654321"})
        assert result["step_id"] == "email_code"
        assert result["errors"] == {"base": expected}

    aioclient_mock.clear_requests()
    mock_email_verify(aioclient_mock)
    mock_devices(aioclient_mock)
    result = await submit(hass, flow_id, {CONF_CODE: "654321"})
    assert result["step_id"] == "select_device"


async def test_select_device_no_bound_devices(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An account without bound fryers aborts with no_devices."""
    mock_phone_send(aioclient_mock)
    mock_phone_verify(aioclient_mock)
    mock_devices(
        aioclient_mock,
        {"result": 1, "data": {"items": [{"deviceId": "", "name": "Catalog"}]}},
    )
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "demiand")
    await choose_menu(hass, flow_id, "phone")
    await submit(hass, flow_id, {CONF_PHONE: PHONE})
    result = await submit(hass, flow_id, {CONF_CODE: "123456"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_devices"


async def test_select_device_all_already_configured(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    make_entry: Any,
) -> None:
    """When every bound fryer is configured the flow aborts."""
    make_entry(unique_id="dev1", data={CONF_DEVICE_ID: "dev1"})
    make_entry(unique_id="dev2", data={CONF_DEVICE_ID: "dev2"})
    mock_phone_send(aioclient_mock)
    mock_phone_verify(aioclient_mock)
    mock_devices(aioclient_mock)
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "demiand")
    await choose_menu(hass, flow_id, "phone")
    await submit(hass, flow_id, {CONF_PHONE: PHONE})
    result = await submit(hass, flow_id, {CONF_CODE: "123456"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("devices_mock", "reason"),
    [
        ({"exc": aiohttp.ClientError("boom")}, "cannot_connect"),
        ({"json": {"errors": [{"code": "invalid-token"}]}}, "invalid_auth"),
        ({"json": {"errors": [{"code": "boom"}]}}, "unknown"),
    ],
)
async def test_select_device_list_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    devices_mock: dict[str, Any],
    reason: str,
) -> None:
    """Errors while loading the device list abort the flow."""
    mock_phone_send(aioclient_mock)
    mock_phone_verify(aioclient_mock)
    aioclient_mock.post(DEVICES_URL, **devices_mock)
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await choose_menu(hass, flow_id, "demiand")
    await choose_menu(hass, flow_id, "phone")
    await submit(hass, flow_id, {CONF_PHONE: PHONE})
    result = await submit(hass, flow_id, {CONF_CODE: "123456"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


async def test_select_device_settings_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Errors while loading device settings are shown on the form."""
    mock_phone_send(aioclient_mock)
    mock_phone_verify(aioclient_mock)
    mock_devices(aioclient_mock)
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await phone_login(hass, flow_id)

    cases: list[tuple[dict[str, Any], str]] = [
        ({"json": {"errors": [{"code": "unknown-device"}]}}, "cannot_load_settings"),
        ({"exc": aiohttp.ClientError("boom")}, "cannot_connect"),
        ({"json": {"result": 1, "data": {"other": True}}}, "cannot_load_settings"),
    ]
    for mock_kwargs, expected in cases:
        aioclient_mock.clear_requests()
        aioclient_mock.post(SETTINGS_URL, **mock_kwargs)
        result = await submit(hass, flow_id, {CONF_DEVICE: "dev1"})
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "select_device"
        assert result["errors"] == {"base": expected}

    aioclient_mock.clear_requests()
    mock_settings(aioclient_mock)
    result = await submit(hass, flow_id, {CONF_DEVICE: "dev1"})
    assert result["step_id"] == "local_key"


async def test_local_key_validation(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
) -> None:
    """The local key must be exactly 16 characters long."""
    mock_phone_send(aioclient_mock)
    mock_phone_verify(aioclient_mock)
    mock_devices(aioclient_mock)
    mock_settings(aioclient_mock)
    result = await init_user_flow(hass)
    flow_id = result["flow_id"]
    await phone_login(hass, flow_id)
    await submit(hass, flow_id, {CONF_DEVICE: "dev1"})

    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: "too-short"})
    assert result["step_id"] == "local_key"
    assert result["errors"] == {CONF_LOCAL_KEY: "invalid_local_key"}

    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: TEST_LOCAL_KEY})
    assert result["step_id"] == "host"
