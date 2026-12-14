"""Buttons of the 2N EasyGate GSM gateway."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    async_add_entities([VerifyButton(entry.runtime_data)])


class VerifyButton(EasyGateEntity, ButtonEntity):
    """Ask the device now; pressing fails with an error when it is silent."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:lan-check"
    _attr_name = "Ověřit komunikaci"

    def __init__(self, coordinator: EasyGateCoordinator) -> None:
        super().__init__(coordinator, "verify_communication")

    @property
    def available(self) -> bool:
        return True

    async def async_press(self) -> None:
        await self.coordinator.async_verify()
