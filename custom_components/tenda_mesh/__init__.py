"""Tenda Mesh: which mesh node each Wi-Fi client is connected to."""

from __future__ import annotations

import logging
from datetime import timedelta

from aiohttp import CookieJar

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import MeshData, TendaAuthError, TendaConnectionError, TendaMeshApi
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]

type TendaMeshConfigEntry = ConfigEntry[TendaMeshCoordinator]


class TendaMeshCoordinator(DataUpdateCoordinator[MeshData]):
    """Polls the mesh controller."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: TendaMeshApi) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.api = api

    async def _async_update_data(self) -> MeshData:
        try:
            return await self.api.fetch()
        except TendaAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except TendaConnectionError as err:
            raise UpdateFailed(str(err)) from err


def make_api(hass: HomeAssistant, host: str, password: str) -> TendaMeshApi:
    """Build an API client with its own cookie jar (the mesh is reached by IP)."""
    session = async_create_clientsession(hass, cookie_jar=CookieJar(unsafe=True))
    return TendaMeshApi(session, host, password)


async def async_setup_entry(hass: HomeAssistant, entry: TendaMeshConfigEntry) -> bool:
    """Set up Tenda Mesh from a config entry."""
    api = make_api(hass, entry.data[CONF_HOST], entry.data[CONF_PASSWORD])
    coordinator = TendaMeshCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: TendaMeshConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: TendaMeshConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
