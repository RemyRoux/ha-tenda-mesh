"""Sensors: one per mesh node (client count) and one per tracked client (its node)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import TendaMeshConfigEntry, TendaMeshCoordinator
from .const import CONF_TRACKED, DOMAIN

OFFLINE = "not_connected"


async def async_setup_entry(
    hass: HomeAssistant, entry: TendaMeshConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        NodeClientsSensor(coordinator, entry, sn) for sn in coordinator.data.nodes
    ]
    for mac in entry.options.get(CONF_TRACKED, []):
        entities.append(ClientNodeSensor(coordinator, entry, mac))
    async_add_entities(entities)


class _Base(CoordinatorEntity[TendaMeshCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: TendaMeshCoordinator, entry: TendaMeshConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry


class NodeClientsSensor(_Base):
    """How many clients a mesh node serves."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:access-point"
    _attr_native_unit_of_measurement = "clients"

    def __init__(self, coordinator, entry, sn: str) -> None:
        super().__init__(coordinator, entry)
        node = coordinator.data.nodes[sn]
        self._sn = sn
        self._attr_unique_id = f"{entry.entry_id}_node_{sn}_clients"
        self._attr_name = "Clients"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, sn)},
            name=f"Mesh node {node.name}",
            manufacturer="Tenda",
            model="Mesh node",
            serial_number=sn,
        )

    @property
    def native_value(self) -> int | None:
        node = self.coordinator.data.nodes.get(self._sn)
        return len(node.clients) if node else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        node = self.coordinator.data.nodes.get(self._sn)
        if not node:
            return {}
        clients = self.coordinator.data.clients
        return {
            "node_type": node.node_type,
            "clients": sorted(
                f"{clients[m].hostname} ({clients[m].ip})" for m in node.clients if m in clients
            ),
        }


class ClientNodeSensor(_Base):
    """Which mesh node a client is connected to."""

    _attr_icon = "mdi:lan-connect"

    def __init__(self, coordinator, entry, mac: str) -> None:
        super().__init__(coordinator, entry)
        self._mac = mac.lower()
        client = coordinator.data.clients.get(self._mac)
        label = client.hostname if client else self._mac
        self._attr_unique_id = f"{entry.entry_id}_client_{self._mac}_node"
        self._attr_name = f"{label} mesh node"

    @property
    def native_value(self) -> str:
        client = self.coordinator.data.clients.get(self._mac)
        return client.node_name if client else OFFLINE

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        client = self.coordinator.data.clients.get(self._mac)
        if not client:
            return {"mac": self._mac}
        return {
            "mac": self._mac,
            "hostname": client.hostname,
            "ip": client.ip,
            "node_sn": client.node_sn,
            "node_ip": client.node_ip,
            "band": client.band,
            "link_rate_mbps": client.link_rate,
            "connected_seconds": client.connected_seconds,
        }
