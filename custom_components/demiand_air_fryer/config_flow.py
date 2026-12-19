"""Config flow for the Demiand Air Fryer integration."""

from collections.abc import Mapping
from functools import partial
from typing import Any, override

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    CodeDelivery,
    DemiandApiClient,
    DemiandApiError,
    DemiandAuthError,
    DemiandConnectionError,
    DemiandDevice,
    DemiandError,
    DemiandSession,
)
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_CODE,
    CONF_DEVICE,
    CONF_DEVICE_ID,
    CONF_EMAIL,
    CONF_HOST,
    CONF_LOCAL_KEY,
    CONF_MODEL,
    CONF_NAME,
    CONF_PHONE,
    CONF_PORT,
    CONF_PRODUCT_ID,
    CONF_PROFILE,
    CONF_PROTOCOL_VERSION,
    CONF_SCAN_INTERVAL,
    DEFAULT_DISCOVERY_TIMEOUT,
    DEFAULT_PORT,
    DEFAULT_PROTOCOL_VERSION,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    ERR_ATTEMPTS_EXCEEDED,
    ERR_CODE_EXPIRED,
    ERR_CODE_SEND_FAILED,
    ERR_CODES_LIMIT_EXCEEDED,
    ERR_EMPTY_EMAIL,
    ERR_EMPTY_PHONE,
    ERR_WRONG_CODE,
    ERR_WRONG_EMAIL,
    ERR_WRONG_PHONE,
    LOCAL_KEY_LENGTH,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    NAME,
    SUPPORTED_PROTOCOL_VERSIONS,
)
from .local import (
    DiscoveredDevice,
    LocalAuthError,
    LocalConnectionError,
    discover_devices,
    find_device,
    parse_protocol_version,
    validate_local,
)
from .profile import DeviceProfile, ProfileError, default_profile, parse_settings

_SEND_CODE_ERRORS: dict[str, str] = {
    ERR_EMPTY_PHONE: "invalid_phone",
    ERR_WRONG_PHONE: "invalid_phone",
    ERR_EMPTY_EMAIL: "invalid_email",
    ERR_WRONG_EMAIL: "invalid_email",
    ERR_CODES_LIMIT_EXCEEDED: "rate_limited",
    ERR_CODE_SEND_FAILED: "cannot_send_code",
}
_VERIFY_CODE_ERRORS: dict[str, str] = {
    ERR_WRONG_CODE: "invalid_code",
    ERR_CODE_EXPIRED: "code_expired",
    ERR_ATTEMPTS_EXCEEDED: "attempts_exceeded",
}


def _send_code_error(code: str) -> str:
    """Map a send-code API error code to a form error."""
    return _SEND_CODE_ERRORS.get(code, "unknown")


def _verify_code_error(code: str) -> str:
    """Map a verify-code API error code to a form error."""
    return _VERIFY_CODE_ERRORS.get(code, "unknown")


def _version_options() -> list[str]:
    """Return protocol version selector options."""
    return [str(version) for version in SUPPORTED_PROTOCOL_VERSIONS]


def _version_selector() -> SelectSelector:
    """Build a protocol version selector."""
    return SelectSelector(
        SelectSelectorConfig(
            options=_version_options(),
            mode=SelectSelectorMode.DROPDOWN,
            custom_value=True,
        )
    )


def _secret_selector() -> TextSelector:
    """Build a masked text selector for secrets."""
    return TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class DemiandAirFryerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow for Demiand air fryers."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the flow state."""
        self._api: DemiandApiClient | None = None
        self._session: DemiandSession | None = None
        self._phone: str | None = None
        self._email: str | None = None
        self._delivery: CodeDelivery | None = None
        self._devices: list[DemiandDevice] = []
        self._device: DemiandDevice | None = None
        self._device_id: str | None = None
        self._local_key: str | None = None
        self._host: str | None = None
        self._version: float | None = None
        self._product_id: str | None = None
        self._profile: DeviceProfile | None = None
        self._model: str | None = None
        self._name: str | None = None
        self._discovered: dict[str, DiscoveredDevice] = {}
        self._scan_done = False
        self._pending_error: str | None = None

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> DemiandAirFryerOptionsFlow:
        """Return the options flow."""
        return DemiandAirFryerOptionsFlow()

    @property
    def _client(self) -> DemiandApiClient:
        """Return the Demiand API client for this flow."""
        if self._api is None:
            self._api = DemiandApiClient(async_get_clientsession(self.hass))
        return self._api

    async def _async_find_device(self) -> DiscoveredDevice | None:
        """Try to find the selected device on the local network."""
        assert self._device_id is not None
        return await self.hass.async_add_executor_job(
            partial(find_device, self._device_id, timeout=DEFAULT_DISCOVERY_TIMEOUT)
        )

    async def _async_validate(self, host: str, version: float) -> str | None:
        """Validate the local connection; return an error key or None."""
        assert self._device_id is not None
        assert self._local_key is not None
        try:
            await self.hass.async_add_executor_job(
                partial(
                    validate_local,
                    self._device_id,
                    host,
                    self._local_key,
                    version,
                    port=DEFAULT_PORT,
                )
            )
        except LocalAuthError:
            return "invalid_auth"
        except LocalConnectionError:
            return "cannot_connect"
        return None

    async def _async_create_entry(self) -> ConfigFlowResult:
        """Create the config entry from the collected data."""
        assert self._device_id is not None
        assert self._local_key is not None
        assert self._host is not None
        assert self._version is not None
        assert self._profile is not None
        await self.async_set_unique_id(self._device_id)
        self._abort_if_unique_id_configured()
        data: dict[str, Any] = {
            CONF_DEVICE_ID: self._device_id,
            CONF_LOCAL_KEY: self._local_key,
            CONF_HOST: self._host,
            CONF_PORT: DEFAULT_PORT,
            CONF_PROTOCOL_VERSION: self._version,
            CONF_PRODUCT_ID: self._product_id,
            CONF_MODEL: self._model,
            CONF_PROFILE: self._profile.to_dict(),
        }
        title = self._name or self._model or NAME
        return self.async_create_entry(title=title, data=data)

    def _delivery_placeholders(self, default_channel: str = "SMS") -> dict[str, str]:
        """Return description placeholders for the confirmation code step."""
        assert self._delivery is not None
        delivery = self._delivery
        channel = (delivery.channel or default_channel).upper()
        attempts = (
            str(delivery.attempts_left) if delivery.attempts_left is not None else "—"
        )
        return {"channel": channel, "attempts_left": attempts}

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose between Demiand account login and manual local setup."""
        return self.async_show_menu(step_id="user", menu_options=["demiand", "manual"])

    async def async_step_demiand(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose how to sign in to the Demiand account."""
        return self.async_show_menu(step_id="demiand", menu_options=["phone", "email"])

    async def async_step_phone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the phone number and send a confirmation code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            phone = str(user_input[CONF_PHONE]).strip()
            if not phone:
                errors[CONF_PHONE] = "invalid_phone"
            else:
                try:
                    delivery = await self._client.async_send_phone_code(phone)
                except DemiandConnectionError:
                    errors["base"] = "cannot_connect"
                except DemiandApiError as err:
                    errors["base"] = _send_code_error(err.code)
                else:
                    self._phone = phone
                    self._delivery = delivery
                    return await self.async_step_phone_code()
        return self.async_show_form(
            step_id="phone",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_PHONE): TextSelector(
                        TextSelectorConfig(
                            type=TextSelectorType.TEL, autocomplete="tel"
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_phone_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the phone number with the received code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            code = str(user_input[CONF_CODE]).strip()
            if not code:
                errors[CONF_CODE] = "invalid_code"
            else:
                try:
                    session = await self._client.async_verify_phone_code(
                        self._phone or "", code
                    )
                except DemiandConnectionError:
                    errors["base"] = "cannot_connect"
                except DemiandAuthError:
                    errors["base"] = "invalid_auth"
                except DemiandApiError as err:
                    errors["base"] = _verify_code_error(err.code)
                else:
                    self._session = session
                    return await self.async_step_select_device()
        return self.async_show_form(
            step_id="phone_code",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_CODE): TextSelector(
                        TextSelectorConfig(
                            type=TextSelectorType.TEXT, autocomplete="one-time-code"
                        )
                    )
                }
            ),
            errors=errors,
            description_placeholders=self._delivery_placeholders(),
        )

    async def async_step_email(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the email address and send a confirmation code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            email = str(user_input[CONF_EMAIL]).strip()
            if not email:
                errors[CONF_EMAIL] = "invalid_email"
            else:
                try:
                    delivery = await self._client.async_send_email_code(email)
                except DemiandConnectionError:
                    errors["base"] = "cannot_connect"
                except DemiandApiError as err:
                    errors["base"] = _send_code_error(err.code)
                else:
                    self._email = email
                    self._delivery = delivery
                    return await self.async_step_email_code()
        return self.async_show_form(
            step_id="email",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_EMAIL): TextSelector(
                        TextSelectorConfig(
                            type=TextSelectorType.EMAIL, autocomplete="email"
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_email_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the email address with the received code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            code = str(user_input[CONF_CODE]).strip()
            if not code:
                errors[CONF_CODE] = "invalid_code"
            else:
                try:
                    session = await self._client.async_verify_email_code(
                        self._email or "", code
                    )
                except DemiandConnectionError:
                    errors["base"] = "cannot_connect"
                except DemiandAuthError:
                    errors["base"] = "invalid_auth"
                except DemiandApiError as err:
                    errors["base"] = _verify_code_error(err.code)
                else:
                    self._session = session
                    return await self.async_step_select_device()
        return self.async_show_form(
            step_id="email_code",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_CODE): TextSelector(
                        TextSelectorConfig(
                            type=TextSelectorType.TEXT, autocomplete="one-time-code"
                        )
                    )
                }
            ),
            errors=errors,
            description_placeholders=self._delivery_placeholders("EMAIL"),
        )

    async def async_step_select_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user pick one of the air fryers bound to the account."""
        errors: dict[str, str] = {}
        if user_input is not None:
            device_id = str(user_input[CONF_DEVICE])
            device = next(item for item in self._devices if item.device_id == device_id)
            try:
                settings = await self._client.async_get_device_settings(
                    device.device_id
                )
                profile = parse_settings(settings)
            except ProfileError:
                errors["base"] = "cannot_load_settings"
            except DemiandConnectionError:
                errors["base"] = "cannot_connect"
            except DemiandError:
                errors["base"] = "cannot_load_settings"
            else:
                self._device = device
                self._device_id = device.device_id
                self._model = device.name
                self._profile = profile
                return await self.async_step_local_key()
        else:
            try:
                devices = await self._client.async_get_devices()
            except DemiandConnectionError:
                return self.async_abort(reason="cannot_connect")
            except DemiandAuthError:
                return self.async_abort(reason="invalid_auth")
            except DemiandError:
                return self.async_abort(reason="unknown")
            configured = self._async_current_ids(include_ignore=False)
            available = [
                device for device in devices if device.device_id not in configured
            ]
            if not devices:
                return self.async_abort(reason="no_devices")
            if not available:
                return self.async_abort(reason="already_configured")
            self._devices = available

        options = [
            SelectOptionDict(
                value=device.device_id,
                label=f"{device.name} ({device.device_id})",
            )
            for device in self._devices
        ]
        return self.async_show_form(
            step_id="select_device",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_DEVICE): SelectSelector(
                        SelectSelectorConfig(
                            options=options, mode=SelectSelectorMode.DROPDOWN
                        )
                    )
                }
            ),
            errors=errors,
            description_placeholders={"count": str(len(self._devices))},
        )

    async def async_step_local_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the 16-character local key of the selected grill."""
        errors: dict[str, str] = {}
        if self._pending_error:
            errors["base"] = self._pending_error
            self._pending_error = None
        if user_input is not None:
            local_key = str(user_input[CONF_LOCAL_KEY]).strip()
            if len(local_key) != LOCAL_KEY_LENGTH:
                errors[CONF_LOCAL_KEY] = "invalid_local_key"
            else:
                self._local_key = local_key
                return await self.async_step_host()
        return self.async_show_form(
            step_id="local_key",
            data_schema=probatio.Schema(
                {probatio.Required(probatio.Secret(CONF_LOCAL_KEY)): _secret_selector()}
            ),
            errors=errors,
            description_placeholders={
                "name": self._model or NAME,
                "device_id": self._device_id or "",
            },
        )

    def _host_schema(self, host: str, version: float) -> probatio.Schema:
        """Build the manual host form schema."""
        return probatio.Schema(
            {
                probatio.Optional(CONF_HOST, default=host): TextSelector(),
                probatio.Optional(
                    CONF_PROTOCOL_VERSION, default=str(version)
                ): _version_selector(),
            }
        )

    async def async_step_host(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Discover the grill IP automatically or ask for it manually."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = str(user_input.get(CONF_HOST) or "").strip()
            version = parse_protocol_version(user_input.get(CONF_PROTOCOL_VERSION))
            if not host:
                errors[CONF_HOST] = "invalid_host"
            elif version is None:
                errors[CONF_PROTOCOL_VERSION] = "invalid_version"
            else:
                error = await self._async_validate(host, version)
                if error == "invalid_auth":
                    errors["base"] = "invalid_auth"
                elif error:
                    errors["base"] = "cannot_connect"
                else:
                    self._host = host
                    self._version = version
                    return await self._async_create_entry()
            return self.async_show_form(
                step_id="host",
                data_schema=self._host_schema(
                    host, version or DEFAULT_PROTOCOL_VERSION
                ),
                errors=errors,
            )

        discovered = await self._async_find_device()
        if discovered is not None:
            version = discovered.version or DEFAULT_PROTOCOL_VERSION
            error = await self._async_validate(discovered.host, version)
            if error is None:
                self._host = discovered.host
                self._version = version
                return await self._async_create_entry()
            if error == "invalid_auth":
                self._pending_error = "invalid_auth"
                return await self.async_step_local_key()
            errors["base"] = "cannot_connect"
            return self.async_show_form(
                step_id="host",
                data_schema=self._host_schema(discovered.host, version),
                errors=errors,
            )

        return self.async_show_form(
            step_id="host",
            data_schema=self._host_schema("", DEFAULT_PROTOCOL_VERSION),
            errors=errors,
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manual setup: pick a device from the LAN scan or type its ID."""
        errors: dict[str, str] = {}
        if user_input is not None:
            device_id = str(user_input[CONF_DEVICE_ID]).strip()
            if not device_id:
                errors[CONF_DEVICE_ID] = "invalid_device_id"
            else:
                self._device_id = device_id
                discovered = self._discovered.get(device_id)
                if discovered is not None:
                    self._host = discovered.host
                    self._version = discovered.version
                    self._product_id = discovered.product_key
                return await self.async_step_manual_details()

        if not self._scan_done:
            devices = await self.hass.async_add_executor_job(
                partial(discover_devices, timeout=DEFAULT_DISCOVERY_TIMEOUT)
            )
            self._discovered = {device.device_id: device for device in devices}
            self._scan_done = True

        if self._discovered:
            options = [
                SelectOptionDict(
                    value=device.device_id,
                    label=f"{device.host} · {device.device_id} · v{device.version or '?'}",
                )
                for device in self._discovered.values()
            ]
            field: SelectSelector | TextSelector = SelectSelector(
                SelectSelectorConfig(
                    options=options,
                    mode=SelectSelectorMode.DROPDOWN,
                    custom_value=True,
                )
            )
            discovered_text = ", ".join(
                f"{device.device_id} ({device.host})"
                for device in self._discovered.values()
            )
        else:
            field = TextSelector()
            discovered_text = "—"

        return self.async_show_form(
            step_id="manual",
            data_schema=probatio.Schema({probatio.Required(CONF_DEVICE_ID): field}),
            errors=errors,
            description_placeholders={"discovered": discovered_text},
        )

    def _manual_details_schema(
        self, default_host: str, default_version: float
    ) -> probatio.Schema:
        """Build the manual credentials form schema."""
        return probatio.Schema(
            {
                probatio.Required(probatio.Secret(CONF_LOCAL_KEY)): _secret_selector(),
                probatio.Optional(CONF_HOST, default=default_host): TextSelector(),
                probatio.Optional(
                    CONF_PROTOCOL_VERSION, default=str(default_version)
                ): _version_selector(),
                probatio.Optional(
                    probatio.Secret(CONF_ACCESS_TOKEN)
                ): _secret_selector(),
                probatio.Optional(CONF_NAME): TextSelector(),
            }
        )

    async def _async_load_manual_profile(
        self, access_token: str, errors: dict[str, str]
    ) -> DeviceProfile | None:
        """Load the DP profile using a Demiand access token."""
        assert self._device_id is not None
        api = DemiandApiClient(
            async_get_clientsession(self.hass), access_token=access_token
        )
        try:
            devices = await api.async_get_devices()
            settings = await api.async_get_device_settings(self._device_id)
            profile = parse_settings(settings)
        except DemiandAuthError:
            errors[CONF_ACCESS_TOKEN] = "invalid_auth"
            return None
        except DemiandConnectionError:
            errors[CONF_ACCESS_TOKEN] = "cannot_connect"
            return None
        except DemiandError, ProfileError:
            errors[CONF_ACCESS_TOKEN] = "cannot_load_settings"
            return None
        for device in devices:
            if device.device_id == self._device_id:
                self._model = device.name
                break
        return profile

    async def async_step_manual_details(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the local key, address and optional Demiand access token."""
        errors: dict[str, str] = {}
        default_host = self._host or ""
        default_version = self._version or DEFAULT_PROTOCOL_VERSION
        if user_input is not None:
            local_key = str(user_input[CONF_LOCAL_KEY]).strip()
            host_input = str(user_input.get(CONF_HOST) or "").strip()
            version_input = (
                parse_protocol_version(user_input.get(CONF_PROTOCOL_VERSION))
                or default_version
            )
            access_token = str(user_input.get(CONF_ACCESS_TOKEN) or "").strip() or None
            name = str(user_input.get(CONF_NAME) or "").strip() or None
            if len(local_key) != LOCAL_KEY_LENGTH:
                errors[CONF_LOCAL_KEY] = "invalid_local_key"
            else:
                self._local_key = local_key
                profile: DeviceProfile | None
                if access_token is None:
                    profile = default_profile()
                else:
                    profile = await self._async_load_manual_profile(
                        access_token, errors
                    )
                host = host_input
                version = version_input
                if not errors and not host:
                    if self._host:
                        host = self._host
                        version = self._version or version_input
                    else:
                        found = await self._async_find_device()
                        if found is None:
                            errors[CONF_HOST] = "cannot_discover"
                        else:
                            host = found.host
                            version = found.version or version_input
                            if found.product_key:
                                self._product_id = found.product_key
                if not errors:
                    assert profile is not None
                    error = await self._async_validate(host, version)
                    if error == "invalid_auth":
                        errors["base"] = "invalid_auth"
                    elif error:
                        errors["base"] = "cannot_connect"
                    else:
                        self._host = host
                        self._version = version
                        self._profile = profile
                        self._name = name
                        return await self._async_create_entry()

        return self.async_show_form(
            step_id="manual_details",
            data_schema=self._manual_details_schema(default_host, default_version),
            errors=errors,
            description_placeholders={"device_id": self._device_id or ""},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start the reauthentication flow."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new local key after the device rejected the old one."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            local_key = str(user_input[CONF_LOCAL_KEY]).strip()
            if len(local_key) != LOCAL_KEY_LENGTH:
                errors[CONF_LOCAL_KEY] = "invalid_local_key"
            else:
                self._device_id = entry.data[CONF_DEVICE_ID]
                self._local_key = local_key
                error = await self._async_validate(
                    entry.data[CONF_HOST], entry.data[CONF_PROTOCOL_VERSION]
                )
                if error == "invalid_auth":
                    errors["base"] = "invalid_auth"
                elif error:
                    errors["base"] = "cannot_connect"
                else:
                    return self.async_update_reload_and_abort(
                        entry, data_updates={CONF_LOCAL_KEY: local_key}
                    )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=probatio.Schema(
                {probatio.Required(probatio.Secret(CONF_LOCAL_KEY)): _secret_selector()}
            ),
            errors=errors,
            description_placeholders={"name": entry.title},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change address, local key, protocol version or refresh DP settings."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        current_version = float(entry.data[CONF_PROTOCOL_VERSION])
        current_host = str(entry.data[CONF_HOST])

        if user_input is not None:
            host = str(user_input.get(CONF_HOST) or "").strip() or current_host
            version = (
                parse_protocol_version(user_input.get(CONF_PROTOCOL_VERSION))
                or current_version
            )
            new_key = str(user_input.get(CONF_LOCAL_KEY) or "").strip()
            access_token = str(user_input.get(CONF_ACCESS_TOKEN) or "").strip() or None
            local_key = new_key or str(entry.data[CONF_LOCAL_KEY])
            profile = DeviceProfile.from_dict(entry.data[CONF_PROFILE])
            if len(local_key) != LOCAL_KEY_LENGTH:
                errors[CONF_LOCAL_KEY] = "invalid_local_key"
            if not errors and access_token is not None:
                api = DemiandApiClient(
                    async_get_clientsession(self.hass), access_token=access_token
                )
                try:
                    settings = await api.async_get_device_settings(
                        entry.data[CONF_DEVICE_ID]
                    )
                    profile = parse_settings(settings)
                except DemiandAuthError:
                    errors[CONF_ACCESS_TOKEN] = "invalid_auth"
                except DemiandConnectionError:
                    errors[CONF_ACCESS_TOKEN] = "cannot_connect"
                except DemiandError, ProfileError:
                    errors[CONF_ACCESS_TOKEN] = "cannot_load_settings"
            if not errors:
                self._device_id = entry.data[CONF_DEVICE_ID]
                self._local_key = local_key
                error = await self._async_validate(host, version)
                if error == "invalid_auth":
                    errors["base"] = "invalid_auth"
                elif error:
                    errors["base"] = "cannot_connect"
                else:
                    return self.async_update_reload_and_abort(
                        entry,
                        data_updates={
                            CONF_HOST: host,
                            CONF_PROTOCOL_VERSION: version,
                            CONF_LOCAL_KEY: local_key,
                            CONF_PROFILE: profile.to_dict(),
                        },
                    )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=probatio.Schema(
                {
                    probatio.Optional(CONF_HOST, default=current_host): TextSelector(),
                    probatio.Optional(
                        CONF_PROTOCOL_VERSION, default=str(current_version)
                    ): _version_selector(),
                    probatio.Optional(
                        probatio.Secret(CONF_LOCAL_KEY)
                    ): _secret_selector(),
                    probatio.Optional(
                        probatio.Secret(CONF_ACCESS_TOKEN)
                    ): _secret_selector(),
                }
            ),
            errors=errors,
            description_placeholders={
                "name": entry.title,
                "device_id": entry.data[CONF_DEVICE_ID],
            },
        )


class DemiandAirFryerOptionsFlow(OptionsFlowWithReload):
    """Options for a configured air fryer."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage integration options."""
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])}
            )
        current = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_SCAN_INTERVAL, default=current
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_SCAN_INTERVAL,
                            max=MAX_SCAN_INTERVAL,
                            step=1,
                            mode=NumberSelectorMode.BOX,
                            unit_of_measurement="s",
                        )
                    )
                }
            ),
        )
