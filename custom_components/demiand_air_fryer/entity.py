"""Base entity for the Demiand Air Fryer integration."""

from typing import Any

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import DemiandAirFryerCoordinator, dp_value
from .profile import DrawerProfile


class DemiandAirFryerEntity(CoordinatorEntity[DemiandAirFryerCoordinator]):
    """Base entity bound to one drawer of an air fryer."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: DemiandAirFryerCoordinator,
        drawer: DrawerProfile,
        key: str,
        translation_base: str | None = None,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._drawer = drawer
        self._attr_device_info = coordinator.device_info
        if drawer.is_main:
            self._attr_unique_id = f"{coordinator.device_id}_{key}"
        else:
            self._attr_unique_id = f"{coordinator.device_id}_{drawer.id}_{key}"
        if translation_base is not None:
            if drawer.is_main:
                self._attr_translation_key = translation_base
            else:
                self._attr_translation_key = f"drawer_{translation_base}"
                self._attr_translation_placeholders = {
                    "drawer": drawer.name or drawer.id
                }

    @property
    def dps(self) -> dict[str, Any]:
        """Return the latest DPS mapping."""
        return self.coordinator.data or {}

    def dp_value(self, ids: tuple[int, ...]) -> Any:
        """Return the first non-None DP value from the latest data."""
        return dp_value(self.dps, ids)
