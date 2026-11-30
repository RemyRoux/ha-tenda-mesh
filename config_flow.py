"""Config and options flow for Tenda Mesh."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers import selector

from . import make_api
from .api import MeshData, TendaAuthError, TendaConnectionError, TendaLockedError
from .const import CONF_TRACKED, DOMAIN

_LOGGER = logging.getLogger(__name__)


async def _validate(host: str, password: str) -> tuple[MeshData | None, str | None]:
    """Try the credentials once; always close the test connection."""
    api = make_api(host, password)
    try:
        return await api.fetch(), None
    except TendaAuthError:
        return None, "invalid_auth"
    except TendaLockedError:
        return None, "locked"
    except TendaConnectionError as err:
        _LOGGER.warning("Tenda Mesh: %s", err)
        return None, "cannot_connect"
    finally:
        await api.close()


class TendaMeshConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the controller address and admin password."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            await self.async_set_unique_id(host)
            self._abort_if_unique_id_configured()
            data, error = await _validate(host, user_input[CONF_PASSWORD])
            if error:
                errors["base"] = error
            else:
                assert data is not None
                return self.async_create_entry(
                    title=f"Tenda Mesh ({len(data.nodes)} nodes)",
                    data={CONF_HOST: host, CONF_PASSWORD: user_input[CONF_PASSWORD]},
                    options={CONF_TRACKED: []},
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            _, error = await _validate(entry.data[CONF_HOST], user_input[CONF_PASSWORD])
            if error:
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                )
            }
        )
        return self.async_show_form(step_id="reauth_confirm", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return TendaMeshOptionsFlow()


class TendaMeshOptionsFlow(OptionsFlow):
    """Pick which clients get a 'mesh node' sensor."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        tracked: list[str] = list(self.config_entry.options.get(CONF_TRACKED, []))
        coordinator = getattr(self.config_entry, "runtime_data", None)
        options: dict[str, str] = {}
        if coordinator and coordinator.data:
            for mac, client in sorted(
                coordinator.data.clients.items(), key=lambda kv: kv[1].hostname.lower()
            ):
                options[mac] = f"{client.hostname} ({client.ip}, on {client.node_name})"
        for mac in tracked:  # keep offline ones selectable
            options.setdefault(mac, f"{mac} (offline)")

        schema = vol.Schema(
            {
                vol.Optional(CONF_TRACKED, default=tracked): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(value=k, label=v) for k, v in options.items()
                        ],
                        multiple=True,
                        mode=selector.SelectSelectorMode.LIST,
                    )
                )
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
