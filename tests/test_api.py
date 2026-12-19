"""Tests for the Demiand cloud API client."""

from typing import Any

import aiohttp
import pytest

from custom_components.demiand_air_fryer.api import (
    CodeDelivery,
    DemiandApiClient,
    DemiandApiError,
    DemiandAuthError,
    DemiandConnectionError,
    DemiandSession,
    extract_delivery,
    extract_devices,
    extract_session,
)
from custom_components.demiand_air_fryer.const import (
    AUTH_SEND_CODE,
    AUTH_SEND_CODE_EMAIL,
    AUTH_VERIFY_CODE,
    AUTH_VERIFY_CODE_EMAIL,
    DEMIAND_API_KEY,
    DEMIAND_BASE_URL,
    DEVICE_SETTINGS,
    REMOTE_AIR_FRYER_LIST,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

BASE = DEMIAND_BASE_URL


def test_extract_session_variants() -> None:
    """Session extraction supports live field names and aliases."""
    session = extract_session(
        {
            "result": 1,
            "data": {"access": "a", "refresh": "r", "access_expire_in": 604800},
            "errors": [],
        }
    )
    assert session == DemiandSession(
        access_token="a", refresh_token="r", expires_in=604800
    )

    alias = extract_session(
        {"data": {"accessToken": "b", "refreshToken": "s", "expiresIn": "3600"}}
    )
    assert alias == DemiandSession(access_token="b", refresh_token="s", expires_in=3600)

    bare = extract_session({"token": "c"})
    assert bare == DemiandSession(access_token="c")

    with pytest.raises(DemiandApiError) as err:
        extract_session({"data": {"refresh": "only"}})
    assert err.value.code == "invalid-response"

    with pytest.raises(DemiandApiError):
        extract_session({"data": ["not", "a", "mapping"]})


def test_extract_delivery() -> None:
    """Code delivery details are parsed from send-code responses."""
    delivery = extract_delivery(
        {
            "result": 1,
            "data": {"channel": "sms", "resend_in": "30", "attempts_left": 3},
        }
    )
    assert delivery == CodeDelivery(channel="sms", resend_in=30, attempts_left=3)

    assert extract_delivery({"data": {}}) == CodeDelivery()
    assert extract_delivery({"data": []}) == CodeDelivery()
    assert extract_delivery({"data": {"channel": None}}) == CodeDelivery()


def test_extract_devices() -> None:
    """Only bound devices are returned, deduplicated and normalized."""
    payload = {
        "result": 1,
        "data": {
            "items": [
                {
                    "deviceId": " dev1 ",
                    "name": "Kitchen Fryer",
                    "uid": "u1",
                    "productIds": ["p1", "p2"],
                    "countDrawers": "2",
                    "hasWifi": True,
                },
                {"deviceId": "", "name": "Catalog only", "uid": "u2"},
                {"deviceId": "dev1", "name": "Duplicate"},
                {"deviceId": "dev2"},
                {"deviceId": "dev3", "productIds": "bad", "hasWifi": "yes"},
                {"deviceId": "dev4", "countDrawers": "bad"},
                "junk",
            ]
        },
    }
    devices = extract_devices(payload)
    assert [device.device_id for device in devices] == ["dev1", "dev2", "dev3", "dev4"]
    first = devices[0]
    assert first.name == "Kitchen Fryer"
    assert first.uid == "u1"
    assert first.product_ids == ("p1", "p2")
    assert first.count_drawers == 2
    assert first.has_wifi is True
    assert first.raw["deviceId"] == " dev1 "
    assert devices[1].name == "dev2"
    assert devices[1].uid is None
    assert devices[1].count_drawers is None
    assert devices[2].product_ids == ()
    assert devices[2].has_wifi is None
    assert devices[3].count_drawers is None

    assert extract_devices([{"deviceId": "x", "name": "X"}])[0].device_id == "x"
    assert extract_devices({"devices": [{"deviceId": "y"}]})[0].device_id == "y"
    assert extract_devices({"data": {"items": "bad"}}) == []
    assert extract_devices("nope") == []


async def test_send_phone_code(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Requesting an SMS code sends the phone number and parses the reply."""
    aioclient_mock.post(
        f"{BASE}{AUTH_SEND_CODE}",
        json={
            "result": 1,
            "data": {"channel": "sms", "resend_in": 60, "attempts_left": 3},
        },
    )
    client = DemiandApiClient(async_get_clientsession(hass))
    delivery = await client.async_send_phone_code("+71234567890")

    assert delivery == CodeDelivery(channel="sms", resend_in=60, attempts_left=3)
    method, url, data, headers = aioclient_mock.mock_calls[0]
    assert method == "POST"
    assert str(url) == f"{BASE}{AUTH_SEND_CODE}"
    assert data == {"phone": "+71234567890"}
    assert headers["X-API-Key"] == DEMIAND_API_KEY
    assert "X-Authorization" not in headers
    assert headers["Accept"] == "application/json"


async def test_verify_phone_code(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Phone verification stores the session token on the client."""
    aioclient_mock.post(
        f"{BASE}{AUTH_VERIFY_CODE}",
        json={
            "result": 1,
            "data": {
                "access": "access-1",
                "refresh": "refresh-1",
                "access_expire_in": 10,
            },
        },
    )
    aioclient_mock.post(
        f"{BASE}{REMOTE_AIR_FRYER_LIST}",
        json={"result": 1, "data": {"items": []}},
    )
    client = DemiandApiClient(async_get_clientsession(hass))
    session = await client.async_verify_phone_code("+71234567890", "123456")

    assert session == DemiandSession("access-1", "refresh-1", 10)
    assert client.access_token == "access-1"
    _, _, data, headers = aioclient_mock.mock_calls[0]
    assert data == {"phone": "+71234567890", "code": "123456"}
    assert "X-Authorization" not in headers

    await client.async_get_devices()
    headers = aioclient_mock.mock_calls[1][3]
    assert headers["X-Authorization"] == "Bearer access-1"


async def test_email_code_flow(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Email send and verify use the email endpoints."""
    aioclient_mock.post(f"{BASE}{AUTH_SEND_CODE_EMAIL}", json={"result": 1, "data": {}})
    aioclient_mock.post(
        f"{BASE}{AUTH_VERIFY_CODE_EMAIL}",
        json={"result": 1, "data": {"access": "acc", "refresh": "ref"}},
    )
    client = DemiandApiClient(async_get_clientsession(hass))
    delivery = await client.async_send_email_code("user@example.com")
    assert delivery == CodeDelivery()
    session = await client.async_verify_email_code("user@example.com", "654321")
    assert session == DemiandSession("acc", "ref", None)
    assert aioclient_mock.mock_calls[0][2] == {"email": "user@example.com"}
    assert aioclient_mock.mock_calls[1][2] == {
        "email": "user@example.com",
        "code": "654321",
    }


async def test_get_devices_and_settings(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Device list and settings endpoints return parsed data."""
    aioclient_mock.post(
        f"{BASE}{REMOTE_AIR_FRYER_LIST}",
        json={
            "result": 1,
            "data": {
                "items": [
                    {"deviceId": "dev1", "name": "Fryer", "uid": "u", "productIds": []},
                    {"deviceId": "", "name": "Catalog"},
                ]
            },
        },
    )
    aioclient_mock.post(
        f"{BASE}{DEVICE_SETTINGS}",
        json={"result": 1, "data": {"mainDrawer": {"switchIds": [1]}}},
    )
    client = DemiandApiClient(async_get_clientsession(hass), access_token="tok")
    devices = await client.async_get_devices()
    assert [device.device_id for device in devices] == ["dev1"]
    settings = await client.async_get_device_settings("dev1")
    assert settings == {"mainDrawer": {"switchIds": [1]}}
    assert aioclient_mock.mock_calls[1][2] == {"id": "dev1"}
    assert aioclient_mock.mock_calls[1][3]["X-Authorization"] == "Bearer tok"


async def test_device_settings_invalid_payload(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A non-object data block is reported as an API error."""
    aioclient_mock.post(f"{BASE}{DEVICE_SETTINGS}", json={"result": 1, "data": []})
    client = DemiandApiClient(async_get_clientsession(hass))
    with pytest.raises(DemiandApiError) as err:
        await client.async_get_device_settings("dev1")
    assert err.value.code == "invalid-response"


@pytest.mark.parametrize(
    ("body", "exc_type", "code"),
    [
        (
            {"result": -1, "errors": [{"code": "wrong-code"}]},
            DemiandApiError,
            "wrong-code",
        ),
        ({"errors": ["code-expired"]}, DemiandApiError, "code-expired"),
        (
            {"errors": {"code": "attempts-exceeded"}},
            DemiandApiError,
            "attempts-exceeded",
        ),
        (
            {"errors": [{"error": "codes-limit-exceeded"}]},
            DemiandApiError,
            "codes-limit-exceeded",
        ),
        ({"errors": [{"key": "empty-phone"}]}, DemiandApiError, "empty-phone"),
        (
            {"errors": [{"message": "code-send-failed"}]},
            DemiandApiError,
            "code-send-failed",
        ),
        ({"errors": [{"code": "invalid-token"}]}, DemiandAuthError, "invalid-token"),
        ({"errors": [{"code": "token-expired"}]}, DemiandAuthError, "token-expired"),
        ({"result": -5}, DemiandApiError, "result--5"),
    ],
)
async def test_api_error_mapping(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    body: dict[str, Any],
    exc_type: type[DemiandApiError],
    code: str,
) -> None:
    """API error payloads are mapped to typed exceptions."""
    aioclient_mock.post(f"{BASE}{AUTH_VERIFY_CODE}", json=body)
    client = DemiandApiClient(async_get_clientsession(hass))
    with pytest.raises(exc_type) as err:
        await client.async_verify_phone_code("+70000000000", "1")
    assert err.value.code == code


async def test_api_http_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """HTTP status codes and non-JSON responses are handled."""
    aioclient_mock.post(f"{BASE}{AUTH_SEND_CODE}", status=500, json={"errors": []})
    aioclient_mock.post(f"{BASE}{AUTH_SEND_CODE_EMAIL}", status=401, text="denied")
    aioclient_mock.post(f"{BASE}{AUTH_VERIFY_CODE}", status=403, json={"errors": []})
    aioclient_mock.post(f"{BASE}{AUTH_VERIFY_CODE_EMAIL}", status=200, text="<html>")
    client = DemiandApiClient(async_get_clientsession(hass))

    with pytest.raises(DemiandApiError) as err:
        await client.async_send_phone_code("+70000000000")
    assert err.value.code == "http-500"

    with pytest.raises(DemiandAuthError) as err:
        await client.async_send_email_code("a@b.c")
    assert err.value.code == "http-401"

    with pytest.raises(DemiandAuthError) as err:
        await client.async_verify_phone_code("+70000000000", "1")
    assert err.value.code == "http-403"

    with pytest.raises(DemiandApiError) as err:
        await client.async_verify_email_code("a@b.c", "1")
    assert err.value.code == "invalid-response"


async def test_api_unusual_error_payloads(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Non-mapping bodies and string error payloads are handled."""
    aioclient_mock.post(f"{BASE}{AUTH_SEND_CODE}", json=["not", "a", "mapping"])
    aioclient_mock.post(f"{BASE}{AUTH_SEND_CODE_EMAIL}", json={"errors": "some-error"})
    aioclient_mock.post(f"{BASE}{AUTH_VERIFY_CODE}", json={"errors": {"foo": "bar"}})
    aioclient_mock.post(f"{BASE}{AUTH_VERIFY_CODE_EMAIL}", status=403, text="denied")
    client = DemiandApiClient(async_get_clientsession(hass))

    assert await client.async_send_phone_code("+70000000000") == CodeDelivery()

    with pytest.raises(DemiandApiError) as err:
        await client.async_send_email_code("a@b.c")
    assert err.value.code == "some-error"

    with pytest.raises(DemiandApiError) as err:
        await client.async_verify_phone_code("+70000000000", "1")
    assert err.value.code == "invalid-response"

    with pytest.raises(DemiandAuthError) as err:
        await client.async_verify_email_code("a@b.c", "1")
    assert err.value.code == "http-403"


async def test_api_connection_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Network failures and timeouts raise DemiandConnectionError."""
    aioclient_mock.post(f"{BASE}{AUTH_SEND_CODE}", exc=aiohttp.ClientError("boom"))
    aioclient_mock.post(f"{BASE}{AUTH_SEND_CODE_EMAIL}", exc=TimeoutError())
    client = DemiandApiClient(async_get_clientsession(hass))

    with pytest.raises(DemiandConnectionError):
        await client.async_send_phone_code("+70000000000")
    with pytest.raises(DemiandConnectionError):
        await client.async_send_email_code("a@b.c")


async def test_api_empty_response_body(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An empty 200 response is treated as an empty object."""
    aioclient_mock.post(f"{BASE}{AUTH_SEND_CODE_EMAIL}", status=204, text="")
    client = DemiandApiClient(async_get_clientsession(hass))
    with pytest.raises(DemiandApiError) as err:
        await client.async_send_email_code("a@b.c")
    assert err.value.code == "invalid-response"
