"""Shared helpers for config flow tests."""

from types import SimpleNamespace
from typing import Any

from custom_components.demiand_air_fryer.const import (
    AUTH_SEND_CODE,
    AUTH_SEND_CODE_EMAIL,
    AUTH_VERIFY_CODE,
    AUTH_VERIFY_CODE_EMAIL,
    CONF_DEVICE,
    CONF_LOCAL_KEY,
    DEMIAND_BASE_URL,
    DEVICE_SETTINGS,
    DOMAIN,
    REMOTE_AIR_FRYER_LIST,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import load_json_object_fixture
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from .conftest import TEST_LOCAL_KEY

BASE = DEMIAND_BASE_URL
SEND_PHONE_URL = f"{BASE}{AUTH_SEND_CODE}"
VERIFY_PHONE_URL = f"{BASE}{AUTH_VERIFY_CODE}"
SEND_EMAIL_URL = f"{BASE}{AUTH_SEND_CODE_EMAIL}"
VERIFY_EMAIL_URL = f"{BASE}{AUTH_VERIFY_CODE_EMAIL}"
DEVICES_URL = f"{BASE}{REMOTE_AIR_FRYER_LIST}"
SETTINGS_URL = f"{BASE}{DEVICE_SETTINGS}"

PHONE = "+71234567890"
EMAIL = "user@example.com"

DEVICES_PAYLOAD: dict[str, Any] = {
    "result": 1,
    "data": {
        "items": [
            {
                "deviceId": "dev1",
                "name": "Kitchen Fryer",
                "uid": "u1",
                "productIds": ["pk1"],
                "countDrawers": 1,
            },
            {
                "deviceId": "dev2",
                "name": "Garage Fryer",
                "uid": "u2",
                "productIds": [],
                "countDrawers": 2,
            },
            {"deviceId": "", "name": "Catalog only", "uid": "u3"},
        ]
    },
}


def settings_data() -> dict[str, Any]:
    """Return the sanitized getDeviceSettings data block."""
    data: dict[str, Any] = load_json_object_fixture("settings.json")
    return data


def settings_payload() -> dict[str, Any]:
    """Return a wrapped getDeviceSettings response."""
    return {"result": 1, "data": settings_data()}


def mock_phone_send(
    aioclient_mock: AiohttpClientMocker,
    *,
    channel: str | None = "sms",
    attempts_left: int | None = 3,
) -> None:
    """Register a successful sendCode response."""
    data: dict[str, Any] = {"resend_in": 60}
    if channel is not None:
        data["channel"] = channel
    if attempts_left is not None:
        data["attempts_left"] = attempts_left
    aioclient_mock.post(SEND_PHONE_URL, json={"result": 1, "data": data})


def mock_phone_verify(aioclient_mock: AiohttpClientMocker) -> None:
    """Register a successful verifyCode response."""
    aioclient_mock.post(
        VERIFY_PHONE_URL,
        json={
            "result": 1,
            "data": {"access": "acc", "refresh": "ref", "access_expire_in": 100},
        },
    )


def mock_email_send(aioclient_mock: AiohttpClientMocker) -> None:
    """Register a successful sendCodeByEmail response."""
    aioclient_mock.post(SEND_EMAIL_URL, json={"result": 1, "data": {}})


def mock_email_verify(aioclient_mock: AiohttpClientMocker) -> None:
    """Register a successful verifyCodeByEmail response."""
    aioclient_mock.post(
        VERIFY_EMAIL_URL,
        json={"result": 1, "data": {"access": "acc", "refresh": "ref"}},
    )


def mock_devices(
    aioclient_mock: AiohttpClientMocker,
    payload: dict[str, Any] | None = None,
) -> None:
    """Register a getList response."""
    aioclient_mock.post(DEVICES_URL, json=payload or DEVICES_PAYLOAD)


def mock_settings(
    aioclient_mock: AiohttpClientMocker,
    payload: dict[str, Any] | None = None,
) -> None:
    """Register a getDeviceSettings response."""
    aioclient_mock.post(SETTINGS_URL, json=payload or settings_payload())


async def init_user_flow(hass: HomeAssistant) -> dict[str, Any]:
    """Start the user flow and check the first menu."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "user"
    assert result["menu_options"] == ["demiand", "manual"]
    return result


async def choose_menu(hass: HomeAssistant, flow_id: str, step: str) -> dict[str, Any]:
    """Pick an entry from the current menu."""
    return await hass.config_entries.flow.async_configure(
        flow_id, {"next_step_id": step}
    )


async def submit(
    hass: HomeAssistant, flow_id: str, user_input: dict[str, Any]
) -> dict[str, Any]:
    """Submit a flow form."""
    return await hass.config_entries.flow.async_configure(flow_id, user_input)


async def phone_login(
    hass: HomeAssistant,
    flow_id: str,
    *,
    code: str = "123456",
) -> dict[str, Any]:
    """Go through the phone login steps and return the select_device form."""
    result = await choose_menu(hass, flow_id, "demiand")
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "demiand"
    assert result["menu_options"] == ["phone", "email"]
    result = await choose_menu(hass, flow_id, "phone")
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "phone"
    result = await submit(hass, flow_id, {"phone": PHONE})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "phone_code"
    assert result["description_placeholders"] == {
        "channel": "SMS",
        "attempts_left": "3",
    }
    result = await submit(hass, flow_id, {"code": code})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "select_device"
    return result


async def email_login(hass: HomeAssistant, flow_id: str) -> dict[str, Any]:
    """Go through the email login steps and return the select_device form."""
    result = await choose_menu(hass, flow_id, "demiand")
    assert result["type"] is FlowResultType.MENU
    result = await choose_menu(hass, flow_id, "email")
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "email"
    result = await submit(hass, flow_id, {"email": EMAIL})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "email_code"
    assert result["description_placeholders"] == {
        "channel": "EMAIL",
        "attempts_left": "—",
    }
    result = await submit(hass, flow_id, {"code": "654321"})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "select_device"
    return result


async def go_to_host_form(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_local: SimpleNamespace,
    *,
    device_id: str = "dev1",
) -> tuple[str, dict[str, Any]]:
    """Run the full Demiand login flow until the manual host form."""
    mock_phone_send(aioclient_mock)
    mock_phone_verify(aioclient_mock)
    mock_devices(aioclient_mock)
    mock_settings(aioclient_mock)
    result = await init_user_flow(hass)
    flow_id: str = result["flow_id"]
    await phone_login(hass, flow_id)
    result = await submit(hass, flow_id, {CONF_DEVICE: device_id})
    assert result["step_id"] == "local_key"
    result = await submit(hass, flow_id, {CONF_LOCAL_KEY: TEST_LOCAL_KEY})
    assert result["step_id"] == "host"
    return flow_id, result
