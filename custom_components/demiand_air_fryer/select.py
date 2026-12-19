"""Select platform for the Demiand Air Fryer integration."""

from typing import override

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DemiandAirFryerConfigEntry, DemiandAirFryerCoordinator
from .entity import DemiandAirFryerEntity
from .profile import DrawerProfile, FanSpeedProfile, mode_label

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DemiandAirFryerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up select entities."""
    coordinator = entry.runtime_data
    entities: list[SelectEntity] = []
    for drawer in coordinator.profile.drawers:
        if drawer.mode_ids and drawer.modes:
            entities.append(DemiandModeSelect(coordinator, drawer))
        if drawer.fan_speed is not None:
            entities.append(
                DemiandFanSpeedSelect(coordinator, drawer, drawer.fan_speed)
            )
    async_add_entities(entities)


class DemiandModeSelect(DemiandAirFryerEntity, SelectEntity):
    """Cooking program selector.

    Options are human-readable labels; the raw DP value of the selected mode is
    sent to the device.
    """

    def __init__(
        self, coordinator: DemiandAirFryerCoordinator, drawer: DrawerProfile
    ) -> None:
        """Initialize the selector."""
        super().__init__(coordinator, drawer, "mode", "mode")
        labels: dict[str, str] = {}
        used: set[str] = set()
        for mode in drawer.modes:
            label = mode_label(mode)
            if label in used:
                label = mode.name if mode.name not in used else f"{label} ({mode.name})"
            labels[mode.name] = label
            used.add(label)
        self._labels = labels
        self._attr_options = [labels[mode.name] for mode in drawer.modes]

    @property
    @override
    def current_option(self) -> str | None:
        """Return the label of the selected mode."""
        value = self.dp_value(self._drawer.mode_ids)
        if value is None:
            return None
        return self._labels.get(str(value))

    @override
    async def async_select_option(self, option: str) -> None:
        """Select a cooking mode by its label."""
        for name, label in self._labels.items():
            if label == option:
                await self.coordinator.async_set_mode(self._drawer, name)
                return


class DemiandFanSpeedSelect(DemiandAirFryerEntity, SelectEntity):
    """Fan speed selector for models that expose one."""

    def __init__(
        self,
        coordinator: DemiandAirFryerCoordinator,
        drawer: DrawerProfile,
        fan_speed: FanSpeedProfile,
    ) -> None:
        """Initialize the selector."""
        super().__init__(coordinator, drawer, "fan_speed", "fan_speed")
        self._fan_speed = fan_speed
        self._attr_options = [str(value) for value in fan_speed.values]

    @property
    @override
    def current_option(self) -> str | None:
        """Return the current fan speed."""
        value = self.dp_value(self._fan_speed.ids)
        if value is None:
            return None
        option = str(value)
        return option if option in self._attr_options else None

    @override
    async def async_select_option(self, option: str) -> None:
        """Select a fan speed."""
        for value in self._fan_speed.values:
            if str(value) == option:
                await self.coordinator.async_set_fan_speed(self._drawer, value)
                return
