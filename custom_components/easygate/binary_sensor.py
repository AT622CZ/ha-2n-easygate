"""Communication state of the 2N EasyGate GSM gateway."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import EasyGateConfigEntry
from .coordinator import EasyGateCoordinator
from .entity import EasyGateEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EasyGateConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([CommunicationSensor(entry.runtime_data)])


class CommunicationSensor(EasyGateEntity, BinarySensorEntity):
    """On while the device really answers; stays available when it does not."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_name = "Komunikace"

    def __init__(self, coordinator: EasyGateCoordinator) -> None:
        super().__init__(coordinator, "communication")

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self.coordinator.last_update_success and not self.coordinator.degraded

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # last_ok only while lost: it would otherwise change with every poll.
        lost = not self.is_on
        return {
            "port": self.coordinator.client.port,
            "last_ok": self.coordinator.last_ok if lost else None,
            "error": self.coordinator.last_error if lost else None,
        }
