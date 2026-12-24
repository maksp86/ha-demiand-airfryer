# Demiand Air Fryer for Home Assistant

[![CI](https://github.com/maksp86/ha-demiand-airfryer/actions/workflows/ci.yml/badge.svg)](https://github.com/maksp86/ha-demiand-airfryer/actions/workflows/ci.yml)
[![CodeQL](https://github.com/maksp86/ha-demiand-airfryer/actions/workflows/codeql.yml/badge.svg)](https://github.com/maksp86/ha-demiand-airfryer/actions/workflows/codeql.yml)
[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

[English](README.md) | [Русский](README_RU.md)

A custom Home Assistant integration for **Demiand air fryers** with **local control**.

The integration talks to the air fryer directly over your local network using the
Tuya LAN protocol (via [TinyTuya](https://github.com/jasonacox/tinytuya)). The Demiand
cloud service is only used while you add or reconfigure the device: to sign in, list
the air fryers bound to your account and download the device profile (DP map, cooking
modes, ranges). After setup, polling and commands do not depend on the cloud.

## Features

- Interactive setup through the Home Assistant UI:
  - **Demiand account**: sign in with a phone number (SMS) or email confirmation code,
    pick one of the air fryers bound to the account and let the integration download
    its model-specific DP map.
  - **Manual setup**: enter the device ID, local key, address and protocol version
    yourself; optionally paste a Demiand access token to download the DP map.
- Automatic LAN discovery of the air fryer address (UDP broadcast) with a manual
  fallback when the device is not found.
- Universal device profile: DP numbers, cooking modes, temperature/time ranges, extra
  drawers, functions and fan speeds are read from the device settings, so models
  other than the default layout are supported.
- Fully local polling and control over TCP port 6668.
- Reauthentication flow (for a changed local key), reconfiguration flow and an
  options flow for the polling interval.
- Diagnostics with the local key redacted.

## Supported devices

Any Demiand air fryer that is paired in the official Demiand mobile app and reachable
on the same local network is supported in principle. The integration does not hardcode
DP numbers for one model: the profile is downloaded from
`/demiand-mobile/v3/tuya/getDeviceSettings` and converted into entities.

If you use manual setup without a Demiand access token, a built-in fallback profile is
used. It matches Demiand fryers with the common DP layout:

| Function | DP |
| --- | --- |
| Power (`switchIds`) | 1 |
| Start / stop (`startIds`) | 2 |
| Cooking mode (`modeIds`) | 3 |
| Status (`statusIds`) | 5 |
| Target temperature (`cookingTemperature`) | 6 |
| Cooking time / remaining time (`cookingTime`) | 9 |
| Door or drawer open / fault (`customFunctions.doorOpen`) | 12 |
| Pause (`pauseIds`) | 13 |

Other models may use different DP numbers and extra features (additional drawers,
boolean functions, fan speed, current temperature); use the Demiand account flow or
provide an access token in manual setup to load the exact profile for your model.

## Installation

### HACS (custom repository)

1. Open HACS in Home Assistant.
2. Open the three-dot menu and choose **Custom repositories**.
3. Add `https://github.com/maksp86/ha-demiand-airfryer` with category **Integration**.
4. Install **Demiand Air Fryer** and restart Home Assistant.

### Manual

1. Download `demiand_air_fryer.zip` from the [latest release](https://github.com/maksp86/ha-demiand-airfryer/releases)
   (or clone this repository).
2. Copy the `custom_components/demiand_air_fryer` folder into your Home Assistant
   configuration directory (`<config>/custom_components/demiand_air_fryer`).
3. Restart Home Assistant.

### Requirements

- Home Assistant **2026.12.0** or newer (Python 3.14+).
- The air fryer is paired in the Demiand mobile app and is on the same local network
  as Home Assistant.
- UDP ports 6666, 6667, 7000 and TCP port 6668 are reachable between Home Assistant
  and the air fryer (for automatic address discovery and local control).
- If Home Assistant runs in Docker, use `network_mode: host` (or a macvlan/bridge
  network that passes broadcasts) so LAN discovery can work. Otherwise enter the IP
  address manually during setup.

## Configuration

Go to **Settings → Devices & services → Add integration → Demiand Air Fryer**.

### Option 1: Sign in with a Demiand account

1. Choose **Sign in with Demiand account**.
2. Choose **Phone number (SMS)** or **Email address** and enter the phone number or
   email linked to your Demiand account. The Demiand API does not support password
   sign-in.
3. Enter the confirmation code from the SMS or email.
4. Pick one of the air fryers bound to the account that is not configured yet.
5. Enter the **local key** of the device (16 characters). The Demiand cloud API never
   returns the local key, so it has to be provided manually — see
   [Getting the local key](#getting-the-local-key).
6. The integration tries to find the air fryer on the local network automatically.
   If it is not found (or the connection fails), enter the IP address or hostname and
   choose the Tuya protocol version (3.1–3.5).

The integration validates the connection by reading the device status once and creates
the config entry.

### Option 2: Manual setup

1. Choose **Manual setup**.
2. The integration scans the local network for Tuya devices. Pick a discovered device
   (its IP address, device ID and protocol version are reused) or type the device ID
   (`gwId`) manually.
3. Fill in the local connection form:
   - **Local key** — 16-character key of the device (required).
   - **IP address or hostname** — leave empty to discover the device on the LAN; the
     detected protocol version is used in that case.
   - **Protocol version** — 3.1–3.5, used when the address is entered manually
     (newer devices usually use 3.5; 3.3 is a common fallback).
   - **Demiand access token** (optional) — an access token from the Demiand mobile app.
     When provided, the integration downloads the exact DP map and cooking modes of the
     model. Without it, the built-in fallback profile is used.
   - **Name** (optional) — friendly name of the device in Home Assistant.

### Getting the local key

The local key is the 16-character key the Tuya protocol uses to encrypt LAN traffic.
Demiand does not expose it through its HTTP API, so it has to be read once from the
official app:

- **Android with USB/Wi-Fi debugging (no root):** open the air fryer screen in the
  Demiand app while capturing logcat:

  ```bash
  adb logcat -c
  # open the device screen in the Demiand app, wait a few seconds
  adb logcat -d | grep -a "send data key"
  ```

  The log line contains `send data key: <16 characters>, deviceId: <device id>`.

- The local key changes after the air fryer is reset or paired again. In that case
  Home Assistant starts a reauthentication flow and asks for the new key.

### Options

After setup you can open the integration options (**Configure**) and change:

- **Polling interval** (`scan_interval`) — how often the state is polled over the local
  network, from 5 to 300 seconds (default 15 seconds). The entry is reloaded when the
  option changes.

### Reauthentication and reconfiguration

- **Reauthenticate** appears when the air fryer rejects the stored local key. Enter the
  current 16-character local key.
- **Reconfigure** (three-dot menu on the integration) lets you change the IP address,
  protocol version or local key, and optionally paste a Demiand access token to refresh
  the DP map of the model.

## Entities

Entities are created dynamically from the device profile. Every drawer (the main one
and any additional drawers) gets its own set; additional drawers use the `{drawer}`
placeholder in entity names.

| Platform | Entity | Description |
| --- | --- | --- |
| `switch` | Power | Standby power (`switchIds`). |
| `switch` | Cooking | Starts and stops cooking (`startIds`). Turning it on powers the device on and resumes from pause first if needed. |
| `switch` | Pause | On while cooking is paused (`pauseIds`). |
| `number` | Temperature | Target temperature (`cookingTemperature`), °C. Min/max follow the selected mode restrictions when available. |
| `number` | Cooking time | Cooking time in minutes (`cookingTime`). |
| `select` | Mode | Cooking program (`modeIds`), options come from the device settings and are shown as readable labels (for example `Chicken wings`). |
| `select` | Fan speed | Only for models that report a fan speed DP. |
| `sensor` | Status | Device status string (for example `standby`, `cooking`). |
| `sensor` | Remaining time | Remaining (or configured) cooking time in minutes. |
| `sensor` | Current temperature | Only for models that report a current temperature DP. |
| `binary_sensor` | Door or drawer open | Door/drawer/fault flag (`customFunctions.doorOpen`). Other custom functions become problem sensors. |
| `switch` | Extra functions | Boolean functions from `functions[]` (for example preheat), when the model provides them. |

### How data is updated

The integration polls the air fryer over the local network using a
`DataUpdateCoordinator`. The default interval is 15 seconds and can be changed in the
options (5–300 seconds). Commands are sent immediately as Tuya DP writes; the state is
refreshed right after a command and once more about a second later so slower device
transitions are picked up. Entities become unavailable when the device cannot be
reached and recover automatically on the next successful poll. Logs report a lost
connection once and once when it recovers.

Device behaviour worth knowing:

- Powering the fryer on resets the mode, temperature and time to the defaults of the
  current mode (for example DIY, 200 °C, 10 minutes). The same happens when the mode
  is changed. When cooking is started from standby, the integration powers the device
  on and then re-applies the mode, temperature and time that were selected in Home
  Assistant before starting.
- Starting is rejected (and the power is switched off again by the device) while the
  door or basket is not properly closed. In that case the Cooking switch reports an
  error and the Door or drawer open sensor shows the state of the interlock.
- Stopping cooking keeps the power on and resets the time and temperature to the mode
  defaults.

## Use cases and automation examples

Start cooking with the selected mode, temperature and time:

```yaml
action:
  - action: select.select_option
    target:
      entity_id: select.air_fryer_mode
    data:
      option: Chicken wings
  - action: number.set_value
    target:
      entity_id: number.air_fryer_temperature
    data:
      value: 180
  - action: number.set_value
    target:
      entity_id: number.air_fryer_cooking_time
    data:
      value: 25
  - action: switch.turn_on
    target:
      entity_id: switch.air_fryer_cooking
```

Select the mode first: changing the mode resets temperature and time to the mode
defaults. Turning on **Cooking** powers the fryer on if needed, restores the selected
mode, temperature and time, and starts the program.

Notify when cooking has finished (the status leaves `cooking`):

```yaml
trigger:
  - platform: state
    entity_id: sensor.air_fryer_status
    from: cooking
action:
  - action: notify.notify
    data:
      message: "The air fryer has finished cooking"
```

Pause and resume:

```yaml
action:
  - action: switch.turn_on
    target:
      entity_id: switch.air_fryer_pause
  # resume
  - action: switch.turn_off
    target:
      entity_id: switch.air_fryer_pause
```

## Known limitations

- **The local key must be entered manually.** Demiand does not return it through its
  HTTP API; it is read once from the official app logcat. It changes after re-pairing.
- **Cloud is required during setup** (unless you use manual setup with a local key).
  Recipes, smart programs and firmware updates from the Demiand app are not exposed.
- **One local TCP connection.** Tuya devices accept a single LAN connection, so avoid
  keeping other local tools connected at the same time. The Demiand cloud channel
  (mobile app over the internet) is not affected.
- **Automatic discovery works on the same L2 network only.** In VLAN-separated or
  container bridge networks, enter the IP address manually.
- **The Demiand mobile API is unofficial.** Endpoints, error codes and headers were
  recovered from the mobile app; a future app or backend update may require changes.
- **No passive discovery flow** (SSDP/zeroconf/DHCP): air fryers are discovered on the
  local network inside the setup flow, because there is no passive discovery protocol
  that identifies Demiand fryers.
- **Pause is exposed as a switch** (`on` = paused) because Home Assistant has no
  dedicated pause entity.
- **No custom actions, conditions or triggers** are registered by this integration.

## Troubleshooting

- **"Cannot connect to the air fryer"** — make sure Home Assistant and the fryer are on
  the same network, TCP port 6668 is open and the IP address is correct. Try
  reconfiguring the entry and entering the IP manually.
- **"The air fryer rejected the local key or protocol version"** — check that the local
  key is exactly 16 characters and current (it changes after re-pairing), and try
  another protocol version (3.3, 3.4, 3.5) in the reconfigure flow. The key is only
  requested when LAN discovery confirms that the air fryer is reachable at its
  configured address and rejects the key: an unplugged or powered-off air fryer just
  makes the entities unavailable. If a reauthentication prompt was created earlier,
  dismiss it once; if the air fryer got a new IP address after being plugged back in,
  use **Reconfigure** to update the address.
- **"The air fryer did not start" / the power turns off right after turning on** — the
  device keeps the power off and rejects start while the door or basket is not
  properly closed. Seat the basket and close the door. If it still fails (and the Door
  or drawer open sensor shows closed), power-cycle the fryer with the touch buttons or
  pull out the basket and reinsert it — this clears the device state and normal
  operation resumes.
- **Temperature or time change by themselves after selecting a mode or turning the
  power on** — the device resets them to the defaults of the active mode. Set the mode
  first, then temperature and time, then start cooking.
- **The device is not found during setup** — UDP broadcast (ports 6666, 6667, 7000) may
  be blocked. With Docker use `network_mode: host`, or enter the IP address and
  protocol version manually. The protocol version can also be read from the
  integration debug logs.
- **The Demiand login does not send a code** — wait before requesting another code
  (`rate_limited` means the daily limit is reached); check that the phone number is in
  international format or the email matches the account.
- **Enable debug logging** for `custom_components.demiand_air_fryer` and `tinytuya` to
  see LAN discovery and protocol details.

## Removal

1. Go to **Settings → Devices & services → Demiand Air Fryer**.
2. Open the three-dot menu and choose **Delete**.
3. Remove the `custom_components/demiand_air_fryer` folder if you installed it manually
   or uninstall it in HACS.

## Documentation

Technical documentation lives in [docs/](docs/README.md):

- [Architecture](docs/architecture.md) — modules, config entry, coordinator, entities,
  logging policy and testing.
- [Demiand cloud API](docs/demiand-cloud-api.md) — endpoints, auth, tokens (and why no
  token refresh is needed), device settings and error codes.
- [Tuya LAN protocol](docs/tuya-lan-protocol.md) — discovery, local control, DP map,
  command sequences and observed device behaviour.
- [Local key research](docs/local-key-research.md) — why the local key is entered
  manually.

## Development

See [AGENTS.md](AGENTS.md) for the conventions and the full list of checks. Quick start:

```bash
uv sync                 # Python 3.14 + Home Assistant 2026.12 test environment
uv run pytest -q        # tests with coverage (>= 95% required)
./scripts/check.sh      # ruff, mypy (strict), codespell, pytest
./scripts/install_hooks.sh  # pre-commit + pre-push git hooks
```

## License

[MIT](LICENSE)
