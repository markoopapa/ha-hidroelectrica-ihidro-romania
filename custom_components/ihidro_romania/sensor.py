"""Sensor platform for the Hidroelectrica / iHidro Romania integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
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
    """Set up Hidroelectrica / iHidro Romania sensors."""
    coordinator: IhidroDataUpdateCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = []

    for uan, account_data in (coordinator.data or {}).items():
        entities.extend(
            [
                IhidroBalanceSensor(coordinator, uan),
                IhidroLastInvoiceSensor(coordinator, uan),
                IhidroDueDateSensor(coordinator, uan),
                IhidroActiveIndexSensor(coordinator, uan),
                IhidroMonthlyConsumptionSensor(coordinator, uan),
                IhidroReadingWindowSensor(coordinator, uan),
                IhidroContractSensor(coordinator, uan),
            ]
        )
        if account_data.get("is_prosumer"):
            entities.extend(
                [
                    IhidroProducedIndexSensor(coordinator, uan),
                    IhidroAnreCompensationSensor(coordinator, uan),
                ]
            )

    async_add_entities(entities)


class IhidroBaseSensor(
    CoordinatorEntity[IhidroDataUpdateCoordinator], SensorEntity
):
    """Base sensor entity for an iHidro utility account (UAN)."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        """Initialize the base sensor."""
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
        """Return normalized data for this UAN."""
        return (self.coordinator.data or {}).get(self.uan, {})


class IhidroBalanceSensor(IhidroBaseSensor):
    """Current balance / sold curent."""

    _attr_name = "Sold curent"
    _attr_native_unit_of_measurement = "RON"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_icon = "mdi:cash-multiple"

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_balance"

    @property
    def native_value(self) -> float | None:
        bill = self.account_data.get("bill")
        return bill.get("balance") if bill else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        bill = self.account_data.get("bill", {})
        payments = self.account_data.get("payments", [])
        return {
            "status": bill.get("balance_status"),
            "due_date": bill.get("due_date"),
            "invoice_number": bill.get("invoice_number"),
            "payment_count": len(payments),
            "payments_total": self.account_data.get("payments_total", 0.0),
            "payments_total_current_year": self.account_data.get(
                "payments_total_current_year", 0.0
            ),
            "payments": payments[:12],
        }


class IhidroLastInvoiceSensor(IhidroBaseSensor):
    """Latest invoice amount."""

    _attr_name = "Ultima factură"
    _attr_native_unit_of_measurement = "RON"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_icon = "mdi:file-document-outline"

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_last_invoice"

    @property
    def native_value(self) -> float | None:
        bill = self.account_data.get("bill")
        return bill.get("bill_amount") if bill else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        bill = self.account_data.get("bill", {})
        return {
            "invoice_number": bill.get("invoice_number"),
            "invoice_date": bill.get("invoice_date"),
            "due_date": bill.get("due_date"),
            "invoices": self.account_data.get("invoices", []),
        }


class IhidroDueDateSensor(IhidroBaseSensor):
    """Due date of the current invoice (DD.MM.YYYY)."""

    _attr_name = "Data scadenței"
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_due_date"

    @property
    def native_value(self) -> str | None:
        return self.account_data.get("bill", {}).get("due_date")


class IhidroActiveIndexSensor(IhidroBaseSensor):
    """Active energy meter index (register 1.8.0)."""

    _attr_name = "Index energie activă"
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_icon = "mdi:counter"

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_active_index"

    @property
    def native_value(self) -> float | None:
        return self.account_data.get("meter", {}).get("active_index")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        meter = self.account_data.get("meter", {})
        return {
            "register": "1.8.0",
            "source": meter.get("active_index_source"),
            "active_meter": meter.get("active_meter"),
            "read_history": meter.get("read_history", []),
        }


class IhidroMonthlyConsumptionSensor(IhidroBaseSensor):
    """Latest monthly electricity consumption."""

    _attr_name = "Consum ultima lună"
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_icon = "mdi:lightning-bolt"

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_monthly_consumption"

    @property
    def native_value(self) -> float | None:
        return self.account_data.get("consumption", {}).get("latest")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        consumption = self.account_data.get("consumption", {})
        attrs: dict[str, Any] = {
            "latest_label": consumption.get("latest_label"),
            "annual_total": consumption.get("annual_total"),
            "months": consumption.get("months", []),
        }
        if consumption.get("last_interval_kwh") is not None:
            attrs["last_interval_kwh"] = consumption.get("last_interval_kwh")
        if consumption.get("last_interval_days") is not None:
            attrs["last_interval_days"] = consumption.get("last_interval_days")
        return attrs


class IhidroReadingWindowSensor(IhidroBaseSensor):
    """Self-reading window status ('Da' / 'Nu')."""

    _attr_name = "Citire permisă"
    _attr_icon = "mdi:calendar-edit"

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_reading_window"

    @property
    def native_value(self) -> str:
        is_open = bool(self.account_data.get("window", {}).get("is_open"))
        return "Da" if is_open else "Nu"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        window = self.account_data.get("window", {})
        return {
            "is_open": bool(window.get("is_open")),
            "opening_date": window.get("opening_date"),
            "closing_date": window.get("closing_date"),
            "next_opening_date": window.get("next_opening_date"),
            "next_closing_date": window.get("next_closing_date"),
        }


class IhidroContractSensor(IhidroBaseSensor):
    """Contract / utility account metadata."""

    _attr_name = "Date contract"
    _attr_icon = "mdi:card-account-details-outline"

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_contract"

    @property
    def native_value(self) -> str:
        return self.uan

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        info = self.account_data.get("account_info", {})
        meter = self.account_data.get("meter", {})
        return {
            "customer_name": info.get("customer_name"),
            "account_number": info.get("account_number"),
            "address": info.get("address"),
            "pod": info.get("pod"),
            "installation_number": info.get("installation_number"),
            "active_meter": meter.get("active_meter"),
            "is_prosumer": bool(self.account_data.get("is_prosumer")),
        }


class IhidroProducedIndexSensor(IhidroBaseSensor):
    """Produced energy meter index (register 1.8.0_P, prosumer only)."""

    _attr_name = "Index energie produsă"
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_icon = "mdi:solar-power"

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_produced_index"

    @property
    def native_value(self) -> float | None:
        return self.account_data.get("meter", {}).get("produced_index")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        meter = self.account_data.get("meter", {})
        return {
            "register": "1.8.0_P",
            "source": meter.get("produced_index_source"),
            "active_meter": meter.get("active_meter"),
        }


class IhidroAnreCompensationSensor(IhidroBaseSensor):
    """ANRE compensation total (prosumer only)."""

    _attr_name = "Compensări ANRE"
    _attr_native_unit_of_measurement = "RON"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_icon = "mdi:cash-refund"

    def __init__(self, coordinator: IhidroDataUpdateCoordinator, uan: str) -> None:
        super().__init__(coordinator, uan)
        self._attr_unique_id = f"{uan}_anre_compensations"

    @property
    def native_value(self) -> float:
        return float(self.account_data.get("anre_total", 0.0))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        comps = self.account_data.get("anre_compensations", [])
        return {
            "count": len(comps),
            "compensations": comps,
        }
