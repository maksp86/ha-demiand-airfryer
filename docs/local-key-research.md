# Research: can the local key be obtained automatically?

This note records the investigation into obtaining the Tuya `localKey` without asking
the user, using the Demiand account login and the Demiand cloud API. The conclusion is
that it is not practical, and the integration asks for the local key manually.

## Why the local key matters

Local control uses the Tuya LAN protocol (TCP 6668). Every LAN session is encrypted
with the per-device 16-character `localKey`. The key is created when the device is
paired and changes after a reset or re-pairing.

## What the Demiand API provides

The Demiand mobile API (`https://ap.demiand.ru`) provides everything needed for the
device profile, but never the local key:

| Endpoint | Result |
| --- | --- |
| `POST /demiand-mobile/remote/airgrill/getList` | Bound devices: `deviceId`, `name`, `uid` (model id), `productIds`, `countDrawers`. No `localKey`. |
| `POST /demiand-mobile/v3/tuya/getDeviceSettings` | DP map, modes, ranges. No `localKey`. |
| `POST /demiand-mobile/tuya/getToken` | `{"token": "<64 hex>"}` — a one-time password for Tuya SDK UID login, not the local key. |

## How the official app gets the local key

The app embeds the Tuya Smart Life SDK (`com.thingclips.*`, `libthing_security.so`).
After Demiand login it calls:

```java
ThingHomeSdk.getUserInstance().loginOrRegisterWithUid(countryCode, uid, password, isCreateHome, callback);
```

with `password` = the token from `/demiand-mobile/tuya/getToken`. The SDK logs in to
the Tuya cloud as the app, downloads the home/device list and keeps `localKey` inside
`DeviceBean`. From the decompiled SDK (`com.thingclips.sdk.user.pqdbppq` and
`dqdbbqp`), the UID login is:

1. `POST thing.m.user.username.token.get` (v2.0) with
   `{countryCode, username: <uid>, isUid: true}` → `{token, publicKey, exponent}`.
2. `passwd = RSA_NONE_PKCS1_encrypt(base64(MD5(demiand_tuya_token)), publicKey, exponent)`.
3. `POST thing.m.user.uid.password.login.reg` (v1.0) with
   `{countryCode, uid, passwd, token, ifencrypt: 1, createGroup: true, options: "{\"group\": 1}"}`
   → user session (`sid`, `gid`, ...).
4. The SDK then calls the Tuya cloud home/device APIs (for example the group device
   list) with the session; the returned device beans contain `localKey`.

## Why this is not implemented in the integration

Reimplementing the Tuya app-SDK cloud protocol outside the SDK requires more than the
API names above:

- **Request signature.** Every request carries a `sign` parameter computed by
  `ThingApiSignManager.generateSignatureSdk()` from a sorted subset of parameters
  (`a`, `v`, `lang`, `deviceId`, `appVersion`, `ttid`, `os`, `appId`, `post` MD5,
  `timestamp`, `requestId`, `et`, `sid`, `chKey`, ...) and then passed to the native
  function `ThingNetworkSecurity.doCommandNative(context, 1, bytes, null, debug)` from
  `libthing_security.so` (an obfuscated mbedtls-based native library).
- **`chKey`.** The SDK derives an application key from the APK signing certificate
  (`getChKey`); the Tuya backend rejects any client whose `chKey` does not match the
  registered app signature (`ILLEGAL_CLIENT_ID`). A rebuilt or differently signed app
  cannot log in, and the same check applies to hand-made requests.
- **Embedded credentials.** The requests use Demiand's Tuya `appKey`/`appSecret` and
  the SDK's encrypted configuration asset (`t_cdc.tcfg`). Publishing or shipping those
  credentials in an open-source integration is undesirable, and they can change with
  any app update.
- **Maintenance.** The protocol is undocumented and may change with every Tuya SDK or
  Demiand app release, which would break setup for all users at once.

Because the signature is computed in native code tied to the app signature, automatic
retrieval would require porting/emulating `doCommandNative` and `getChKey` — a separate
reverse-engineering project with a high maintenance burden and questionable terms of
service.

## Alternatives considered

| Option | Verdict |
| --- | --- |
| Demiand HTTP endpoints | Never return `localKey` (verified against all device-related routes). |
| Tuya IoT Cloud OpenAPI (`tinytuya` wizard) | Requires a Tuya developer project and linking the app account; the fryer is paired to Demiand's Tuya app, not to the user's project. |
| Reimplementing the app-SDK UID login | Needs native signature + app signature bound `chKey` + embedded app secrets (see above). |
| Reading app storage on the phone | Requires root; `allowBackup=false`. |
| Reading `send data key` from logcat | Works without root on a debug-enabled phone; this is what the README documents. |

## Outcome

- The config flow always asks for the 16-character local key once per device, with
  instructions in the README.
- The key is stored in the config entry, used only locally, redacted in diagnostics,
  and can be updated through the reauthentication and reconfigure flows when it changes.
- If the app-SDK signature problem is ever solved, the change would be isolated in
  `config_flow.py`: the `local_key` step could be skipped when an automatic key is
  returned by a helper.

## Pointers for further research

- `com.thingclips.sdk.network.ThingApiSignManager`, `ThingApiParams`, `Business`,
  `ThingSmartNetWork` in the decompiled APK.
- `libthing_security.so` (`arm64-v8a`): exported JNI entry points `doCommandNative`,
  `getChKey`, `testSign`; the library bundles mbedtls.
- `ThingApiParams` lists the full common parameter set (including `et`, `chKey`,
  `ttid`, `requestId`, `sp`); `ThingSmartNetWork` holds the domain configuration from
  the encrypted `assets/t_cdc.tcfg` asset.
