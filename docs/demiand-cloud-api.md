# Demiand cloud API

The integration uses the Demiand mobile backend only during setup and reconfiguration:
to sign in, list the air fryers bound to the account and download the device profile
(DP map, modes, ranges). Normal operation is fully local and does not touch this API.

All paths below are relative to `https://ap.demiand.ru`. The information was recovered
from the official mobile app and verified against live responses.

## Request headers

The client sends the headers the mobile app uses:

| Header | Value in the integration | Notes |
| --- | --- | --- |
| `Accept` | `application/json` | |
| `Content-Type` | `application/json` | |
| `User-Agent` | `DemiandAirFryerHA/<version>` | The app uses its own user agent. |
| `Accept-Language` | `ru` | |
| `X-API-Key` | public app key from `/demiand-mobile/config/get` (`keyAPI`) | Authorized calls also work without it. |
| `X-Authorization` | `Bearer <access>` | Sent after a successful login. |
| `app-connection-type` | `wifi` | Value used by the app over Wi-Fi. |
| `app-session-id` | random UUID per client instance | |
| `api_version` | `3` | |
| `app_version` | `3.06.0` | Version of the app the protocol was recovered from. |

The app also sends `X-Firebase-AppCheck` (Play Integrity). Live requests from the
integration work without it; if the backend ever starts enforcing App Check on the
auth endpoints, the flow will surface the API error code.

## Response envelope

The backend returns either a wrapped object:

```json
{"result": 1, "data": {...}, "errors": []}
```

or a bare object without `result`. Errors are reported as a list, for example:

```json
{"result": -1, "errors": [{"code": "wrong-code"}]}
```

The integration treats any non-empty `errors` list as an error and maps the first
`code` to a form error or an exception. HTTP 401/403 and the codes `invalid-token` /
`token-expired` are treated as authentication errors.

## Authentication

There is **no password sign-in** in the Demiand API. The app supports confirmation
codes by phone or email and SSO (Google/Apple/Yandex). The integration implements the
two code flows.

### Phone

`POST /demiand-mobile/auth/sendCode`

```json
{"phone": "+71234567890"}
```

Response `data`:

```json
{"channel": "sms", "resend_in": 60, "attempts_left": 3}
```

`channel` is one of `sms`, `flashcall`, `messenger`. The optional
`supported_channels` field is only used by debug builds of the app and is omitted.

`POST /demiand-mobile/auth/verifyCode`

```json
{"phone": "+71234567890", "code": "123456"}
```

### Email

`POST /demiand-mobile/auth/sendCodeByEmail` — `{"email": "user@example.com"}`, response
`data` is usually `{}`.

`POST /demiand-mobile/auth/verifyCodeByEmail` — `{"email": "user@example.com", "code": "123456"}`.

### Session response

Both verify endpoints return the same session object:

```json
{
  "result": 1,
  "data": {
    "access": "<JWT>",
    "refresh": "<JWT>",
    "access_expire_in": 604800
  }
}
```

- `access` is a JWT valid for `access_expire_in` seconds (7 days).
- `refresh` is a refresh token. The app refreshes the access token through
  `/jwt/refresh`; the exact request schema of that endpoint was not recovered.
- **The integration does not store the Demiand session.** Tokens live in memory only
  for the duration of the config, reauth or reconfigure flow and are discarded when
  the flow finishes. Every new login returns a fresh access token, so token refresh
  is not needed and `/jwt/refresh` is never called. The local key used for everyday
  local control is a separate, long-lived credential stored in the config entry.

### Auth error codes

| Code | Meaning | Form error |
| --- | --- | --- |
| `empty-phone`, `wrong-phone` | Invalid phone number | `invalid_phone` |
| `empty-email`, `wrong-email` | Invalid email | `invalid_email` |
| `codes-limit-exceeded` | Too many code requests | `rate_limited` |
| `code-send-failed`, `send-error` | Code could not be sent | `cannot_send_code` / `unknown` |
| `wrong-code` | Incorrect confirmation code | `invalid_code` |
| `code-expired` | Confirmation code expired | `code_expired` |
| `attempts-exceeded` | Too many verification attempts | `attempts_exceeded` |
| `verify-error` | Internal verification error | `unknown` |
| `invalid-token`, `token-expired` | Session/token rejected | `invalid_auth` |

## Devices

### Bound air fryers

`POST /demiand-mobile/remote/airgrill/getList` with body `{}`.

`data.items[]` contains the catalog and the user's bound devices. A bound device has a
non-empty `deviceId`; catalog-only entries have `deviceId: ""`. Relevant fields:

| Field | Description |
| --- | --- |
| `deviceId` | Tuya device id (`gwId`), unique id of the config entry. |
| `name` | Model / device name shown to the user (used as entry title). |
| `uid` | Model id in the Demiand catalog. |
| `productIds` | Tuya product keys that map to this model. |
| `countDrawers` | Number of cooking drawers (1 for single-drawer models). |
| `hasWifi` | Whether the model has Wi-Fi. |
| `isFavorite` | Favorite flag. |

`/demiand-mobile/v2/airgrill/getList` and `/demiand-mobile/airgrill/getList` return the
catalog only (`deviceId` empty) and are not used.

### Device settings (DP map)

`POST /demiand-mobile/v3/tuya/getDeviceSettings` with body `{"id": "<deviceId>"}`.

Response `data`:

| Field | Description |
| --- | --- |
| `mainDrawer` | DP map and UI description of the main drawer. |
| `additionalDrawers` | Additional drawers for multi-drawer models (same shape). |
| `probe` | Thermoprobe settings or `null`. |
| `rubrics` | UI grouping metadata. |

`mainDrawer` fields used by the integration:

| Field | Description |
| --- | --- |
| `switchIds` | Power DP ids (bool). |
| `startIds` | Start/stop DP ids (bool). |
| `pauseIds` | Pause DP ids (bool). |
| `statusIds` | Status DP ids (string, e.g. `standby`, `cooking`). |
| `modeIds` | Cooking mode DP ids (string). |
| `modes[]` | `name` (DP value), `text`, `modeRestrictions` (`minTime`, `maxTime`, `minTemperature`, `maxTemperature`, `defaultTime`, `defaultTemperature`). |
| `cookingTemperature` | `{ids, min, max, step, scale, unit}` for the target temperature. |
| `cookingTime` | `{ids, min, max, step, scale, unit}` for the cooking time. |
| `remainingCookingTime` | Remaining time range (may share the `cookingTime` DP). |
| `currentTemperature` | Current temperature range or `null`. |
| `functions[]` | Extra boolean functions: `{ids, name, text, ...}`. |
| `customFunctions` | Map of custom flags, e.g. `doorOpen: {ids, name, value: ["1"]}`. |
| `fanSpeed` / `fanSpeedSettings` | Fan speed DP ids/values or `null`. |
| `advancedSettings` | `drawersName`, `isUseRemainingTime`, ... |
| `firmwareVersion` | Firmware string or `null`. |

The parser in `profile.py` also accepts legacy aliases (`temperatureIds`, `timeIds`,
`remainingTimeIds`, ...). The local key is never part of this response.

### Tuya bootstrap token

`POST /demiand-mobile/tuya/getToken` with body `{}` returns `{"token": "<64 hex>"}`.
The official app passes this token as the password to the Tuya SDK UID login
(`loginOrRegisterWithUid`), which then downloads the device list including
`localKey` inside the SDK. The integration does not use this endpoint; see
[local-key-research.md](local-key-research.md).

## Example requests

```bash
BASE=https://ap.demiand.ru

# 1. Request an email code
curl -s -X POST "$BASE/demiand-mobile/auth/sendCodeByEmail" \
  -H 'Content-Type: application/json' -H 'X-API-Key: <app key>' \
  -d '{"email":"user@example.com"}'

# 2. Verify the code and get access/refresh tokens
curl -s -X POST "$BASE/demiand-mobile/auth/verifyCodeByEmail" \
  -H 'Content-Type: application/json' -H 'X-API-Key: <app key>' \
  -d '{"email":"user@example.com","code":"123456"}'

# 3. List bound air fryers
curl -s -X POST "$BASE/demiand-mobile/remote/airgrill/getList" \
  -H 'Content-Type: application/json' -H "X-Authorization: Bearer $ACCESS" \
  -d '{}'

# 4. Download the DP map of a device
curl -s -X POST "$BASE/demiand-mobile/v3/tuya/getDeviceSettings" \
  -H 'Content-Type: application/json' -H "X-Authorization: Bearer $ACCESS" \
  -d '{"id":"<deviceId>"}'
```

## Privacy and security notes

- `localKey` is never returned by any HTTP endpoint.
- Demiand tokens and access tokens are not persisted anywhere.
- The local key is stored in the Home Assistant config entry (needed for local
  control) and redacted in diagnostics.
- The app key in `X-API-Key` is a public constant embedded in the mobile app.
