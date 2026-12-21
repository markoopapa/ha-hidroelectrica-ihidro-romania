"""Hidroelectrica / iHidro Romania Home Assistant Integration."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import IhidroApiClient
from .const import (
    CONF_PASSWORD,
    CONF_USERNAME,
    DOMAIN,
    PLATFORMS,
    SERVICE_SUBMIT_METER_READING,
    _LOGGER,
)
from .coordinator import IhidroDataUpdateCoordinator

SERVICE_SUBMIT_SCHEMA = vol.Schema(
    {
        vol.Required("reading"): vol.Coerce(float),
        vol.Optional("uan"): cv.string,
        vol.Optional("register", default="1.8.0"): cv.string,
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Hidroelectrica / iHidro Romania from a config entry."""
    session = async_get_clientsession(hass)
    api = IhidroApiClient(
        username=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
        session=session,
    )

    coordinator = IhidroDataUpdateCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    _register_services(hass)
    return True


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


def _register_services(hass: HomeAssistant) -> None:
    """Register domain services once."""
    if hass.services.has_service(DOMAIN, SERVICE_SUBMIT_METER_READING):
        return

    async def handle_submit_reading(call: ServiceCall) -> None:
        reading = float(call.data["reading"])
        target_uan = call.data.get("uan")
        register = call.data.get("register", "1.8.0")

        coordinators: dict[str, IhidroDataUpdateCoordinator] = hass.data.get(DOMAIN, {})
        if not coordinators:
            raise HomeAssistantError("No iHidro accounts configured")

        chosen_coord: IhidroDataUpdateCoordinator | None = None
        chosen_uan: str | None = None

        for coord in coordinators.values():
            data = coord.data or {}
            if target_uan:
                if target_uan in data:
                    chosen_coord = coord
                    chosen_uan = target_uan
                    break
            elif data:
                chosen_coord = coord
                chosen_uan = next(iter(data.keys()))
                break

        if chosen_coord is None or chosen_uan is None:
            raise HomeAssistantError(
                f"Utility account '{target_uan}' not found in configured iHidro entries"
            )

        res = await chosen_coord.async_submit_reading(
            uan=chosen_uan, reading=reading, register=register
        )
        if not res.get("success"):
            raise HomeAssistantError(
                f"Failed to submit meter reading for {chosen_uan}: {res.get('message')}"
            )
        _LOGGER.info("Submitted reading %s (%s) for UAN %s", reading, register, chosen_uan)

    hass.services.async_register(
        DOMAIN,
        SERVICE_SUBMIT_METER_READING,
        handle_submit_reading,
        schema=SERVICE_SUBMIT_SCHEMA,
    )


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        if not hass.data.get(DOMAIN):
            hass.data.pop(f"{DOMAIN}_pending_readings", None)
            hass.services.async_remove(DOMAIN, SERVICE_SUBMIT_METER_READING)
    return unload_ok
