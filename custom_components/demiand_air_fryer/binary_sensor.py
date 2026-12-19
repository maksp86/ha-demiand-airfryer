"""Binary sensor platform for the Demiand Air Fryer integration."""

from typing import override

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DemiandAirFryerConfigEntry, DemiandAirFryerCoordinator
from .entity import DemiandAirFryerEntity
from .profile import CustomFunctionProfile, DrawerProfile

PARALLEL_UPDATES = 0

_DOOR_KEYS = frozenset({"dooropen", "door_open", "door"})


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DemiandAirFryerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up binary sensor entities."""
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = [
        DemiandCustomFunctionSensor(coordinator, drawer, function)
        for drawer in coordinator.profile.drawers
        for function in drawer.custom_functions
    ]
    async_add_entities(entities)


def _is_door_function(function: CustomFunctionProfile) -> bool:
    """Return True when a custom function reports an open door or drawer."""
    key = function.key.strip().lower()
    name = (function.name or "").strip().lower()
    return key in _DOOR_KEYS or name in _DOOR_KEYS


class DemiandCustomFunctionSensor(DemiandAirFryerEntity, BinarySensorEntity):
    """Binary sensor for a custom device function (door/drawer, fault, ...)."""

    def __init__(
        self,
        coordinator: DemiandAirFryerCoordinator,
        drawer: DrawerProfile,
        function: CustomFunctionProfile,
    ) -> None:
        """Initialize the sensor."""
        self._function = function
        self._is_door = _is_door_function(function)
        super().__init__(
            coordinator,
            drawer,
            f"custom_{function.key}",
            "door_open" if self._is_door else None,
        )
        if self._is_door:
            self._attr_device_class = BinarySensorDeviceClass.OPENING
        else:
            self._attr_device_class = BinarySensorDeviceClass.PROBLEM
            self._attr_name = function.name or function.key

    @property
    @override
    def is_on(self) -> bool | None:
        """Return True when the DP reports the active value."""
        value = self.dp_value(self._function.ids)
        if value is None:
            return None
        return str(value) in self._function.value
