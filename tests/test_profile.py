"""Tests for the device profile parser."""

from typing import Any

import pytest

from custom_components.demiand_air_fryer.profile import (
    CustomFunctionProfile,
    DeviceProfile,
    FanSpeedProfile,
    ModeProfile,
    ProfileError,
    RangeProfile,
    default_profile,
    mode_label,
    parse_settings,
)
from pytest_homeassistant.common import load_json_object_fixture

from .conftest import TEST_DEVICE_ID


def test_parse_live_settings_fixture() -> None:
    """The captured getDeviceSettings response is parsed completely."""
    data: dict[str, Any] = load_json_object_fixture("settings.json")
    profile = parse_settings(data)

    assert profile.is_default is False
    assert profile.firmware_version is None
    assert profile.use_remaining_time is False
    assert len(profile.drawers) == 1

    drawer = profile.main_drawer
    assert drawer.id == "main"
    assert drawer.is_main is True
    assert drawer.name is None
    assert drawer.switch_ids == (1,)
    assert drawer.start_ids == (2,)
    assert drawer.pause_ids == (13,)
    assert drawer.status_ids == (5,)
    assert drawer.mode_ids == (3,)
    assert drawer.temperature.ids == (6,)
    assert drawer.temperature.min == 30.0
    assert drawer.temperature.max == 200.0
    assert drawer.temperature.step == 5.0
    assert drawer.temperature.unit == "℃"
    assert drawer.temperature.scale == 0
    assert drawer.time.ids == (9,)
    assert drawer.time.min == 1.0
    assert drawer.time.max == 1440.0
    assert drawer.remaining_time.ids == (9,)
    assert drawer.current_temperature is None
    assert drawer.functions == ()
    assert drawer.fan_speed is None

    assert [mode.name for mode in drawer.modes] == [
        "DIY",
        "Warm_up",
        "Frech_Fries",
        "Cake",
        "Cheesecakes",
        "Thawing_function",
        "Cutlets",
        "Chicken_wings",
        "Fish",
        "Shrimp",
        "Steak",
        "Vegetable",
    ]
    diy = drawer.mode_by_name("DIY")
    assert diy is not None
    assert diy.text == "Свой режим"
    assert diy.min_time == 1.0
    assert diy.max_time == 1440.0
    assert diy.min_temperature == 30.0
    assert diy.max_temperature == 200.0
    assert diy.default_time == 10.0
    assert diy.default_temperature == 200.0
    assert drawer.mode_by_name("missing") is None

    assert len(drawer.custom_functions) == 1
    door = drawer.custom_functions[0]
    assert door.key == "doorOpen"
    assert door.ids == (12,)
    assert door.name == "fault"
    assert door.value == ("1",)


def test_profile_roundtrip() -> None:
    """A parsed profile survives serialization to the config entry."""
    data: dict[str, Any] = load_json_object_fixture("settings.json")
    profile = parse_settings(data)

    restored = DeviceProfile.from_dict(profile.to_dict())
    assert restored == profile
    assert restored.to_dict() == profile.to_dict()


def _extended_settings() -> dict[str, Any]:
    """Return a synthetic multi-drawer settings response."""
    return {
        "mainDrawer": {
            "id": "main",
            "switchIds": [1],
            "startIds": [2],
            "pauseIds": [],
            "statusIds": [5],
            "modeIds": [3],
            "temperatureIds": [6],
            "timeIds": [9],
            "remainingTimeIds": [9],
            "currentTemperature": {
                "ids": [17],
                "min": 0,
                "max": 300,
                "scale": 1,
                "unit": "°C",
            },
            "functions": [
                {"ids": [14], "name": "preheat", "text": "Preheat"},
                {"ids": [], "name": "broken"},
                {"ids": [18], "name": None},
                "junk",
            ],
            "customFunctions": {
                "doorOpen": {"ids": [12], "name": "fault", "value": "1"},
                "childLock": {
                    "ids": [15],
                    "name": "lock",
                    "value": ["1", "2"],
                    "stateKey": "locked",
                },
                "broken": {"ids": []},
                "junk": "value",
            },
            "fanSpeed": {"ids": [16], "values": [1, 2, 3]},
            "fanSpeedSettings": {"fanSpeeds": [{"value": 9}]},
            "firmwareVersion": {"version": "1.2.3"},
            "advancedSettings": {
                "drawersName": ["Top drawer"],
                "isUseRemainingTime": True,
            },
        },
        "additionalDrawers": [
            {
                "id": "second",
                "switchIds": [21],
                "startIds": [22],
                "statusIds": [25],
                "modeIds": [23],
                "modes": [
                    {
                        "name": "Roast",
                        "text": "Roast",
                        "modeRestrictions": None,
                    },
                    {"bad": 1},
                ],
                "cookingTemperature": {"ids": [26], "min": 40, "max": 220},
                "cookingTime": {"ids": [29], "min": 2, "max": 90},
                "fanSpeed": {"ids": [36]},
                "fanSpeedSettings": {
                    "fanSpeeds": [
                        {"name": "low", "value": "low"},
                        {"value": 2},
                        {"value": None},
                    ]
                },
            },
            {"id": "main", "switchIds": [41]},
            "junk",
            {"id": None, "switchIds": [51]},
        ],
    }


def test_parse_extended_settings() -> None:
    """Legacy aliases, extra drawers, functions and fan speeds are supported."""
    profile = parse_settings(_extended_settings())

    assert profile.firmware_version == "1.2.3"
    assert profile.use_remaining_time is True
    assert [drawer.id for drawer in profile.drawers] == [
        "main",
        "second",
        "drawer_2",
        "drawer_4",
    ]

    main = profile.drawers[0]
    assert main.switch_ids == (1,)
    assert main.pause_ids == ()
    assert main.temperature.ids == (6,)
    assert main.temperature.min is None
    assert main.time.ids == (9,)
    assert main.remaining_time.ids == (9,)
    assert main.current_temperature is not None
    assert main.current_temperature.ids == (17,)
    assert main.current_temperature.scale == 1
    assert main.current_temperature.unit == "°C"
    assert [function.name for function in main.functions] == ["preheat"]
    assert main.functions[0].ids == (14,)
    assert main.functions[0].text == "Preheat"
    assert [function.key for function in main.custom_functions] == [
        "doorOpen",
        "childLock",
    ]
    assert main.custom_functions[0].value == ("1",)
    assert main.custom_functions[0].state_key is None
    assert main.custom_functions[1].value == ("1", "2")
    assert main.custom_functions[1].state_key == "locked"
    assert main.fan_speed is not None
    assert main.fan_speed.ids == (16,)
    assert main.fan_speed.values == (1, 2, 3)

    second = profile.drawers[1]
    assert second.name == "Top drawer"
    assert [mode.name for mode in second.modes] == ["Roast"]
    assert second.modes[0].min_time is None
    assert second.modes[0].text == "Roast"
    assert second.temperature.ids == (26,)
    assert second.temperature.min == 40.0
    assert second.temperature.max == 220.0
    assert second.time.ids == (29,)
    assert second.remaining_time == second.time
    assert second.current_temperature is None
    assert second.fan_speed is not None
    assert second.fan_speed.ids == (36,)
    assert second.fan_speed.values == ("low", 2)

    assert profile.drawers[2].id == "drawer_2"
    assert profile.drawers[2].name is None
    assert profile.drawers[2].switch_ids == (41,)
    assert profile.drawers[3].id == "drawer_4"
    assert profile.drawers[3].switch_ids == (51,)


def test_parse_settings_requires_main_drawer() -> None:
    """Settings without a main drawer are rejected."""
    with pytest.raises(ProfileError):
        parse_settings({"additionalDrawers": []})
    with pytest.raises(ProfileError):
        parse_settings({"mainDrawer": "nope"})


def test_parse_settings_minimal() -> None:
    """An almost empty main drawer still produces a profile."""
    profile = parse_settings({"mainDrawer": {}})
    drawer = profile.main_drawer
    assert drawer.switch_ids == ()
    assert drawer.modes == ()
    assert drawer.temperature.ids == ()
    assert drawer.time.ids == ()
    assert drawer.remaining_time.ids == ()
    assert drawer.current_temperature is None
    assert drawer.functions == ()
    assert drawer.custom_functions == ()
    assert drawer.fan_speed is None


def test_parse_settings_non_mapping_advanced_settings() -> None:
    """Non-dict advancedSettings / drawersName are ignored."""
    profile = parse_settings(
        {
            "mainDrawer": {"advancedSettings": "bad"},
            "additionalDrawers": [{"id": "x"}],
        }
    )
    assert profile.use_remaining_time is False
    assert [drawer.id for drawer in profile.drawers] == ["main", "x"]


def test_default_profile() -> None:
    """The built-in fallback profile matches the common Demiand layout."""
    profile = default_profile()
    assert profile.is_default is True
    assert profile.firmware_version is None
    assert len(profile.drawers) == 1
    drawer = profile.main_drawer
    assert drawer.switch_ids == (1,)
    assert drawer.start_ids == (2,)
    assert drawer.pause_ids == (13,)
    assert drawer.status_ids == (5,)
    assert drawer.mode_ids == (3,)
    assert drawer.temperature.ids == (6,)
    assert drawer.temperature.min == 30.0
    assert drawer.temperature.max == 200.0
    assert drawer.temperature.step == 5.0
    assert drawer.time.ids == (9,)
    assert drawer.remaining_time.ids == (9,)
    assert len(drawer.modes) == 12
    assert drawer.modes[0].name == "DIY"
    assert drawer.modes[0].default_temperature == 200.0
    assert drawer.modes[0].default_time == 10.0
    assert drawer.modes[1].default_time is None
    assert drawer.custom_functions[0].key == "doorOpen"
    assert drawer.custom_functions[0].ids == (12,)
    assert drawer.custom_functions[0].value == ("1",)


def test_from_dict_rejects_empty_drawers() -> None:
    """A profile without drawers cannot be restored."""
    with pytest.raises(ProfileError):
        DeviceProfile.from_dict({"drawers": []})
    with pytest.raises(KeyError):
        DeviceProfile.from_dict({"drawers": [{}]})


def test_range_profile_from_dict_edge_cases() -> None:
    """Range parsing tolerates aliases and junk values."""
    parsed = RangeProfile.from_dict(
        {
            "ids": ["x", 3, 3, True, {"ids": [4]}],
            "min": "bad",
            "max": True,
            "step": "2.5",
            "scale": "1",
            "unit": "   ",
        }
    )
    assert parsed.ids == (3, 4)
    assert parsed.min is None
    assert parsed.max is None
    assert parsed.step == 2.5
    assert parsed.scale == 1
    assert parsed.unit is None

    assert RangeProfile.from_dict({"ids": 7}).ids == (7,)
    assert RangeProfile.from_dict({"ids": "8"}).ids == (8,)
    assert RangeProfile.from_dict({"ids": {"ids": [9]}}).ids == (9,)
    assert RangeProfile.from_dict({"ids": {"id": 10}}).ids == (10,)
    assert RangeProfile.from_dict({"ids": {"dpId": 11}}).ids == (11,)
    assert RangeProfile.from_dict({"ids": {"dp_id": 12}}).ids == (12,)
    assert RangeProfile.from_dict({"ids": {"other": 1}}).ids == ()
    assert RangeProfile.from_dict({"ids": 2.5}).ids == ()
    assert RangeProfile.from_dict({"ids": "bad"}).ids == ()


def test_mode_and_custom_function_from_dict() -> None:
    """Mode, custom function and fan speed dicts roundtrip."""
    mode = ModeProfile.from_dict(
        {
            "name": "DIY",
            "text": "Own",
            "min_time": 1,
            "max_time": "60",
            "min_temperature": 30,
            "max_temperature": None,
            "default_time": "bad",
            "default_temperature": 180,
        }
    )
    assert mode.min_time == 1.0
    assert mode.max_time == 60.0
    assert mode.max_temperature is None
    assert mode.default_time is None
    assert mode.default_temperature == 180.0
    assert ModeProfile.from_dict(mode.to_dict()) == mode

    func = CustomFunctionProfile.from_dict(
        {"key": "doorOpen", "ids": [12], "value": None}
    )
    assert func.value == ("1",)
    assert func.name is None
    func = CustomFunctionProfile.from_dict(
        {"key": "x", "ids": [13], "value": "2", "name": "lock"}
    )
    assert func.value == ("2",)
    assert func.name == "lock"
    assert CustomFunctionProfile.from_dict(func.to_dict()) == func

    fan = FanSpeedProfile.from_dict({"ids": [16], "values": [1, "high", True, 2.5]})
    assert fan.ids == (16,)
    assert fan.values == (1, "high", "True", "2.5")
    assert FanSpeedProfile.from_dict(fan.to_dict()) == fan
    assert FanSpeedProfile.from_dict({"ids": [1]}).values == ()


def test_profile_fixture_has_no_real_device_id() -> None:
    """The test fixture is sanitized."""
    data: dict[str, Any] = load_json_object_fixture("settings.json")
    assert TEST_DEVICE_ID not in str(data)


def test_mode_label() -> None:
    """Known modes get fixed labels, unknown modes fall back to text or name."""
    assert mode_label(ModeProfile(name="DIY")) == "DIY"
    assert mode_label(ModeProfile(name="Frech_Fries", text="ignored")) == "French fries"
    assert mode_label(ModeProfile(name="Chicken_wings")) == "Chicken wings"
    assert mode_label(ModeProfile(name="Custom", text="Custom text")) == "Custom text"
    assert mode_label(ModeProfile(name="Custom")) == "Custom"
