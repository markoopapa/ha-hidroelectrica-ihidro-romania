"""Binary sensor platform for the Hidroelectrica / iHidro Romania integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION, DOMAIN, PORTAL_URL
from .coordinator import IhidroDataUpdateCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Hidroelectrica / iHidro Romania binary sensors."""
    coordinator: IhidroDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[BinarySensorEntity] = []

    for uan in coordinator.data or {}:
        entities.extend(
            [
                IhidroOverdueBinarySensor(coordinator, uan),
                IhidroWindowOpenBinarySensor(coordinator, uan),
            ]
        )

    async_add_entities(entities)


class IhidroBaseBinarySensor(
    CoordinatorEntity[IhidroDataUpdateCoordinator], BinarySensorEntity
):
    """Base binary sensor for an iHidro utility account."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator)
        self.uan = uan
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, uan)},
            name=f"Hidroelectrica {uan}",
            manufacturer="Hidroelectrica România",
            model="iHidro Portal",
            configuration_url=PORTAL_URL,
        )

    @property
    def account_data(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get(self.uan, {})


class IhidroOverdueBinarySensor(IhidroBaseBinarySensor):
    """Indicates an unpaid invoice past its due date."""

    _attr_name = "Factură restantă"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_overdue"

    @property
    def is_on(self) -> bool:
        return bool(self.account_data.get("bill", {}).get("is_overdue", False))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        bill = self.account_data.get("bill", {})
        return {
            "balance": bill.get("balance"),
            "due_date": bill.get("due_date"),
            "invoice_number": bill.get("invoice_number"),
        }


class IhidroWindowOpenBinarySensor(IhidroBaseBinarySensor):
    """Indicates whether the self-reading window is currently open."""

    _attr_name = "Fereastră autocitire deschisă"
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_window_open"

    @property
    def is_on(self) -> bool:
        return bool(self.account_data.get("window", {}).get("is_open", False))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        window = self.account_data.get("window", {})
        return {
            "opening_date": window.get("opening_date"),
            "closing_date": window.get("closing_date"),
        }
