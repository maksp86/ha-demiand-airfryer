# Documentation

Technical documentation for the **Demiand Air Fryer** Home Assistant integration
(`demiand_air_fryer`). User-facing setup and usage instructions are in
[README.md](../README.md) and [README_RU.md](../README_RU.md).

| Document | Contents |
| --- | --- |
| [architecture.md](architecture.md) | Integration structure, config entry, config flow, coordinator, entities, logging policy, testing and extension points. |
| [demiand-cloud-api.md](demiand-cloud-api.md) | Demiand cloud API used during setup: headers, auth flows, session tokens and refresh, device list, device settings (DP map), error codes. |
| [tuya-lan-protocol.md](tuya-lan-protocol.md) | Local Tuya LAN protocol: discovery, TCP control, DP semantics, command sequences, observed device behaviour and error mapping. |
| [local-key-research.md](local-key-research.md) | Why the local key cannot be obtained automatically and how the official app gets it. |

## Quick facts

- **Domain:** `demiand_air_fryer`, IoT class `local_polling`, one config entry per air
  fryer, unique id = Tuya device id (`gwId`).
- **Cloud:** only in config/reauth/reconfigure flows; the access token lives for
  604800 seconds and is never stored, so no token refresh is needed.
- **Local:** TinyTuya 1.22.0, TCP 6668, polling every 15 seconds by default
  (configurable 5–300 s), commands sent as single-DP control frames.
- **Local key:** 16 characters, entered manually once, stored in the config entry and
  redacted in diagnostics; changes after re-pairing trigger reauthentication.
