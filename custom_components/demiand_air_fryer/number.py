"""Number platform for the Demiand Air Fryer integration."""

from typing import override

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import (
    DemiandAirFryerConfigEntry,
    DemiandAirFryerCoordinator,
    scaled_value,
)
from .entity import DemiandAirFryerEntity
from .profile import DrawerProfile, RangeProfile

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DemiandAirFryerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up number entities."""
    coordinator = entry.runtime_data
    entities: list[NumberEntity] = []
    for drawer in coordinator.profile.drawers:
        if drawer.temperature.ids:
            entities.append(DemiandTemperatureNumber(coordinator, drawer))
        if drawer.time.ids:
            entities.append(DemiandTimeNumber(coordinator, drawer))
    async_add_entities(entities)


class DemiandNumberEntity(DemiandAirFryerEntity, NumberEntity):
    """Base number entity backed by a numeric DP range."""

    _attr_mode = NumberMode.BOX

    def __init__(
        self,
        coordinator: DemiandAirFryerCoordinator,
        drawer: DrawerProfile,
        key: str,
        translation_base: str,
        range_profile: RangeProfile,
    ) -> None:
        """Initialize the number entity."""
        super().__init__(coordinator, drawer, key, translation_base)
        self._range = range_profile

    def _mode_bounds(self) -> tuple[float | None, float | None]:
        """Return min/max overrides for the currently selected mode."""
        raise NotImplementedError

    @property
    @override
    def native_min_value(self) -> float:
        """Return the minimum value."""
        mode_min, _ = self._mode_bounds()
        value = mode_min if mode_min is not None else self._range.min
        return value if value is not None else 0.0

    @property
    @override
    def native_max_value(self) -> float:
        """Return the maximum value."""
        _, mode_max = self._mode_bounds()
        value = mode_max if mode_max is not None else self._range.max
        if value is None:
            return self.native_min_value + 1.0
        return value

    @property
    @override
    def native_step(self) -> float:
        """Return the step."""
        step = self._range.step
        return step if step is not None and step > 0 else 1.0

    @property
    @override
    def native_value(self) -> float | None:
        """Return the current value."""
        value = scaled_value(self.dps, self._range.ids, self._range.scale)
        if value is None:
            return None
        if self._range.scale == 0 and value.is_integer():
            return int(value)
        return value


class DemiandTemperatureNumber(DemiandNumberEntity):
    """Target cooking temperature."""

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(
        self, coordinator: DemiandAirFryerCoordinator, drawer: DrawerProfile
    ) -> None:
        """Initialize the entity."""
        super().__init__(
            coordinator, drawer, "temperature", "temperature", drawer.temperature
        )

    def _mode_bounds(self) -> tuple[float | None, float | None]:
        """Return temperature limits of the selected mode."""
        value = self.dp_value(self._drawer.mode_ids)
        if not isinstance(value, str):
            return (None, None)
        mode = self._drawer.mode_by_name(value)
        if mode is None:
            return (None, None)
        return (mode.min_temperature, mode.max_temperature)

    @override
    async def async_set_native_value(self, value: float) -> None:
        """Set the target temperature."""
        await self.coordinator.async_set_temperature(self._drawer, value)


class DemiandTimeNumber(DemiandNumberEntity):
    """Cooking time in minutes."""

    _attr_device_class = NumberDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(
        self, coordinator: DemiandAirFryerCoordinator, drawer: DrawerProfile
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, drawer, "time", "time", drawer.time)

    def _mode_bounds(self) -> tuple[float | None, float | None]:
        """Return time limits of the selected mode."""
        value = self.dp_value(self._drawer.mode_ids)
        if not isinstance(value, str):
            return (None, None)
        mode = self._drawer.mode_by_name(value)
        if mode is None:
            return (None, None)
        return (mode.min_time, mode.max_time)

    @override
    async def async_set_native_value(self, value: float) -> None:
        """Set the cooking time."""
        await self.coordinator.async_set_time(self._drawer, value)
