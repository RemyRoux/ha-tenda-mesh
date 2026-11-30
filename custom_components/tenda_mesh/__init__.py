"""Tenda Mesh: which mesh node each Wi-Fi client is connected to."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import MeshData, TendaAuthError, TendaConnectionError, TendaMeshApi
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, MAX_BACKOFF_INTERVAL

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]

type TendaMeshConfigEntry = ConfigEntry[TendaMeshCoordinator]


class TendaMeshCoordinator(DataUpdateCoordinator[MeshData]):
    """Polls the mesh controller, backing off while it keeps failing."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: TendaMeshApi) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.api = api
        self._failures = 0

    async def _async_update_data(self) -> MeshData:
        try:
            data = await self.api.fetch()
        except TendaAuthError as err:
            # Stops polling and asks for the password: no further login attempts.
            raise ConfigEntryAuthFailed(str(err)) from err
        except TendaConnectionError as err:
            self._failures += 1
            delay = min(DEFAULT_SCAN_INTERVAL * 2**self._failures, MAX_BACKOFF_INTERVAL)
            self.update_interval = timedelta(seconds=delay)
            raise UpdateFailed(f"{err} (next try in {delay} s)") from err
        if self._failures:
            self._failures = 0
            self.update_interval = timedelta(seconds=DEFAULT_SCAN_INTERVAL)
        return data


def make_api(host: str, password: str) -> TendaMeshApi:
    """Build an API client. The caller must close() it."""
    return TendaMeshApi(host, password)


async def async_setup_entry(hass: HomeAssistant, entry: TendaMeshConfigEntry) -> bool:
    """Set up Tenda Mesh from a config entry."""
    api = make_api(entry.data[CONF_HOST], entry.data[CONF_PASSWORD])
    entry.async_on_unload(api.close)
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
