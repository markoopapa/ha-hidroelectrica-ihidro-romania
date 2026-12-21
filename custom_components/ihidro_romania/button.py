"""Button platform for Hidroelectrica / iHidro Romania."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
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
    """Set up button entities for each iHidro account."""
    coordinator: IhidroDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[ButtonEntity] = []

    for uan, account_data in (coordinator.data or {}).items():
        entities.append(IhidroRefreshButton(coordinator, uan))
        if not account_data.get("is_prosumer"):
            entities.append(IhidroSubmitReadingButton(hass, coordinator, uan))

    async_add_entities(entities)


class IhidroBaseButton(
    CoordinatorEntity[IhidroDataUpdateCoordinator], ButtonEntity
):
    """Base button entity for an iHidro utility account."""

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


class IhidroRefreshButton(IhidroBaseButton):
    """Trigger an immediate heavy refresh for the account."""

    _attr_name = "Actualizează date"
    _attr_icon = "mdi:refresh"

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_refresh"

    async def async_press(self) -> None:
        await self.coordinator.async_force_heavy_refresh()


class IhidroSubmitReadingButton(IhidroBaseButton):
    """Submit the pending meter index value from the 'Index de trimis' number entity."""

    _attr_name = "Trimite index"
    _attr_icon = "mdi:send-check"

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: IhidroDataUpdateCoordinator,
        uan: str,
    ) -> None:
        super().__init__(coordinator, uan)
        self.hass = hass
        self._attr_unique_id = f"{uan}_submit_reading"

    async def async_press(self) -> None:
        pending = self.hass.data.get(f"{DOMAIN}_pending_readings", {})
        reading = pending.get(self.uan)
        if reading is None:
            raise HomeAssistantError(
                f"Nu este setat niciun index de trimis pentru contul {self.uan}"
            )
        res = await self.coordinator.async_submit_reading(
            uan=self.uan, reading=float(reading), register="1.8.0"
        )
        if not res.get("success"):
            raise HomeAssistantError(
                f"Trimiterea indexului a eșuat: {res.get('message')}"
            )
