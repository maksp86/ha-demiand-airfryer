# Integration architecture

This document describes how the `demiand_air_fryer` integration is structured, how data
flows between Home Assistant, the Demiand cloud and the air fryer, and which rules
the code follows.

## Overview

```text
                 setup / reconfigure only                 always (local)
┌──────────────┐   ┌──────────────────┐   ┌───────────────────┐   ┌──────────────────┐
│ Config flow  │──▶│ Demiand cloud    │   │ Coordinator       │──▶│ TinyTuya         │
│ (probatio)   │   │ api.py (aiohttp) │   │ (poll + commands) │   │ local.py (TCP)   │
└──────┬───────┘   └──────────────────┘   └─────────┬─────────┘   └────────┬─────────┘
       │ stores: device_id, local_key, host,         │ entities read data   │
       │ protocol_version, profile (DP map)          ▼                      ▼
       ▼                                    ┌───────────────────┐   ┌──────────────────┐
  Config entry ──────── runtime_data ─────▶│ switch / number / │   │ Demiand air fryer│
                                           │ select / sensor / │   │ (LAN, port 6668) │
                                           │ binary_sensor     │   └──────────────────┘
                                           └───────────────────┘
```

- The Demiand cloud is contacted only inside the config, reauth and reconfigure
  flows (see [demiand-cloud-api.md](demiand-cloud-api.md)).
- Everyday polling and commands are local (see [tuya-lan-protocol.md](tuya-lan-protocol.md)).
- The local key is never returned by the cloud; the user provides it once (see
  [local-key-research.md](local-key-research.md)).

## Modules

| File | Responsibility |
| --- | --- |
| `const.py` | Domain, config keys, defaults, Demiand endpoints, error codes, timeouts. |
| `api.py` | Async Demiand client on Home Assistant's shared aiohttp session; tolerant response parsers; typed errors (`DemiandConnectionError`, `DemiandApiError`, `DemiandAuthError`). |
| `profile.py` | Parses the `getDeviceSettings` data block into frozen dataclasses (`DeviceProfile`, `DrawerProfile`, `RangeProfile`, `ModeProfile`, `FunctionProfile`, `CustomFunctionProfile`, `FanSpeedProfile`) and provides `default_profile()`. |
| `local.py` | TinyTuya wrapper (`LocalAirFryer`), UDP discovery (`discover_devices`, `find_device`), setup validation (`validate_local`), typed local errors. |
| `coordinator.py` | `DataUpdateCoordinator` with polling, command methods, optimistic updates, delayed settle refresh, start verification. |
| `entity.py` | Base entity: device info, unique ids, translation keys and `{drawer}` placeholders. |
| `switch.py`, `number.py`, `select.py`, `sensor.py`, `binary_sensor.py` | Entity platforms built dynamically from the profile. |
| `config_flow.py` | Config, reauth, reconfigure and options flows. |
| `diagnostics.py` | Config entry diagnostics with the local key redacted. |
| `__init__.py` | Entry setup/unload and platform list. |

## Config entry

`entry.unique_id` is the Tuya device id (`gwId`). `entry.title` is the model/device name
or the user-provided name.

`entry.data`:

| Key | Description |
| --- | --- |
| `device_id` | Tuya device id (`gwId`). |
| `local_key` | 16-character Tuya local key (redacted in diagnostics). |
| `host` | IP address or hostname of the air fryer. |
| `port` | TCP port, default `6668`. |
| `protocol_version` | Tuya LAN protocol version, 3.1–3.5. |
| `product_id` | Tuya product key when discovered, otherwise `None`. |
| `model` | Model name from the Demiand catalog, or `None` for manual setup without a token. |
| `profile` | Serialized `DeviceProfile` (drawers, DP ids, modes, ranges, functions, fan speed). |

`entry.options`: `scan_interval` — polling interval in seconds (5–300, default 15).

Flow-only values (phone, email, confirmation code, Demiand access token) are never
written to the entry. Demiand tokens are not stored at all.

## Config flow

```text
user (menu)
├── demiand (menu: phone / email)
│   ├── phone → phone_code ─┐
│   └── email → email_code ─┤
│                           ▼
│                     select_device ──▶ local_key ──▶ host (auto UDP discovery,
│                     (bound, not yet                  manual fallback)
│                      configured; settings
│                      downloaded here)
└── manual (LAN scan with custom value, or text field)
    └── manual_details (local key, optional host/version,
        optional Demiand access token, optional name) ──▶ host discovery if empty
```

Both paths validate the local connection with `validate_local()` before creating the
entry. `reauth` asks for a new local key; `reconfigure` updates host, protocol version,
local key and optionally the profile (with a Demiand access token); options use
`OptionsFlowWithReload`, so no update listener is needed.

## Coordinator

`DemiandAirFryerCoordinator(DataUpdateCoordinator[dict[str, Any]])`:

- `data` is the latest DPS mapping (`{"1": true, "5": "standby", ...}`).
- `_async_update_data()` acquires the lock and runs `LocalAirFryer.status()` in the
  executor. `LocalConnectionError` becomes `UpdateFailedUnreachable` (logged at info
  once, then info again on recovery). `LocalAuthError` (TinyTuya 904/914) is retried
  once and confirmed with LAN discovery (`is_device_at_host()`): only a confirmed
  rejection at the configured host becomes `ConfigEntryAuthFailed` (starts reauth);
  otherwise it is treated as `UpdateFailedUnreachable`, so an unplugged air fryer or a
  foreign host on its old IP never triggers a local key prompt.
- `async_send_dps(dps)` sends one command, applies an optimistic update, refreshes
  immediately and schedules one delayed settle refresh.
- Domain helpers (`async_set_power`, `async_set_cooking`, `async_set_pause`,
  `async_set_temperature`, `async_set_time`, `async_set_mode`, `async_set_fan_speed`,
  `async_set_function`) implement the device sequences described in
  [tuya-lan-protocol.md](tuya-lan-protocol.md).

## Entities

Entities are created per drawer from the profile:

| Platform | Translation key | Source |
| --- | --- | --- |
| `switch` | `power`, `cooking`, `pause`, plus a named switch per `functions[]` item | `switchIds`, `startIds`, `pauseIds`, `functions` |
| `number` | `temperature`, `time` | `cookingTemperature`, `cookingTime` (ranges and mode restrictions) |
| `select` | `mode`, `fan_speed` | `modes[]`, `fanSpeed`. Mode options are human-readable labels (`mode_label()` in `profile.py`); the raw mode DP value is sent to the device. |
| `sensor` | `status`, `remaining_time`, `current_temperature` | `statusIds`, `remainingCookingTime`, `currentTemperature` |
| `binary_sensor` | `door_open` (other custom functions become problem sensors) | `customFunctions` |

Naming and ids:

- `has_entity_name = True`; names come from `strings.json` (`entity.<platform>.<key>`)
  and icons from `icons.json`.
- Main drawer unique id: `{device_id}_{key}`; additional drawers:
  `{device_id}_{drawer_id}_{key}` with `drawer_`-prefixed translation keys and a
  `{drawer}` placeholder.
- Entities become unavailable through `CoordinatorEntity` when the coordinator fails.
- `PARALLEL_UPDATES = 0` in every platform because updates are driven by the
  coordinator and commands are serialized by the coordinator lock.

## Logging policy

The integration keeps logs quiet:

- Device unreachable: `UpdateFailedUnreachable` → the coordinator logs one **info**
  message when the device becomes unavailable and one **info** message when data is
  fetched again. No warning or error is emitted for a lost connection.
- Rejected local key: `ConfigEntryAuthFailed` → logged once by the coordinator and the
  reauthentication flow is started. This happens only after a retry and a discovery
  confirmation that the air fryer is reachable at the configured host.
- Failed commands: raise a translated `HomeAssistantError` for the caller and log the
  underlying cause at **debug** level only.
- Discovery failures and socket close errors are **debug** level.
- No logging of tokens, local keys or full device payloads.

## Quality scale and testing

`quality_scale.yaml` tracks every Home Assistant quality scale rule (the manifest
declares the `gold` tier). The test suite uses the official `pytest-homeassistant`
package matching Home Assistant 2026.12 and covers all modules:

- `tests/conftest.py` patches `tinytuya.Device` with `FakeTuyaDevice` for every test
  (autouse), so tests never open sockets; `mock_local` patches flow-time discovery
  and validation.
- `tests/flow_helpers.py` holds shared flow helpers and the mocked Demiand endpoints
  (`aioclient_mock`).
- `tests/test_config_flow.py`, `tests/test_config_flow_manual.py` — all flow paths and
  error branches; `config_flow.py` stays at 100% coverage.
- `tests/test_coordinator.py` — polling, command sequences, logging levels, delayed
  refresh, start rejection.
- `tests/test_entities.py`, `tests/test_init.py`, `tests/test_diagnostics.py`,
  `tests/test_api.py`, `tests/test_local.py`, `tests/test_profile.py`.

Run `./scripts/check.sh` (ruff, ruff format, mypy strict, codespell, pytest with the
95% coverage threshold) before committing. See [AGENTS.md](../AGENTS.md) for the
development workflow.

## Extension points

- **New profile fields / entities**: extend `profile.py`, add a platform or entity
  class inheriting `DemiandAirFryerEntity`, add translations, icons and tests.
- **Automatic local key retrieval**: if the Tuya app-SDK signature problem described in
  [local-key-research.md](local-key-research.md) is ever solved, only the
  `local_key` step in `config_flow.py` needs to be skipped when a key is returned.
- **Additional options**: add keys to `entry.options`, read them in the coordinator,
  expose them in `DemiandAirFryerOptionsFlow`.
