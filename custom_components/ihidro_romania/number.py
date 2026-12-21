"""Number platform for preparing self-read meter index submissions."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy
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
    """Set up number entities for non-prosumer accounts."""
    coordinator: IhidroDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[NumberEntity] = []

    for uan, account_data in (coordinator.data or {}).items():
        if not account_data.get("is_prosumer"):
            entities.append(IhidroIndexInputNumber(hass, coordinator, uan))

    async_add_entities(entities)


class IhidroIndexInputNumber(
    CoordinatorEntity[IhidroDataUpdateCoordinator], NumberEntity
):
    """Editable meter index input used by the 'Trimite index' button."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True
    _attr_name = "Index de trimis"
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0
    _attr_native_max_value = 9999999
    _attr_native_step = 1
    _attr_icon = "mdi:dialpad"

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: IhidroDataUpdateCoordinator,
        uan: str,
    ) -> None:
        super().__init__(coordinator)
        self.hass = hass
        self.uan = uan
        self._attr_unique_id = f"{uan}_index_to_submit"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, uan)},
            name=f"Hidroelectrica {uan}",
            manufacturer="Hidroelectrica România",
            model="iHidro Portal",
            configuration_url=PORTAL_URL,
        )
        initial = (coordinator.data or {}).get(uan, {}).get("meter", {}).get("active_index")
        self._value: float | None = float(initial) if initial is not None else None
        self._store_value()

    def _store_value(self) -> None:
        store = self.hass.data.setdefault(f"{DOMAIN}_pending_readings", {})
        if self._value is not None:
            store[self.uan] = self._value

    @property
    def native_value(self) -> float | None:
        if self._value is None:
            current = (
                (self.coordinator.data or {})
                .get(self.uan, {})
                .get("meter", {})
                .get("active_index")
            )
            if current is not None:
                self._value = float(current)
                self._store_value()
        return self._value

    async def async_set_native_value(self, value: float) -> None:
        """Store the user-entered meter index."""
        self._value = float(value)
        self._store_value()
        self.async_write_ha_state()
