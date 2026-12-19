"""Device profile: DP map, modes and ranges parsed from Demiand settings.

The Demiand mobile app does not hardcode DP numbers. They are downloaded from
`/demiand-mobile/v3/tuya/getDeviceSettings` and differ between models. This
module turns that response into a small, serializable profile that is stored
in the config entry, so the integration works with any Demiand air fryer.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Self

DEFAULT_DOOR_VALUE = "1"


class ProfileError(ValueError):
    """Raised when device settings cannot be parsed."""


def _to_ids(value: Any) -> tuple[int, ...]:
    """Flatten DP identifiers from an int, a list or an `{ids: [...]}` object."""
    if value is None or isinstance(value, bool):
        return ()
    if isinstance(value, int):
        return (value,)
    if isinstance(value, str):
        try:
            return (int(value),)
        except ValueError:
            return ()
    if isinstance(value, Mapping):
        for key in ("ids", "id", "dpId", "dp_id"):
            if key in value:
                return _to_ids(value[key])
        return ()
    if isinstance(value, Iterable):
        result: list[int] = []
        for item in value:
            for dp_id in _to_ids(item):
                if dp_id not in result:
                    result.append(dp_id)
        return tuple(result)
    return ()


def _to_number(value: Any) -> float | None:
    """Convert a JSON number to float, ignoring bools and junk."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _to_int(value: Any, default: int = 0) -> int:
    """Convert a JSON value to int."""
    number = _to_number(value)
    return int(number) if number is not None else default


def _to_str(value: Any) -> str | None:
    """Convert a non-empty scalar to string."""
    if value is None or isinstance(value, (Mapping, list, tuple)):
        return None
    text = str(value).strip()
    return text or None


@dataclass(frozen=True, slots=True)
class RangeProfile:
    """A numeric DP range (`cookingTemperature`, `cookingTime`, ...)."""

    ids: tuple[int, ...] = ()
    min: float | None = None
    max: float | None = None
    step: float | None = None
    scale: int = 0
    unit: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dict."""
        return {
            "ids": list(self.ids),
            "min": self.min,
            "max": self.max,
            "step": self.step,
            "scale": self.scale,
            "unit": self.unit,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Deserialize from a dict."""
        return cls(
            ids=_to_ids(data.get("ids")),
            min=_to_number(data.get("min")),
            max=_to_number(data.get("max")),
            step=_to_number(data.get("step")),
            scale=_to_int(data.get("scale")),
            unit=_to_str(data.get("unit")),
        )


@dataclass(frozen=True, slots=True)
class ModeProfile:
    """A cooking program (`modes[]`)."""

    name: str
    text: str | None = None
    min_time: float | None = None
    max_time: float | None = None
    min_temperature: float | None = None
    max_temperature: float | None = None
    default_time: float | None = None
    default_temperature: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dict."""
        return {
            "name": self.name,
            "text": self.text,
            "min_time": self.min_time,
            "max_time": self.max_time,
            "min_temperature": self.min_temperature,
            "max_temperature": self.max_temperature,
            "default_time": self.default_time,
            "default_temperature": self.default_temperature,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Deserialize from a dict."""
        return cls(
            name=str(data["name"]),
            text=_to_str(data.get("text")),
            min_time=_to_number(data.get("min_time")),
            max_time=_to_number(data.get("max_time")),
            min_temperature=_to_number(data.get("min_temperature")),
            max_temperature=_to_number(data.get("max_temperature")),
            default_time=_to_number(data.get("default_time")),
            default_temperature=_to_number(data.get("default_temperature")),
        )


@dataclass(frozen=True, slots=True)
class FunctionProfile:
    """An extra boolean function exposed as a switch (`functions[]`)."""

    name: str
    ids: tuple[int, ...]
    text: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dict."""
        return {"name": self.name, "ids": list(self.ids), "text": self.text}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Deserialize from a dict."""
        return cls(
            name=str(data["name"]),
            ids=_to_ids(data.get("ids")),
            text=_to_str(data.get("text")),
        )


@dataclass(frozen=True, slots=True)
class CustomFunctionProfile:
    """A custom function (`customFunctions.doorOpen`, ...)."""

    key: str
    ids: tuple[int, ...]
    name: str | None = None
    value: tuple[str, ...] = (DEFAULT_DOOR_VALUE,)
    state_key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dict."""
        return {
            "key": self.key,
            "ids": list(self.ids),
            "name": self.name,
            "value": list(self.value),
            "state_key": self.state_key,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Deserialize from a dict."""
        raw_value = data.get("value")
        if isinstance(raw_value, list):
            values = tuple(str(item) for item in raw_value)
        elif raw_value is None:
            values = (DEFAULT_DOOR_VALUE,)
        else:
            values = (str(raw_value),)
        return cls(
            key=str(data["key"]),
            ids=_to_ids(data.get("ids")),
            name=_to_str(data.get("name")),
            value=values,
            state_key=_to_str(data.get("state_key")),
        )


@dataclass(frozen=True, slots=True)
class FanSpeedProfile:
    """Fan speed selector (`fanSpeed` + `fanSpeedSettings`)."""

    ids: tuple[int, ...]
    values: tuple[int | str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dict."""
        return {"ids": list(self.ids), "values": list(self.values)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Deserialize from a dict."""
        raw_values = data.get("values") or []
        values: list[int | str] = []
        for item in raw_values:
            if isinstance(item, bool):
                values.append(str(item))
            elif isinstance(item, (int, str)):
                values.append(item)
            else:
                values.append(str(item))
        return cls(ids=_to_ids(data.get("ids")), values=tuple(values))


@dataclass(frozen=True, slots=True)
class DrawerProfile:
    """One cooking drawer (the main one or an additional one)."""

    id: str
    name: str | None = None
    modes: tuple[ModeProfile, ...] = ()
    switch_ids: tuple[int, ...] = ()
    start_ids: tuple[int, ...] = ()
    pause_ids: tuple[int, ...] = ()
    status_ids: tuple[int, ...] = ()
    mode_ids: tuple[int, ...] = ()
    temperature: RangeProfile = field(default_factory=RangeProfile)
    time: RangeProfile = field(default_factory=RangeProfile)
    remaining_time: RangeProfile = field(default_factory=RangeProfile)
    current_temperature: RangeProfile | None = None
    functions: tuple[FunctionProfile, ...] = ()
    custom_functions: tuple[CustomFunctionProfile, ...] = ()
    fan_speed: FanSpeedProfile | None = None

    @property
    def is_main(self) -> bool:
        """Return True for the main drawer."""
        return self.id == "main"

    def mode_by_name(self, name: str) -> ModeProfile | None:
        """Return the mode profile with the given DP value."""
        for mode in self.modes:
            if mode.name == name:
                return mode
        return None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dict."""
        return {
            "id": self.id,
            "name": self.name,
            "modes": [mode.to_dict() for mode in self.modes],
            "switch_ids": list(self.switch_ids),
            "start_ids": list(self.start_ids),
            "pause_ids": list(self.pause_ids),
            "status_ids": list(self.status_ids),
            "mode_ids": list(self.mode_ids),
            "temperature": self.temperature.to_dict(),
            "time": self.time.to_dict(),
            "remaining_time": self.remaining_time.to_dict(),
            "current_temperature": (
                self.current_temperature.to_dict()
                if self.current_temperature is not None
                else None
            ),
            "functions": [function.to_dict() for function in self.functions],
            "custom_functions": [
                function.to_dict() for function in self.custom_functions
            ],
            "fan_speed": (
                self.fan_speed.to_dict() if self.fan_speed is not None else None
            ),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Deserialize from a dict."""
        current = data.get("current_temperature")
        fan_speed = data.get("fan_speed")
        return cls(
            id=str(data["id"]),
            name=_to_str(data.get("name")),
            modes=tuple(
                ModeProfile.from_dict(item) for item in data.get("modes") or []
            ),
            switch_ids=_to_ids(data.get("switch_ids")),
            start_ids=_to_ids(data.get("start_ids")),
            pause_ids=_to_ids(data.get("pause_ids")),
            status_ids=_to_ids(data.get("status_ids")),
            mode_ids=_to_ids(data.get("mode_ids")),
            temperature=RangeProfile.from_dict(data.get("temperature") or {}),
            time=RangeProfile.from_dict(data.get("time") or {}),
            remaining_time=RangeProfile.from_dict(data.get("remaining_time") or {}),
            current_temperature=(
                RangeProfile.from_dict(current)
                if isinstance(current, Mapping)
                else None
            ),
            functions=tuple(
                FunctionProfile.from_dict(item) for item in data.get("functions") or []
            ),
            custom_functions=tuple(
                CustomFunctionProfile.from_dict(item)
                for item in data.get("custom_functions") or []
            ),
            fan_speed=(
                FanSpeedProfile.from_dict(fan_speed)
                if isinstance(fan_speed, Mapping)
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class DeviceProfile:
    """Everything the integration needs to know about a grill model."""

    drawers: tuple[DrawerProfile, ...]
    firmware_version: str | None = None
    use_remaining_time: bool = False
    is_default: bool = False

    @property
    def main_drawer(self) -> DrawerProfile:
        """Return the main drawer."""
        return self.drawers[0]

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-compatible dict."""
        return {
            "drawers": [drawer.to_dict() for drawer in self.drawers],
            "firmware_version": self.firmware_version,
            "use_remaining_time": self.use_remaining_time,
            "is_default": self.is_default,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Deserialize from a dict."""
        drawers = tuple(
            DrawerProfile.from_dict(item) for item in data.get("drawers") or []
        )
        if not drawers:
            raise ProfileError("profile has no drawers")
        return cls(
            drawers=drawers,
            firmware_version=_to_str(data.get("firmware_version")),
            use_remaining_time=bool(data.get("use_remaining_time")),
            is_default=bool(data.get("is_default")),
        )


def _parse_range(value: Any) -> RangeProfile:
    """Parse a range object (`{ids, min, max, step, scale, unit}`)."""
    if isinstance(value, Mapping):
        return RangeProfile(
            ids=_to_ids(value.get("ids")),
            min=_to_number(value.get("min")),
            max=_to_number(value.get("max")),
            step=_to_number(value.get("step")),
            scale=_to_int(value.get("scale")),
            unit=_to_str(value.get("unit")),
        )
    return RangeProfile(ids=_to_ids(value))


def _parse_mode(raw: Any) -> ModeProfile | None:
    """Parse a single mode entry."""
    if not isinstance(raw, Mapping):
        return None
    name = _to_str(raw.get("name"))
    if not name:
        return None
    restrictions = raw.get("modeRestrictions")
    if not isinstance(restrictions, Mapping):
        restrictions = {}
    return ModeProfile(
        name=name,
        text=_to_str(raw.get("text")),
        min_time=_to_number(restrictions.get("minTime")),
        max_time=_to_number(restrictions.get("maxTime")),
        min_temperature=_to_number(restrictions.get("minTemperature")),
        max_temperature=_to_number(restrictions.get("maxTemperature")),
        default_time=_to_number(restrictions.get("defaultTime")),
        default_temperature=_to_number(restrictions.get("defaultTemperature")),
    )


def _parse_functions(raw: Any) -> tuple[FunctionProfile, ...]:
    """Parse the `functions[]` list."""
    if not isinstance(raw, list):
        return ()
    functions: list[FunctionProfile] = []
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        ids = _to_ids(item.get("ids"))
        name = _to_str(item.get("name"))
        if not ids or not name:
            continue
        functions.append(
            FunctionProfile(name=name, ids=ids, text=_to_str(item.get("text")))
        )
    return tuple(functions)


def _parse_custom_functions(raw: Any) -> tuple[CustomFunctionProfile, ...]:
    """Parse the `customFunctions` mapping."""
    if not isinstance(raw, Mapping):
        return ()
    functions: list[CustomFunctionProfile] = []
    for key, item in raw.items():
        if not isinstance(item, Mapping):
            continue
        ids = _to_ids(item.get("ids"))
        if not ids:
            continue
        raw_value = item.get("value")
        if isinstance(raw_value, list):
            values = tuple(str(value) for value in raw_value) or (DEFAULT_DOOR_VALUE,)
        elif raw_value is None:
            values = (DEFAULT_DOOR_VALUE,)
        else:
            values = (str(raw_value),)
        functions.append(
            CustomFunctionProfile(
                key=str(key),
                ids=ids,
                name=_to_str(item.get("name")),
                value=values,
                state_key=_to_str(item.get("stateKey")),
            )
        )
    return tuple(functions)


def _parse_fan_speed(raw_fan: Any, raw_settings: Any) -> FanSpeedProfile | None:
    """Parse `fanSpeed` and `fanSpeedSettings` into a selector profile."""
    if not isinstance(raw_fan, Mapping):
        return None
    ids = _to_ids(raw_fan.get("ids"))
    if not ids:
        return None
    raw_values: list[Any] = []
    if isinstance(raw_fan.get("values"), list):
        raw_values = list(raw_fan["values"])
    elif isinstance(raw_settings, Mapping) and isinstance(
        raw_settings.get("fanSpeeds"), list
    ):
        raw_values = list(raw_settings["fanSpeeds"])
    values: list[int | str] = []
    for item in raw_values:
        if isinstance(item, Mapping):
            candidate = item.get("value", item.get("id", item.get("name")))
        else:
            candidate = item
        if candidate is None or isinstance(candidate, (Mapping, list, bool)):
            continue
        if isinstance(candidate, (int, str)):
            values.append(candidate)
    if not values:
        return None
    return FanSpeedProfile(ids=ids, values=tuple(values))


def _parse_drawer(
    raw: Mapping[str, Any], drawer_id: str, name: str | None
) -> DrawerProfile:
    """Parse one drawer block."""
    modes = tuple(
        mode
        for item in raw.get("modes") or []
        if (mode := _parse_mode(item)) is not None
    )
    temperature = _parse_range(
        raw.get("cookingTemperature") or raw.get("temperatureIds")
    )
    time_range = _parse_range(raw.get("cookingTime") or raw.get("timeIds"))
    remaining = _parse_range(
        raw.get("remainingCookingTime") or raw.get("remainingTimeIds")
    )
    if not remaining.ids:
        remaining = time_range
    current_raw = raw.get("currentTemperature")
    current_temperature = _parse_range(current_raw) if current_raw else None
    if current_temperature is not None and not current_temperature.ids:
        current_temperature = None

    return DrawerProfile(
        id=drawer_id,
        name=name,
        modes=modes,
        switch_ids=_to_ids(raw.get("switchIds")),
        start_ids=_to_ids(raw.get("startIds")),
        pause_ids=_to_ids(raw.get("pauseIds")),
        status_ids=_to_ids(raw.get("statusIds")),
        mode_ids=_to_ids(raw.get("modeIds")),
        temperature=temperature,
        time=time_range,
        remaining_time=remaining,
        current_temperature=current_temperature,
        functions=_parse_functions(raw.get("functions")),
        custom_functions=_parse_custom_functions(raw.get("customFunctions")),
        fan_speed=_parse_fan_speed(raw.get("fanSpeed"), raw.get("fanSpeedSettings")),
    )


def parse_settings(data: Mapping[str, Any]) -> DeviceProfile:
    """Parse the `data` block of `/v3/tuya/getDeviceSettings`."""
    main_raw = data.get("mainDrawer")
    if not isinstance(main_raw, Mapping):
        raise ProfileError("mainDrawer is missing in device settings")

    advanced = main_raw.get("advancedSettings")
    if not isinstance(advanced, Mapping):
        advanced = {}
    drawers_names = advanced.get("drawersName")
    if not isinstance(drawers_names, list):
        drawers_names = []

    drawers: list[DrawerProfile] = [_parse_drawer(main_raw, "main", None)]
    additional = data.get("additionalDrawers")
    if isinstance(additional, list):
        for index, extra in enumerate(additional):
            if not isinstance(extra, Mapping):
                continue
            drawer_id = _to_str(extra.get("id")) or f"drawer_{index + 1}"
            if drawer_id == "main":
                drawer_id = f"drawer_{index + 1}"
            name = None
            if index < len(drawers_names):
                name = _to_str(drawers_names[index])
            drawers.append(_parse_drawer(extra, drawer_id, name))

    firmware = main_raw.get("firmwareVersion")
    if isinstance(firmware, Mapping):
        firmware = firmware.get("version", firmware.get("name"))
    firmware_version = _to_str(firmware)

    return DeviceProfile(
        drawers=tuple(drawers),
        firmware_version=firmware_version,
        use_remaining_time=bool(advanced.get("isUseRemainingTime")),
    )


# Human-readable labels for the cooking modes used by Demiand air fryers. The
# keys are the raw mode values reported by the device (DP values) and by the
# Demiand settings; the values are shown in Home Assistant.
MODE_LABELS: dict[str, str] = {
    "DIY": "DIY",
    "Warm_up": "Warm up",
    "Frech_Fries": "French fries",
    "Cake": "Cake",
    "Cheesecakes": "Cheesecakes",
    "Thawing_function": "Thawing",
    "Cutlets": "Cutlets",
    "Chicken_wings": "Chicken wings",
    "Fish": "Fish",
    "Shrimp": "Shrimp",
    "Steak": "Steak",
    "Vegetable": "Vegetables",
}

# Mode names observed on Demiand air fryers with the default DP layout.
DEFAULT_MODES: tuple[tuple[str, str], ...] = tuple(MODE_LABELS.items())


def mode_label(mode: ModeProfile) -> str:
    """Return the Home Assistant label for a cooking mode.

    Known Demiand modes get a fixed English label (fixing typos such as
    ``Frech_Fries``). Unknown modes fall back to the localized text from the
    device settings and finally to the raw DP value.
    """
    return MODE_LABELS.get(mode.name) or mode.text or mode.name


def default_profile() -> DeviceProfile:
    """Return the built-in DP layout used when Demiand settings are unavailable.

    It matches Demiand air fryers with the common layout (power DP 1, start
    DP 2, mode DP 3, status DP 5, temperature DP 6, time DP 9, door/fault DP 12,
    pause DP 13). Prefer `parse_settings()` when a Demiand access token is
    available, because other models may use different DP numbers.
    """
    modes = tuple(
        ModeProfile(
            name=name,
            text=text,
            min_time=1.0,
            max_time=1440.0,
            min_temperature=30.0,
            max_temperature=200.0,
            default_time=10.0 if name == "DIY" else None,
            default_temperature=200.0 if name == "DIY" else None,
        )
        for name, text in DEFAULT_MODES
    )
    time_range = RangeProfile(ids=(9,), min=1.0, max=1440.0, step=1.0, unit="min")
    drawer = DrawerProfile(
        id="main",
        modes=modes,
        switch_ids=(1,),
        start_ids=(2,),
        pause_ids=(13,),
        status_ids=(5,),
        mode_ids=(3,),
        temperature=RangeProfile(ids=(6,), min=30.0, max=200.0, step=5.0, unit="℃"),
        time=time_range,
        remaining_time=time_range,
        custom_functions=(
            CustomFunctionProfile(
                key="doorOpen",
                ids=(12,),
                name="fault",
                value=(DEFAULT_DOOR_VALUE,),
            ),
        ),
    )
    return DeviceProfile(drawers=(drawer,), is_default=True)
