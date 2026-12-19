"""Sensor platform for the Demiand Air Fryer integration."""

from typing import override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import (
    DemiandAirFryerConfigEntry,
    DemiandAirFryerCoordinator,
    scaled_value,
)
from .entity import DemiandAirFryerEntity
from .profile import DrawerProfile

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DemiandAirFryerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensor entities."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = []
    for drawer in coordinator.profile.drawers:
        if drawer.status_ids:
            entities.append(DemiandStatusSensor(coordinator, drawer))
        if drawer.remaining_time.ids:
            entities.append(DemiandRemainingTimeSensor(coordinator, drawer))
        if drawer.current_temperature is not None and drawer.current_temperature.ids:
            entities.append(DemiandCurrentTemperatureSensor(coordinator, drawer))
    async_add_entities(entities)


class DemiandStatusSensor(DemiandAirFryerEntity, SensorEntity):
    """Current device status (standby, cooking, ...)."""

    def __init__(
        self, coordinator: DemiandAirFryerCoordinator, drawer: DrawerProfile
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, drawer, "status", "status")

    @property
    @override
    def native_value(self) -> str | None:
        """Return the status string."""
        value = self.dp_value(self._drawer.status_ids)
        return None if value is None else str(value)


class DemiandRemainingTimeSensor(DemiandAirFryerEntity, SensorEntity):
    """Remaining (or configured) cooking time in minutes."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, coordinator: DemiandAirFryerCoordinator, drawer: DrawerProfile
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, drawer, "remaining_time", "remaining_time")
        self._range = drawer.remaining_time

    @property
    @override
    def native_value(self) -> float | None:
        """Return the remaining time."""
        value = scaled_value(self.dps, self._range.ids, self._range.scale)
        if value is None:
            return None
        if self._range.scale == 0 and value.is_integer():
            return int(value)
        return value


class DemiandCurrentTemperatureSensor(DemiandAirFryerEntity, SensorEntity):
    """Current cooking temperature for models that report it."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, coordinator: DemiandAirFryerCoordinator, drawer: DrawerProfile
    ) -> None:
        """Initialize the sensor."""
        super().__init__(
            coordinator, drawer, "current_temperature", "current_temperature"
        )
        assert drawer.current_temperature is not None
        self._range = drawer.current_temperature

    @property
    @override
    def native_value(self) -> float | None:
        """Return the current temperature."""
        return scaled_value(self.dps, self._range.ids, self._range.scale)
