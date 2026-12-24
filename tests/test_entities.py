"""Tests for switch, number, select, sensor and binary_sensor platforms."""

import logging
from typing import Any

import pytest

from custom_components.demiand_air_fryer.profile import (
    CustomFunctionProfile,
    DeviceProfile,
    DrawerProfile,
    FanSpeedProfile,
    FunctionProfile,
    ModeProfile,
    RangeProfile,
    default_profile,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant.common import MockConfigEntry

from .conftest import DEFAULT_DPS, TEST_DEVICE_ID, FakeTuyaDevice


def _extended_profile() -> DeviceProfile:
    """Return a profile with two drawers, a function, fan speed and sensor."""
    main = DrawerProfile(
        id="main",
        modes=(
            ModeProfile(
                name="DIY",
                min_time=1.0,
                max_time=1440.0,
                min_temperature=30.0,
                max_temperature=200.0,
            ),
            ModeProfile(
                name="Fish",
                min_time=5.0,
                max_time=60.0,
                min_temperature=40.0,
                max_temperature=180.0,
            ),
        ),
        switch_ids=(1,),
        start_ids=(2,),
        pause_ids=(13,),
        status_ids=(5,),
        mode_ids=(3,),
        temperature=RangeProfile(ids=(6,), min=30.0, max=200.0, step=5.0, unit="℃"),
        time=RangeProfile(ids=(9,), min=1.0, max=1440.0, step=1.0, unit="min"),
        remaining_time=RangeProfile(
            ids=(9,), min=1.0, max=1440.0, step=1.0, unit="min"
        ),
        current_temperature=RangeProfile(ids=(17,), scale=1, unit="°C"),
        functions=(FunctionProfile(name="preheat", ids=(14,), text="Preheat"),),
        custom_functions=(
            CustomFunctionProfile(
                key="doorOpen", ids=(12,), name="fault", value=("1",)
            ),
            CustomFunctionProfile(
                key="childLock", ids=(15,), name="Child lock", value=("1", "2")
            ),
        ),
        fan_speed=FanSpeedProfile(ids=(16,), values=(1, 2)),
    )
    second = DrawerProfile(
        id="second",
        name="Top",
        switch_ids=(21,),
        start_ids=(22,),
        status_ids=(25,),
        mode_ids=(23,),
        modes=(ModeProfile(name="Roast"),),
        temperature=RangeProfile(ids=(26,), min=40.0, max=220.0, step=5.0),
        time=RangeProfile(ids=(29,), min=2.0, max=90.0, step=1.0),
        remaining_time=RangeProfile(ids=(29,), min=2.0, max=90.0, step=1.0),
        custom_functions=(
            CustomFunctionProfile(key="doorOpen", ids=(32,), value=("1",)),
        ),
    )
    return DeviceProfile(drawers=(main, second))


async def _setup(
    hass: HomeAssistant,
    fake_tuya: type[FakeTuyaDevice],
    make_entry: Any,
    profile: DeviceProfile | None = None,
) -> MockConfigEntry:
    entry: MockConfigEntry = make_entry(profile=profile)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_default_profile_states(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """All default entities reflect the initial DPS."""
    await _setup(hass, fake_tuya, make_entry)

    assert hass.states.get("switch.test_fryer_power").state == "on"
    assert hass.states.get("switch.test_fryer_cooking").state == "off"
    assert hass.states.get("switch.test_fryer_pause").state == "off"
    assert hass.states.get("select.test_fryer_mode").state == "DIY"
    assert hass.states.get("sensor.test_fryer_status").state == "standby"
    assert (
        hass.states.get("binary_sensor.test_fryer_door_or_drawer_open").state == "off"
    )

    temperature = hass.states.get("number.test_fryer_temperature")
    assert temperature.state == "200"
    assert temperature.attributes["min"] == 30
    assert temperature.attributes["max"] == 200
    assert temperature.attributes["step"] == 5
    assert temperature.attributes["unit_of_measurement"] == "°C"
    assert temperature.attributes["device_class"] == "temperature"

    cooking_time = hass.states.get("number.test_fryer_cooking_time")
    assert cooking_time.state == "10"
    assert cooking_time.attributes["min"] == 1
    assert cooking_time.attributes["max"] == 1440
    assert cooking_time.attributes["unit_of_measurement"] == "min"
    assert cooking_time.attributes["device_class"] == "duration"

    remaining = hass.states.get("sensor.test_fryer_remaining_time")
    assert remaining.state == "10"
    assert remaining.attributes["unit_of_measurement"] == "min"
    assert remaining.attributes["device_class"] == "duration"

    mode = hass.states.get("select.test_fryer_mode")
    options = mode.attributes["options"]
    assert len(options) == 12
    assert options[:3] == ["DIY", "Warm up", "French fries"]
    assert "Chicken wings" in options
    assert "Chicken_wings" not in options

    door = hass.states.get("binary_sensor.test_fryer_door_or_drawer_open")
    assert door.attributes["device_class"] == "opening"


async def test_switch_services(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Switch services send the expected DPs and update state."""
    await _setup(hass, fake_tuya, make_entry)
    device = fake_tuya.instances[0]

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.test_fryer_power"}, blocking=True
    )
    assert device.commands[-1] == {"1": False}
    assert hass.states.get("switch.test_fryer_power").state == "off"

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.test_fryer_power"}, blocking=True
    )
    assert device.commands[-1] == {"1": True}
    assert hass.states.get("switch.test_fryer_power").state == "on"

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.test_fryer_cooking"}, blocking=True
    )
    assert device.commands[-1] == {"2": True}
    assert hass.states.get("switch.test_fryer_cooking").state == "on"

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.test_fryer_cooking"}, blocking=True
    )
    assert device.commands[-1] == {"2": False}
    assert hass.states.get("switch.test_fryer_cooking").state == "off"

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.test_fryer_pause"}, blocking=True
    )
    assert device.commands[-1] == {"13": True}
    assert hass.states.get("switch.test_fryer_pause").state == "on"

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.test_fryer_pause"}, blocking=True
    )
    assert device.commands[-1] == {"13": False}


async def test_number_and_select_services(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Number and select services publish new values."""
    await _setup(hass, fake_tuya, make_entry)
    device = fake_tuya.instances[0]

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.test_fryer_temperature", "value": 180},
        blocking=True,
    )
    assert device.commands[-1] == {"6": 180}
    assert hass.states.get("number.test_fryer_temperature").state == "180"

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.test_fryer_cooking_time", "value": 25},
        blocking=True,
    )
    assert device.commands[-1] == {"9": 25}
    assert hass.states.get("number.test_fryer_cooking_time").state == "25"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.test_fryer_mode", "option": "Fish"},
        blocking=True,
    )
    assert device.commands[-1] == {"3": "Fish"}
    assert hass.states.get("select.test_fryer_mode").state == "Fish"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.test_fryer_mode", "option": "Chicken wings"},
        blocking=True,
    )
    assert device.commands[-1] == {"3": "Chicken_wings"}
    assert hass.states.get("select.test_fryer_mode").state == "Chicken wings"


async def test_extended_profile_entities(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Extra drawers, functions, fan speed and sensors are created."""
    fake_tuya.dps = {
        **DEFAULT_DPS,
        "3": "Fish",
        "12": 1,
        "14": True,
        "15": "1",
        "16": 2,
        "17": 235,
        "21": True,
        "22": False,
        "23": "Roast",
        "25": "cooking",
        "26": 200,
        "29": 7,
        "32": 0,
    }
    await _setup(hass, fake_tuya, make_entry, _extended_profile())

    # Mode restrictions override the drawer ranges.
    temperature = hass.states.get("number.test_fryer_temperature")
    assert temperature.attributes["min"] == 40
    assert temperature.attributes["max"] == 180
    cooking_time = hass.states.get("number.test_fryer_cooking_time")
    assert cooking_time.attributes["min"] == 5
    assert cooking_time.attributes["max"] == 60

    # Current temperature uses the decimal scale.
    assert hass.states.get("sensor.test_fryer_current_temperature").state == "23.5"
    assert hass.states.get("binary_sensor.test_fryer_door_or_drawer_open").state == "on"
    lock = hass.states.get("binary_sensor.test_fryer_child_lock")
    assert lock is not None
    assert lock.state == "on"
    assert lock.attributes["device_class"] == "problem"

    # Function switch.
    preheat = hass.states.get("switch.test_fryer_preheat")
    assert preheat is not None
    assert preheat.state == "on"

    # Fan speed selector.
    fan = hass.states.get("select.test_fryer_fan_speed")
    assert fan is not None
    assert fan.state == "2"
    assert fan.attributes["options"] == ["1", "2"]

    # Second drawer entities use translation placeholders.
    assert hass.states.get("switch.test_fryer_top_power").state == "on"
    assert hass.states.get("switch.test_fryer_top_cooking").state == "off"
    assert hass.states.get("number.test_fryer_top_temperature").state == "200"
    assert hass.states.get("number.test_fryer_top_cooking_time").state == "7"
    assert hass.states.get("select.test_fryer_top_mode").state == "Roast"
    assert hass.states.get("sensor.test_fryer_top_status").state == "cooking"
    assert hass.states.get("sensor.test_fryer_top_remaining_time").state == "7"
    assert (
        hass.states.get("binary_sensor.test_fryer_top_door_or_drawer_open").state
        == "off"
    )


async def test_extended_profile_services(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Services work for extra drawers, functions and fan speeds."""
    fake_tuya.dps = {**DEFAULT_DPS, "16": 1, "21": True, "29": 7}
    await _setup(hass, fake_tuya, make_entry, _extended_profile())
    device = fake_tuya.instances[0]

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.test_fryer_fan_speed", "option": "2"},
        blocking=True,
    )
    assert device.commands[-1] == {"16": 2}

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.test_fryer_preheat"}, blocking=True
    )
    assert device.commands[-1] == {"14": False}

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.test_fryer_top_power"},
        blocking=True,
    )
    assert device.commands[-1] == {"21": False}

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.test_fryer_top_temperature", "value": 190},
        blocking=True,
    )
    assert device.commands[-1] == {"26": 190}

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.test_fryer_top_cooking_time", "value": 12},
        blocking=True,
    )
    assert device.commands[-1] == {"29": 12}

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.test_fryer_top_mode", "option": "Roast"},
        blocking=True,
    )
    assert device.commands[-1] == {"23": "Roast"}

    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": "switch.test_fryer_top_cooking"},
        blocking=True,
    )
    assert device.commands[-1] == {"22": True}


async def test_unknown_values_are_none(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Missing or unknown DP values do not break the entities."""
    fake_tuya.dps = {
        "1": None,
        "2": None,
        "3": "UnknownMode",
        "5": None,
        "6": "bad",
        "9": None,
        "12": None,
        "13": None,
    }
    await _setup(hass, fake_tuya, make_entry)

    assert hass.states.get("switch.test_fryer_power").state == "unknown"
    assert hass.states.get("switch.test_fryer_cooking").state == "unknown"
    assert hass.states.get("switch.test_fryer_pause").state == "unknown"
    assert hass.states.get("number.test_fryer_temperature").state == "unknown"
    assert hass.states.get("number.test_fryer_cooking_time").state == "unknown"
    assert hass.states.get("select.test_fryer_mode").state == "unknown"
    assert hass.states.get("sensor.test_fryer_status").state == "unknown"
    assert hass.states.get("sensor.test_fryer_remaining_time").state == "unknown"
    assert (
        hass.states.get("binary_sensor.test_fryer_door_or_drawer_open").state
        == "unknown"
    )


async def test_extended_unknown_values(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Unknown values in extended entities are reported as unknown."""
    fake_tuya.dps = {
        **DEFAULT_DPS,
        "14": None,
        "15": None,
        "16": 99,
        "17": "bad",
        "21": None,
        "22": None,
        "25": None,
        "26": None,
        "29": None,
        "32": None,
    }
    await _setup(hass, fake_tuya, make_entry, _extended_profile())

    assert hass.states.get("switch.test_fryer_preheat").state == "unknown"
    assert hass.states.get("binary_sensor.test_fryer_child_lock").state == "unknown"
    assert hass.states.get("select.test_fryer_fan_speed").state == "unknown"
    assert hass.states.get("sensor.test_fryer_current_temperature").state == "unknown"
    assert hass.states.get("switch.test_fryer_top_power").state == "unknown"
    assert hass.states.get("switch.test_fryer_top_cooking").state == "unknown"
    assert hass.states.get("number.test_fryer_top_temperature").state == "unknown"
    assert hass.states.get("number.test_fryer_top_cooking_time").state == "unknown"
    assert hass.states.get("sensor.test_fryer_top_status").state == "unknown"
    assert hass.states.get("sensor.test_fryer_top_remaining_time").state == "unknown"
    assert (
        hass.states.get("binary_sensor.test_fryer_top_door_or_drawer_open").state
        == "unknown"
    )


async def test_entities_become_unavailable(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Entities become unavailable when the device stops responding."""
    entry = await _setup(hass, fake_tuya, make_entry)
    coordinator = entry.runtime_data
    fake_tuya.raise_error = OSError("unreachable")
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get("switch.test_fryer_power").state == "unavailable"
    assert hass.states.get("sensor.test_fryer_status").state == "unavailable"


async def test_entity_unique_ids(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Unique ids are stable and drawer-specific."""
    from homeassistant.helpers import entity_registry as er

    await _setup(hass, fake_tuya, make_entry, _extended_profile())
    registry = er.async_get(hass)
    assert (
        registry.async_get("switch.test_fryer_power").unique_id
        == f"{TEST_DEVICE_ID}_power"
    )
    assert (
        registry.async_get("switch.test_fryer_top_power").unique_id
        == f"{TEST_DEVICE_ID}_second_power"
    )
    assert (
        registry.async_get("switch.test_fryer_preheat").unique_id
        == f"{TEST_DEVICE_ID}_function_preheat"
    )
    assert (
        registry.async_get("binary_sensor.test_fryer_child_lock").unique_id
        == f"{TEST_DEVICE_ID}_custom_childLock"
    )


async def test_default_profile_matches_helper(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """The default profile is used when the entry stores it."""
    entry: MockConfigEntry = make_entry(profile=default_profile())
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("switch.test_fryer_power").state == "on"


def _label_profile() -> DeviceProfile:
    """Return a profile with colliding and localized mode labels."""
    drawer = DrawerProfile(
        id="main",
        modes=(
            ModeProfile(name="Custom1", text="Same"),
            ModeProfile(name="Custom2", text="Same"),
            ModeProfile(name="Same", text="Same"),
            ModeProfile(name="Pizza", text="Пицца"),
            ModeProfile(name="Plain"),
        ),
        mode_ids=(3,),
        switch_ids=(1,),
    )
    return DeviceProfile(drawers=(drawer,))


async def test_mode_labels_are_unique_and_mapped(
    hass: HomeAssistant, fake_tuya: type[FakeTuyaDevice], make_entry: Any
) -> None:
    """Mode labels are unique, human-readable and mapped back to DP values."""
    fake_tuya.dps = {"1": True, "3": "Pizza"}
    await _setup(hass, fake_tuya, make_entry, _label_profile())
    device = fake_tuya.instances[0]

    mode = hass.states.get("select.test_fryer_mode")
    assert mode.state == "Пицца"
    assert mode.attributes["options"] == [
        "Same",
        "Custom2",
        "Same (Same)",
        "Пицца",
        "Plain",
    ]

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.test_fryer_mode", "option": "Custom2"},
        blocking=True,
    )
    assert device.commands[-1] == {"3": "Custom2"}
    assert hass.states.get("select.test_fryer_mode").state == "Custom2"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.test_fryer_mode", "option": "Same (Same)"},
        blocking=True,
    )
    assert device.commands[-1] == {"3": "Same"}
    assert hass.states.get("select.test_fryer_mode").state == "Same (Same)"


async def test_offline_entities_unavailable_and_logs_quiet(
    hass: HomeAssistant,
    fake_tuya: type[FakeTuyaDevice],
    make_entry: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unplugged fryer makes every entity unavailable without log spam."""
    entry = await _setup(hass, fake_tuya, make_entry)
    coordinator = entry.runtime_data
    entity_ids = hass.states.async_entity_ids()
    assert len(entity_ids) == 9
    caplog.clear()

    fake_tuya.raise_error = OSError("Network is unreachable")
    with caplog.at_level(logging.DEBUG, logger="custom_components.demiand_air_fryer"):
        for _ in range(5):
            await coordinator.async_refresh()
        await hass.async_block_till_done()

    states = {entity_id: hass.states.get(entity_id).state for entity_id in entity_ids}
    assert set(states.values()) == {"unavailable"}

    records = [
        record
        for record in caplog.records
        if record.name.startswith("custom_components.demiand_air_fryer")
    ]
    info = [record for record in records if record.levelno >= logging.INFO]
    assert [record.levelno for record in info] == [logging.INFO]
    assert "is unavailable" in info[0].getMessage()
    assert not any(record.levelno >= logging.WARNING for record in records)
    debug_records = [record for record in records if record.levelno == logging.DEBUG]
    assert (
        sum(
            1
            for record in debug_records
            if "Air fryer is unreachable" in record.getMessage()
        )
        == 5
    )

    # Commands while offline raise a translated error and log only at debug level.
    caplog.clear()
    with (
        caplog.at_level(logging.DEBUG, logger="custom_components.demiand_air_fryer"),
        pytest.raises(HomeAssistantError) as err,
    ):
        await coordinator.async_set_power(coordinator.profile.main_drawer, True)
    assert err.value.translation_key == "cannot_connect"
    command_records = [
        record
        for record in caplog.records
        if record.name.startswith("custom_components.demiand_air_fryer")
    ]
    assert command_records
    assert all(record.levelno == logging.DEBUG for record in command_records)

    # Plugging the fryer back in restores the states and logs one info message.
    caplog.clear()
    fake_tuya.raise_error = None
    with caplog.at_level(logging.INFO, logger="custom_components.demiand_air_fryer"):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    assert hass.states.get("switch.test_fryer_power").state == "on"
    assert hass.states.get("sensor.test_fryer_status").state == "standby"
    assert all(
        hass.states.get(entity_id).state != "unavailable" for entity_id in entity_ids
    )
    recovery = [
        record
        for record in caplog.records
        if record.name.startswith("custom_components.demiand_air_fryer")
        and record.levelno >= logging.INFO
    ]
    assert [record.levelno for record in recovery] == [logging.INFO]
    assert "recovered" in recovery[0].getMessage()
