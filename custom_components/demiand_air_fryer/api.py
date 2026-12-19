"""Client for the Demiand cloud API.

The cloud is only used while setting up or reconfiguring an entry: to log in,
list the air fryers bound to the account and download the device settings
(DP map, modes, ranges). Normal operation is fully local.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any
from uuid import uuid4

import aiohttp

from homeassistant.exceptions import HomeAssistantError

from .const import (
    AUTH_SEND_CODE,
    AUTH_SEND_CODE_EMAIL,
    AUTH_VERIFY_CODE,
    AUTH_VERIFY_CODE_EMAIL,
    DEMIAND_API_KEY,
    DEMIAND_API_VERSION,
    DEMIAND_APP_CONNECTION_TYPE,
    DEMIAND_APP_VERSION,
    DEMIAND_BASE_URL,
    DEMIAND_DEFAULT_LANGUAGE,
    DEMIAND_TIMEOUT,
    DEMIAND_USER_AGENT,
    DEVICE_SETTINGS,
    ERR_INVALID_TOKEN,
    ERR_TOKEN_EXPIRED,
    REMOTE_AIR_FRYER_LIST,
)


class DemiandError(HomeAssistantError):
    """Base error for the Demiand cloud API."""


class DemiandConnectionError(DemiandError):
    """Raised when the Demiand API cannot be reached."""


class DemiandApiError(DemiandError):
    """Raised when the Demiand API returns an error response."""

    def __init__(self, code: str, message: str | None = None) -> None:
        """Initialize the error with an API error code."""
        self.code = code
        super().__init__(message or f"Demiand API error: {code}")


class DemiandAuthError(DemiandApiError):
    """Raised when the Demiand session or token is rejected."""


@dataclass(frozen=True, slots=True)
class DemiandSession:
    """Tokens returned after a successful login."""

    access_token: str
    refresh_token: str | None = None
    expires_in: int | None = None


@dataclass(frozen=True, slots=True)
class CodeDelivery:
    """Details about a sent confirmation code."""

    channel: str | None = None
    resend_in: int | None = None
    attempts_left: int | None = None


@dataclass(frozen=True, slots=True)
class DemiandDevice:
    """An air fryer bound to the Demiand account."""

    device_id: str
    name: str
    uid: str | None = None
    product_ids: tuple[str, ...] = ()
    count_drawers: int | None = None
    has_wifi: bool | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)


def _first(mapping: Mapping[str, Any], *keys: str) -> Any:
    """Return the first present key from a mapping."""
    for key in keys:
        if key in mapping:
            return mapping[key]
    return None


def _as_int(value: Any) -> int | None:
    """Convert a value to int when possible."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    try:
        return int(str(value))
    except TypeError, ValueError:
        return None


def _error_code(payload: Any) -> str | None:
    """Extract the first error code from an API response body."""
    if not isinstance(payload, Mapping):
        return None
    errors = payload.get("errors")
    if not errors:
        return None
    if isinstance(errors, str):
        return errors
    if isinstance(errors, Mapping):
        errors = [errors]
    if isinstance(errors, list):
        for item in errors:
            if isinstance(item, str) and item:
                return item
            if isinstance(item, Mapping):
                code = _first(item, "code", "error", "key", "message")
                if code:
                    return str(code)
    return None


def _unwrap_data(payload: Any) -> Any:
    """Return the `data` part of a wrapped response when present."""
    if isinstance(payload, Mapping) and "data" in payload:
        return payload["data"]
    return payload


def extract_session(payload: Any) -> DemiandSession:
    """Build a session from a login response."""
    data = _unwrap_data(payload)
    if not isinstance(data, Mapping):
        raise DemiandApiError("invalid-response")
    access = _first(
        data,
        "access",
        "accessToken",
        "access_token",
        "token",
        "jwt",
    )
    if not access:
        raise DemiandApiError("invalid-response")
    refresh = _first(data, "refresh", "refreshToken", "refresh_token")
    expires = _as_int(
        _first(data, "access_expire_in", "expiresIn", "expires_in", "refresh_expire_in")
    )
    return DemiandSession(
        access_token=str(access),
        refresh_token=str(refresh) if refresh else None,
        expires_in=expires,
    )


def extract_delivery(payload: Any) -> CodeDelivery:
    """Build code delivery details from a send-code response."""
    data = _unwrap_data(payload)
    if not isinstance(data, Mapping):
        return CodeDelivery()
    channel = data.get("channel")
    return CodeDelivery(
        channel=str(channel) if channel else None,
        resend_in=_as_int(data.get("resend_in")),
        attempts_left=_as_int(data.get("attempts_left")),
    )


def extract_devices(payload: Any) -> list[DemiandDevice]:
    """Extract bound air fryers from a getList response.

    Only items with a non-empty `deviceId` are bound to the account; the rest
    of the list is the public model catalog.
    """
    data = _unwrap_data(payload)
    items: Any = None
    if isinstance(data, Mapping):
        items = _first(data, "items", "devices")
    elif isinstance(data, list):
        items = data
    if not isinstance(items, list):
        return []

    devices: list[DemiandDevice] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, Mapping):
            continue
        device_id = str(item.get("deviceId") or "").strip()
        if not device_id or device_id in seen:
            continue
        seen.add(device_id)
        product_ids = item.get("productIds")
        count_drawers = _as_int(item.get("countDrawers"))
        has_wifi = item.get("hasWifi")
        devices.append(
            DemiandDevice(
                device_id=device_id,
                name=str(item.get("name") or device_id),
                uid=str(item["uid"]) if item.get("uid") else None,
                product_ids=tuple(str(value) for value in product_ids)
                if isinstance(product_ids, list)
                else (),
                count_drawers=count_drawers,
                has_wifi=has_wifi if isinstance(has_wifi, bool) else None,
                raw=dict(item),
            )
        )
    return devices


class DemiandApiClient:
    """Async client for the Demiand mobile API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        *,
        access_token: str | None = None,
        base_url: str = DEMIAND_BASE_URL,
        language: str = DEMIAND_DEFAULT_LANGUAGE,
    ) -> None:
        """Initialize the client."""
        self._session = session
        self.access_token = access_token
        self.base_url = base_url.rstrip("/")
        self.language = language
        self._session_id = str(uuid4())

    def _headers(self) -> dict[str, str]:
        """Build request headers recovered from the mobile app."""
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": DEMIAND_USER_AGENT,
            "Accept-Language": self.language,
            "X-API-Key": DEMIAND_API_KEY,
            "app-connection-type": DEMIAND_APP_CONNECTION_TYPE,
            "app-session-id": self._session_id,
            "api_version": DEMIAND_API_VERSION,
            "app_version": DEMIAND_APP_VERSION,
        }
        if self.access_token:
            headers["X-Authorization"] = f"Bearer {self.access_token}"
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        payload: Mapping[str, Any] | None = None,
    ) -> Any:
        """Perform an API request and return the decoded JSON body."""
        url = f"{self.base_url}{path}"
        try:
            async with self._session.request(
                method,
                url,
                json=dict(payload) if payload is not None else None,
                headers=self._headers(),
                timeout=aiohttp.ClientTimeout(total=DEMIAND_TIMEOUT),
            ) as response:
                status = response.status
                try:
                    body = await response.json(content_type=None)
                except (aiohttp.ContentTypeError, ValueError) as err:
                    if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
                        raise DemiandAuthError(f"http-{status}") from err
                    if status >= HTTPStatus.BAD_REQUEST:
                        raise DemiandApiError(f"http-{status}") from err
                    raise DemiandApiError("invalid-response") from err
        except TimeoutError as err:
            raise DemiandConnectionError(
                "Timed out talking to the Demiand API"
            ) from err
        except aiohttp.ClientError as err:
            raise DemiandConnectionError("Cannot connect to the Demiand API") from err

        code = _error_code(body)
        if code is not None:
            if code in (ERR_INVALID_TOKEN, ERR_TOKEN_EXPIRED):
                raise DemiandAuthError(code)
            raise DemiandApiError(code)
        if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            raise DemiandAuthError(f"http-{status}")
        if status >= HTTPStatus.BAD_REQUEST:
            raise DemiandApiError(f"http-{status}")
        if isinstance(body, Mapping) and body.get("result") not in (None, 0, 1):
            raise DemiandApiError(f"result-{body['result']}")
        return body

    async def async_send_phone_code(self, phone: str) -> CodeDelivery:
        """Request an SMS confirmation code."""
        payload = await self._request("POST", AUTH_SEND_CODE, {"phone": phone})
        return extract_delivery(payload)

    async def async_verify_phone_code(self, phone: str, code: str) -> DemiandSession:
        """Confirm the phone number with the received code."""
        payload = await self._request(
            "POST", AUTH_VERIFY_CODE, {"phone": phone, "code": code}
        )
        session = extract_session(payload)
        self.access_token = session.access_token
        return session

    async def async_send_email_code(self, email: str) -> CodeDelivery:
        """Request an email confirmation code."""
        payload = await self._request("POST", AUTH_SEND_CODE_EMAIL, {"email": email})
        return extract_delivery(payload)

    async def async_verify_email_code(self, email: str, code: str) -> DemiandSession:
        """Confirm the email address with the received code."""
        payload = await self._request(
            "POST", AUTH_VERIFY_CODE_EMAIL, {"email": email, "code": code}
        )
        session = extract_session(payload)
        self.access_token = session.access_token
        return session

    async def async_get_devices(self) -> list[DemiandDevice]:
        """Return the air fryers bound to the account."""
        payload = await self._request("POST", REMOTE_AIR_FRYER_LIST, {})
        return extract_devices(payload)

    async def async_get_device_settings(self, device_id: str) -> dict[str, Any]:
        """Return the raw `data` block of getDeviceSettings for a device."""
        payload = await self._request("POST", DEVICE_SETTINGS, {"id": device_id})
        data = _unwrap_data(payload)
        if not isinstance(data, Mapping):
            raise DemiandApiError("invalid-response")
        return dict(data)
