# AGENTS.md

Guidance for developers and AI coding agents working on this repository.

## What this project is

A Home Assistant custom integration (`demiand_air_fryer`) for Demiand air fryers.
Control is **local** over the Tuya LAN protocol (TCP 6668) using
[`tinytuya`](https://github.com/jasonacox/tinytuya). The Demiand cloud API is used only
inside config, reauth and reconfigure flows: to log in, list bound air fryers and
download the device profile (`getDeviceSettings`).

Target platform: **Home Assistant 2026.12.x**, Python **3.14+**.

## Repository layout

```text
custom_components/demiand_air_fryer/
  __init__.py        entry setup/unload, platform list
  api.py             async Demiand cloud client (aiohttp, uses HA shared session)
  binary_sensor.py   door/drawer and custom-function sensors
  config_flow.py     config, reauth, reconfigure and options flows
  const.py           constants, API paths, error codes
  coordinator.py     DataUpdateCoordinator, DPS helpers, command methods
  diagnostics.py     diagnostics with the local key redacted
  entity.py          base entity (naming, unique ids, translation keys)
  local.py           TinyTuya wrapper, LAN discovery, typed local errors
  number.py          temperature and cooking time
  profile.py         DP map / modes / ranges parser and built-in fallback profile
  select.py          cooking mode and fan speed
  sensor.py          status, remaining time, current temperature
  switch.py          power, cooking, pause, extra functions
  manifest.json      integration manifest (version, requirements, quality scale)
  quality_scale.yaml status of every Home Assistant quality scale rule
  strings.json       English source strings (translations/en.json mirrors it)
  icons.json         entity icons
  translations/      en.json, ru.json
  brand/             icon.png (256x256), icon@2x.png (512x512)
tests/               pytest suite (pytest-homeassistant 2026.12)
  conftest.py        FakeTuyaDevice, mock_local, entry factories
  flow_helpers.py    shared config flow helpers and API URL constants
  fixtures/          sanitized device settings fixture
docs/                technical documentation
  README.md          documentation index
  architecture.md    integration structure, data flow, logging policy, testing
  demiand-cloud-api.md  cloud endpoints, auth, tokens, device settings, error codes
  tuya-lan-protocol.md  local protocol, DP map, command sequences, device behaviour
  local-key-research.md why the local key is entered manually
scripts/             check.sh, install_hooks.sh
.github/workflows/   ci.yml, codeql.yml, release.yml
README.md            English user documentation
README_RU.md         Russian user documentation (keep in sync with README.md)
AGENTS.md            this file
```

## Development environment

Development is expected to run in a Linux VM or dev container, but any OS with `uv`
works. The project virtualenv is never committed.

```bash
uv sync                     # creates .venv with Python 3.14 and all dev dependencies
uv run pytest -q            # tests with coverage (fails below 95%)
./scripts/check.sh          # ruff check/format, mypy strict, codespell, pytest
./scripts/install_hooks.sh  # installs pre-commit and pre-push git hooks
```

`uv.lock` pins the exact dependency set (Home Assistant 2026.12.2,
pytest-homeassistant 2026.12.2, tinytuya 1.22.0, ruff, mypy, ...). Keep it in sync by
running `uv lock` after changing `pyproject.toml`.

### Git hooks

- **pre-commit** (fast): JSON/YAML/TOML syntax, merge conflicts, large files, trailing
  whitespace, `ruff --fix`, `ruff-format`, `codespell`, `yamllint`.
- **pre-push** (blocking): `mypy` (strict) and the full `pytest` suite with coverage.

A failing hook aborts the commit or push. Do not bypass hooks with `--no-verify`.

### CI and releases

- `.github/workflows/ci.yml` — on push/PR: lint job, test job, official
  `home-assistant/actions/hassfest` validation and `hacs/action` validation.
- `.github/workflows/codeql.yml` — CodeQL for Python (push, PR, weekly schedule).
- `.github/workflows/release.yml` — on published release (or manual dispatch with an
  optional `version` input): stamps the version derived from the release tag
  (`version="${tag,,}"`, then `version="${version#v}"`, validated as `X.Y.Z...`) into
  `manifest.json` and `INTEGRATION_VERSION` in `const.py`, runs all checks, builds
  `demiand_air_fryer.zip` (contains `custom_components/demiand_air_fryer`) plus a
  `.sha256` file and attaches both to the GitHub release. The stamped version lives in
  the build workspace only; the repository files are not modified by the workflow.

Release checklist: update `uv.lock` if dependencies changed, commit, tag `vX.Y.Z`
(for example `v0.2.0`), publish a GitHub release. The tag is the single source of the
released version; `manifest.json` / `const.py` in the repository keep the last
committed version and are overwritten from the tag during the release build.

## Home Assistant conventions (2026.12)

The integration follows the Home Assistant integration quality scale (see
`quality_scale.yaml`, tier `gold` in `manifest.json`). Important current APIs:

- **Schemas use `probatio`**, not `voluptuous`
  (`probatio.Schema({probatio.Required(CONF_X): Selector...})`). Voluptuous is banned
  by the ruff config.
- **No `from __future__ import annotations`** — Python 3.14 defers annotations.
- **Selectors** from `homeassistant.helpers.selector` are used directly as schema
  values (`TextSelector`, `SelectSelector`, `NumberSelector`, ...). Secret fields use
  `probatio.Required(probatio.Secret(CONF_X))`.
- **Runtime data**: `entry.runtime_data` holds the coordinator
  (`DemiandAirFryerConfigEntry = ConfigEntry["DemiandAirFryerCoordinator"]`).
- **Options flow**: `OptionsFlowWithReload` reloads the entry automatically; do not add
  an update listener for options.
- **Unload**: `await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)`.
- **Coordinator errors**: raise `ConfigEntryAuthFailed` for a rejected local key
  (starts reauth), `UpdateFailedUnreachable` for an unreachable device (logged at info
  level) and `UpdateFailed` for other failures.
- **Device info**: `DeviceInfo` is a dataclass; use attribute access. Device registry
  lookups in tests use `async_get_device_by_identifier(identifier, entry_id)`.
- **Entities**: `has_entity_name = True`, unique ids `{device_id}_{key}` for the main
  drawer and `{device_id}_{drawer_id}_{key}` for additional drawers, names from
  `strings.json` (`entity.<platform>.<translation_key>`), icons from `icons.json`.
  Additional drawers use `drawer_`-prefixed translation keys with a `{drawer}`
  placeholder.
- **Commands** go through `DemiandAirFryerCoordinator.async_send_dps()`, which holds an
  `asyncio.Lock`, runs the blocking TinyTuya call in the executor, applies an optimistic
  update and refreshes the state. `async_set_cooking(..., True)` powers the device on
  and clears pause first, mirroring the mobile app.
- **Translations**: `strings.json` is the English source; keep
  `translations/en.json` identical to it and update `translations/ru.json` for every
  user-facing string change. Every field in a form needs a `data_description` entry.

## Device profile and universality

`profile.py` converts the `data` block of `POST /demiand-mobile/v3/tuya/getDeviceSettings`
(`mainDrawer`, `additionalDrawers`) into `DeviceProfile` / `DrawerProfile` objects that
are stored in the config entry (`CONF_PROFILE`). It tolerates legacy field aliases
(`temperatureIds`, `timeIds`, `remainingTimeIds`, ...), decimal `scale`, custom
functions, boolean `functions[]` and fan speeds. `default_profile()` is the built-in
fallback for manual setup without a Demiand access token (power 1, start 2, mode 3,
status 5, temperature 6, time 9, door/fault 12, pause 13). Do not hardcode DP numbers
in platforms — always read them from the profile.

## Device behaviour

Observed on real Demiand fryers and encoded in `coordinator.py`:

- Turning the power on (DP 1) or changing the mode resets mode/temperature/time to the
  mode defaults (for example DIY, 200 °C, 10 min). `async_set_cooking(..., True)`
  therefore powers the device on, waits `POWER_ON_SETTLE_DELAY`, re-applies the desired
  mode/temperature/time (one DP per frame, because multi-DP frames are not reliable on
  all models) and only then sets the start DP.
- Starting is rejected while the door/basket is not properly closed; the device also
  reverts power. If the start DP is still false after `START_SETTLE_DELAY`, the
  coordinator raises the translated `start_failed` error.
- After each command a delayed refresh (`SETTLE_REFRESH_DELAY`) catches slow device
  transitions; it is cancelled in `async_shutdown`.
- Stopping keeps the power on and resets parameters to defaults.
- Auth-like errors (TinyTuya 904/914) are ambiguous: they also appear on transient
  handshake failures (device booting) and when a foreign host answers on the configured
  IP after the air fryer was unplugged and its DHCP lease was reused. The coordinator
  retries once (`AUTH_RETRY_DELAY`) and raises `ConfigEntryAuthFailed` only when
  `is_device_at_host()` (UDP discovery) confirms our device at the configured host;
  otherwise the error is reported as `UpdateFailedUnreachable` (info log, no reauth).

## Configuration flow

Menu → `demiand` (phone/email code login) or `manual` (LAN scan or manual device ID).

Demiand path: `phone`/`email` → `phone_code`/`email_code` → `select_device` (bound
devices not configured yet; settings are fetched here) → `local_key` → `host`
(auto-discovery via UDP, manual fallback) → entry.

Manual path: `manual` (LAN scan with `custom_value`, or plain text field) →
`manual_details` (local key, optional host/version, optional Demiand access token,
optional name) → entry.

Key facts:

- The Demiand API has **no password login**; only confirmation codes by phone or email.
- The Demiand API **never returns `localKey`**; the flow always asks for it manually
  (16 characters, `LOCAL_KEY_LENGTH`).
- Unique id of an entry is the Tuya device id (`gwId`).
- `reauth` asks for a new local key; `reconfigure` updates host, protocol version,
  local key and (optionally, with an access token) the stored profile.
- Flow-only keys (phone, email, code, access token) are never stored in the entry.

## Logging policy

Keep logs quiet and useful:

- An unreachable air fryer is reported at **info** level only: the coordinator raises
  `UpdateFailedUnreachable`, which logs once when the device becomes unavailable and
  once when data is fetched again. Never raise warning/error for a lost connection.
- A rejected local key raises `ConfigEntryAuthFailed` (logged once by the coordinator,
  starts reauth).
- Failed commands raise a translated `HomeAssistantError` for the caller and log the
  underlying cause at **debug** level.
- Discovery failures and close errors are logged at **debug** level.
- Never log tokens, local keys or complete device payloads.

`tests/test_coordinator.py` asserts these levels (`test_unreachable_is_logged_once_at_info`,
`test_failed_command_logs_at_debug_only`) and the confirmed-auth behaviour
(`test_update_auth_error_without_confirmation_is_unreachable`,
`test_update_auth_error_transient_retry_recovers`,
`test_update_auth_failure_starts_reauth`).

## Tests

- Test framework: `pytest-homeassistant==2026.12.2` (official package, replaces
  `pytest-homeassistant-custom-component`). Helpers: `MockConfigEntry`,
  `load_json_object_fixture` from `pytest_homeassistant.common`; HTTP mocks via the
  `aioclient_mock` fixture (`pytest_homeassistant.test_util.aiohttp`).
- `tests/conftest.py` patches `tinytuya.Device` with `FakeTuyaDevice` for **every**
  test (autouse) so no test ever opens a socket. `FakeTuyaDevice.dps`,
  `status_result`, `set_result`, `raise_error` control responses; `instances[i].commands`
  records sent DPS. `UNSET` is the "not overridden" sentinel.
- `mock_local` patches `find_device`, `discover_devices` and `validate_local` in the
  config flow module.
- Coverage must stay **>= 95%** overall and `config_flow.py` must stay at **100%**
  (quality scale rules `test-coverage` and `config-flow-test-coverage`).
- Never use real device ids, IPs, keys or account data in tests or fixtures. The
  `tests/fixtures/settings.json` fixture is sanitized.

## Rules for agents

- Do not commit secrets, tokens, local keys, real device identifiers or personal data.
- Keep `README.md`, `README_RU.md`, `AGENTS.md` and `docs/` free of personal details
  (no real device ids, IPs, accounts or keys).
- Keep `README.md` and `README_RU.md` in sync, and update `docs/` when protocols,
  device behaviour or architecture change.
- Terminology: the device is an **air fryer** (аэрогриль); use that wording in code,
  docs and UI strings. Identifiers follow it too: domain `demiand_air_fryer`, component
  folder `custom_components/demiand_air_fryer`, repository `ha-demiand-airfryer`.
  Demiand API paths (`/demiand-mobile/remote/airgrill/...`, `/v3/tuya/...`) are
  server-side names and must be used verbatim.
- Demiand tokens are not persisted and not refreshed; if a session ever needs to be
  stored, refresh via `/jwt/refresh` must be added (schema is not yet recovered).
- Update `quality_scale.yaml` when adding or removing functionality that affects a
  rule; keep `manifest.json` `quality_scale` honest.
- When adding an entity platform: create `<platform>.py` with `PARALLEL_UPDATES = 0`,
  `async_setup_entry`, entity classes inheriting `DemiandAirFryerEntity`, add the
  platform to `PLATFORMS` in `__init__.py`, add translations to `strings.json`,
  `translations/en.json`, `translations/ru.json`, add icons to `icons.json`, and add
  tests.
- Run `./scripts/check.sh` before considering work done.
- Dependencies: update `manifest.json` `requirements` and `pyproject.toml` together and
  regenerate `uv.lock`; prefer latest stable versions.
