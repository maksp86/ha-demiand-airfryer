# Tuya LAN protocol and device behaviour

Local control uses the Tuya LAN protocol implemented by
[TinyTuya](https://github.com/jasonacox/tinytuya) (`tinytuya==1.22.0`). This document
describes how the integration talks to the air fryer over the local network and the
device behaviour that the command logic accounts for.

## Transport

| Aspect | Value |
| --- | --- |
| Discovery | UDP broadcast on ports 6666, 6667, 7000 (TinyTuya `deviceScan`) |
| Control | TCP port 6668 |
| Protocol versions | 3.1, 3.2, 3.3, 3.4, 3.5 (supported by TinyTuya; Demiand devices observed on 3.5) |
| Encryption | AES with the per-device 16-character `localKey`; 3.4+ negotiate a session key |
| Connections | The device accepts **one** TCP connection at a time |

The integration creates a fresh TinyTuya `Device` per operation sequence with
`persist=False`, `connection_timeout=5`, `connection_retry_limit=1` and
`connection_retry_delay=0`: every poll or command opens a connection, exchanges one
request/response and closes it. All access is serialized by an `asyncio.Lock` in the
coordinator, and blocking TinyTuya calls run in the executor
(`hass.async_add_executor_job`), never on the event loop.

Because discovery relies on UDP broadcast, Home Assistant must share the L2 network
with the fryer. In Docker use `network_mode: host` (or a macvlan network); otherwise
enter the IP address manually during setup.

## Discovery

`local.discover_devices(timeout)` calls
`tinytuya.deviceScan(False, timeout, color=False, poll=False)` and normalizes the
result into `DiscoveredDevice(device_id, host, product_key, version)`. The scan is
used:

- in the manual setup flow, to offer discovered devices (or prefill address/version);
- in the Demiand login flow, to find the selected device's address automatically;
- as a fallback when the manual form is submitted with an empty host.

If the scan returns nothing (blocked broadcast, other subnet), the flow asks for the
IP address and protocol version manually.

## Data points (DPs)

DP numbers are not hardcoded: they come from the Demiand device settings
(`profile.py`). The common layout of Demiand air fryers is:

| DP | Profile field | Type | Meaning |
| --- | --- | --- | --- |
| 1 | `switchIds` | bool | Power / standby |
| 2 | `startIds` | bool | Cooking program running (start/stop) |
| 3 | `modeIds` | string | Cooking mode (`DIY`, `Warm_up`, `Fish`, ...) |
| 5 | `statusIds` | string | Status (`standby`, `cooking`, ...) |
| 6 | `cookingTemperature` | int | Target temperature, °C |
| 9 | `cookingTime` / `remainingCookingTime` | int | Set time / remaining time, minutes |
| 12 | `customFunctions.doorOpen` | int | Door or basket interlock (`1` = open/fault) |
| 13 | `pauseIds` | bool | Paused |

Models may add `currentTemperature`, `functions[]`, `customFunctions` and
`fanSpeed`; the profile parser and platforms create entities for them when present.

Numeric ranges carry `min`, `max`, `step` and `scale` (decimal places). Values are
sent to the device as `round(value * 10**scale)` and decoded with the inverse.

## Commands

Every write is a Tuya control frame containing one DP:

```text
power on/off        {switch_dp: true|false}
start/stop          {start_dp: true|false}
pause/resume        {pause_dp: true|false}
mode                {mode_dp: "Fish"}
temperature         {temperature_dp: 180}
time                {time_dp: 25}
function            {function_dp: true|false}
```

A multi-DP control frame is **not** used for critical sequences: on Demiand firmware a
combined frame such as `{1: true, 2: true}` (power + start) is acknowledged but
ignored. The coordinator sends one DP per frame.

### Start sequence

`coordinator.async_set_cooking(drawer, True)` mirrors the mobile app and device
requirements:

1. If paused (`pauseIds` true), send pause = `false`.
2. If power is off (`switchIds` false):
   - send power = `true`;
   - wait `POWER_ON_SETTLE_DELAY` (0.4 s) and refresh, because the device resets mode,
     temperature and time to the mode defaults right after powering on;
   - re-apply the desired mode, temperature and time that were selected in Home
     Assistant before starting (one DP per frame, skipped when the device already
     reports the same value).
3. Send start = `true`.
4. If the start DP is not active after the refresh, wait `START_SETTLE_DELAY` (0.6 s),
   refresh again and, if it is still not running, raise the translated `start_failed`
   error.

### Other commands

- **Stop**: start = `false`. The device keeps the power on and resets time and
  temperature to the mode defaults.
- **Pause / resume**: pause = `true` / `false`. The status stays `cooking` while
  paused and the start DP stays `true`.
- **Mode**: sends the mode name. The device applies the mode's default temperature and
  time; set the mode first, then temperature and time.
- **Temperature / time**: raw integer DPs. Values changed while the power is off are
  kept by the device until the next power on or mode change.
- **Extra functions / fan speed**: sent when the profile provides the DPs.

### Refreshing after commands

`async_send_dps()` sends the DP, applies an optimistic update, refreshes the state
immediately and schedules one delayed refresh (`SETTLE_REFRESH_DELAY`, 1 s) to catch
slow transitions (for example `standby` → `cooking` or the transient state after
stop). The delayed refresh is cancelled in `async_shutdown()`.

## Observed device behaviour

Verified on real Demiand air fryers over the LAN:

- **Power on and mode changes reset parameters.** Turning the power on resets mode,
  temperature and time to defaults (for example `DIY`, 200 °C, 10 min); selecting a
  mode applies that mode's default temperature and time. The integration compensates
  for this in the start sequence described above.
- **Door / basket interlock.** When the door or basket is not closed, the device
  reports `DP 12 = 1`, rejects start and reverts power off; power on is still accepted.
  Opening and closing the door can also switch the power/light on and off by itself.
- **Start rejection without an interlock flag.** The device can end up in a state
  where it acknowledges power on but switches the power off again within a fraction of
  a second and ignores start, while `DP 12` still reports `0`. A power cycle with the
  touch buttons or pulling out and reinserting the basket restores normal operation.
  The integration reports this as the `start_failed` error with a hint to do so.
- **Single TCP connection.** While another local client holds a connection, new
  connections may fail. Cloud control from the mobile app is not affected.
- **Transient values.** Right after stop, some DPs briefly report `null` before the
  device settles to `standby` with defaults; the delayed refresh picks up the settled
  state.
- **Local key rotation.** The local key changes after a reset or re-pairing; the
  device then rejects LAN frames (TinyTuya error 904/914) and Home Assistant starts
  the reauthentication flow.

## Error mapping

TinyTuya returns error dictionaries instead of exceptions. `local.py` converts them:

| TinyTuya error | Exception | Effect |
| --- | --- | --- |
| `Err` 904 (`ERR_PAYLOAD`), 914 (`ERR_KEY_OR_VER`) | `LocalAuthError` | Confirmed before reauthentication, see below. |
| Any other `Err` (901 connect, 902 timeout, 905 offline, ...) or a socket exception | `LocalConnectionError` | Coordinator raises `UpdateFailedUnreachable` → entities become unavailable, logged at **info** level once. |
| Invalid / empty response | `LocalConnectionError` | Same as above. |

### Auth errors are confirmed before reauthentication

TinyTuya reports a failed session-key handshake (for example while the air fryer is
booting, or when a foreign host answers on the configured IP) and undecodable payloads
as `904`/`914` key errors. When the air fryer is unplugged and its DHCP lease is reused
by another device, the configured IP can be answered by that device, which would look
exactly like a rejected local key.

The coordinator therefore treats `904`/`914` as an authentication failure only after:

1. **One retry** after `AUTH_RETRY_DELAY` (0.5 s) — a transient handshake glitch on a
   reachable device recovers silently.
2. **LAN discovery confirmation** (`is_device_at_host()` in `local.py`) — a UDP scan
   must find our `device_id` at the configured host (an IP, or a hostname resolving to
   it). Only then the coordinator raises `ConfigEntryAuthFailed` and Home Assistant
   starts the reauthentication flow.

If the device is not found at the configured host, the error is treated as
`UpdateFailedUnreachable`: entities become unavailable, the event is logged at **info**
level, and no local key is requested. Commands use the same logic: an unconfirmed
auth-like error raises `cannot_connect` instead of `invalid_local_key`.

During setup, `validate_local()` maps `LocalAuthError` to the form error `invalid_auth`
(wrong local key or protocol version) and `LocalConnectionError` to `cannot_connect`.
