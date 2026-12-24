"""Constants for the Demiand Air Fryer integration."""

from typing import Final

DOMAIN: Final = "demiand_air_fryer"
NAME: Final = "Demiand Air Fryer"
MANUFACTURER: Final = "Demiand"
INTEGRATION_VERSION: Final = "0.1.0"

# Config entry data keys
CONF_DEVICE_ID: Final = "device_id"
CONF_LOCAL_KEY: Final = "local_key"
CONF_HOST: Final = "host"
CONF_PORT: Final = "port"
CONF_PROTOCOL_VERSION: Final = "protocol_version"
CONF_PRODUCT_ID: Final = "product_id"
CONF_MODEL: Final = "model"
CONF_NAME: Final = "name"
CONF_PROFILE: Final = "profile"

# Flow-only keys (never stored in the config entry)
CONF_PHONE: Final = "phone"
CONF_EMAIL: Final = "email"
CONF_CODE: Final = "code"
CONF_DEVICE: Final = "device"
CONF_ACCESS_TOKEN: Final = "access_token"

# Options keys
CONF_SCAN_INTERVAL: Final = "scan_interval"

# Local (Tuya LAN) defaults
DEFAULT_PORT: Final = 6668
DEFAULT_PROTOCOL_VERSION: Final = 3.3
SUPPORTED_PROTOCOL_VERSIONS: Final = (3.1, 3.2, 3.3, 3.4, 3.5)
LOCAL_KEY_LENGTH: Final = 16
DEFAULT_DISCOVERY_TIMEOUT: Final = 4.0
DEFAULT_LOCAL_TIMEOUT: Final = 5.0

# Polling defaults
DEFAULT_SCAN_INTERVAL: Final = 15
SETTLE_REFRESH_DELAY: Final = 1.0
START_SETTLE_DELAY: Final = 0.6
POWER_ON_SETTLE_DELAY: Final = 0.4
AUTH_RETRY_DELAY: Final = 0.5
MIN_SCAN_INTERVAL: Final = 5
MAX_SCAN_INTERVAL: Final = 300

# Demiand cloud service (used only during setup / reconfiguration)
DEMIAND_BASE_URL: Final = "https://ap.demiand.ru"
DEMIAND_APP_VERSION: Final = "3.06.0"
DEMIAND_API_VERSION: Final = "3"
DEMIAND_APP_CONNECTION_TYPE: Final = "wifi"
DEMIAND_DEFAULT_LANGUAGE: Final = "ru"
# Public application key embedded in the Demiand mobile app (also returned by
# GET /demiand-mobile/config/get as `keyAPI`).
DEMIAND_API_KEY: Final = "7ef2acb5-5697-4c31-8c14-57ba61cee9dd"
DEMIAND_USER_AGENT: Final = f"DemiandAirFryerHA/{INTEGRATION_VERSION}"
DEMIAND_TIMEOUT: Final = 20

AUTH_SEND_CODE: Final = "/demiand-mobile/auth/sendCode"
AUTH_VERIFY_CODE: Final = "/demiand-mobile/auth/verifyCode"
AUTH_SEND_CODE_EMAIL: Final = "/demiand-mobile/auth/sendCodeByEmail"
AUTH_VERIFY_CODE_EMAIL: Final = "/demiand-mobile/auth/verifyCodeByEmail"
REMOTE_AIR_FRYER_LIST: Final = "/demiand-mobile/remote/airgrill/getList"
DEVICE_SETTINGS: Final = "/demiand-mobile/v3/tuya/getDeviceSettings"

# Demiand API error codes worth handling explicitly
ERR_EMPTY_PHONE: Final = "empty-phone"
ERR_WRONG_PHONE: Final = "wrong-phone"
ERR_EMPTY_EMAIL: Final = "empty-email"
ERR_WRONG_EMAIL: Final = "wrong-email"
ERR_CODES_LIMIT_EXCEEDED: Final = "codes-limit-exceeded"
ERR_CODE_SEND_FAILED: Final = "code-send-failed"
ERR_WRONG_CODE: Final = "wrong-code"
ERR_CODE_EXPIRED: Final = "code-expired"
ERR_ATTEMPTS_EXCEEDED: Final = "attempts-exceeded"
ERR_INVALID_TOKEN: Final = "invalid-token"
ERR_TOKEN_EXPIRED: Final = "token-expired"
