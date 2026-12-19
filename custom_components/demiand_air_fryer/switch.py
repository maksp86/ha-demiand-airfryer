"""Switch platform for the Demiand Air Fryer integration."""

from typing import Any, override

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DemiandAirFryerConfigEntry, DemiandAirFryerCoordinator, to_bool
from .entity import DemiandAirFryerEntity
from .profile import DrawerProfile, FunctionProfile

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DemiandAirFryerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up switch entities."""
    coordinator = entry.runtime_data
    entities: list[SwitchEntity] = []
    for drawer in coordinator.profile.drawers:
        if drawer.switch_ids:
            entities.append(DemiandPowerSwitch(coordinator, drawer))
        if drawer.start_ids:
            entities.append(DemiandCookingSwitch(coordinator, drawer))
        if drawer.pause_ids:
            entities.append(DemiandPauseSwitch(coordinator, drawer))
        entities.extend(
            DemiandFunctionSwitch(coordinator, drawer, function)
            for function in drawer.functions
        )
    async_add_entities(entities)


class DemiandPowerSwitch(DemiandAirFryerEntity, SwitchEntity):
    """Power (standby) switch."""

    def __init__(
        self, coordinator: DemiandAirFryerCoordinator, drawer: DrawerProfile
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, drawer, "power", "power")

    @property
    @override
    def is_on(self) -> bool | None:
        """Return the power state."""
        value = self.dp_value(self._drawer.switch_ids)
        return None if value is None else to_bool(value)

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the power on."""
        await self.coordinator.async_set_power(self._drawer, True)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the power off."""
        await self.coordinator.async_set_power(self._drawer, False)


class DemiandCookingSwitch(DemiandAirFryerEntity, SwitchEntity):
    """Cooking (start/stop) switch."""

    def __init__(
        self, coordinator: DemiandAirFryerCoordinator, drawer: DrawerProfile
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, drawer, "cooking", "cooking")

    @property
    @override
    def is_on(self) -> bool | None:
        """Return True while a program is running (including when paused)."""
        value = self.dp_value(self._drawer.start_ids)
        return None if value is None else to_bool(value)

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Start cooking."""
        await self.coordinator.async_set_cooking(self._drawer, True)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop cooking."""
        await self.coordinator.async_set_cooking(self._drawer, False)


class DemiandPauseSwitch(DemiandAirFryerEntity, SwitchEntity):
    """Pause switch: on means cooking is paused."""

    def __init__(
        self, coordinator: DemiandAirFryerCoordinator, drawer: DrawerProfile
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, drawer, "pause", "pause")

    @property
    @override
    def is_on(self) -> bool | None:
        """Return True when cooking is paused."""
        value = self.dp_value(self._drawer.pause_ids)
        return None if value is None else to_bool(value)

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Pause cooking."""
        await self.coordinator.async_set_pause(self._drawer, True)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Resume cooking."""
        await self.coordinator.async_set_pause(self._drawer, False)


class DemiandFunctionSwitch(DemiandAirFryerEntity, SwitchEntity):
    """Extra boolean function provided by the device profile."""

    def __init__(
        self,
        coordinator: DemiandAirFryerCoordinator,
        drawer: DrawerProfile,
        function: FunctionProfile,
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, drawer, f"function_{function.name}")
        self._function = function
        self._attr_name = function.text or function.name

    @property
    @override
    def is_on(self) -> bool | None:
        """Return the function state."""
        value = self.dp_value(self._function.ids)
        return None if value is None else to_bool(value)

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the function."""
        await self.coordinator.async_set_function(self._function.ids, True)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the function."""
        await self.coordinator.async_set_function(self._function.ids, False)
