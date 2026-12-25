"""Shared availability, device links and dispatcher subscriptions for DSC entities."""
from __future__ import annotations

from collections.abc import Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import CONN_STATE_CONNECTED, SIGNAL_CONNECTION_UPDATE, SIGNAL_ZONE_UPDATE
from .coordinator import DscNeoCoordinator
from .devices import zone_device


class DscNeoEntity(Entity):
    """Update on connection changes and any additional signals from the platform."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _available_offline = False

    def __init__(
        self,
        coordinator: DscNeoCoordinator,
        entry: ConfigEntry,
        *,
        device_info: DeviceInfo | None = None,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._attr_device_info = coordinator.panel_device_info if device_info is None else device_info

    @property
    def available(self) -> bool:
        return self._available_offline or self._coordinator.connection_state == CONN_STATE_CONNECTED

    def _signals(self) -> Iterable[str]:
        """Return full signal names in addition to the connection update."""
        return ()

    async def async_added_to_hass(self) -> None:
        connection = f"{SIGNAL_CONNECTION_UPDATE}_{self._entry.entry_id}"
        for signal in (*self._signals(), connection):
            self.async_on_remove(
                async_dispatcher_connect(self.hass, signal, self.async_write_ha_state)
            )


class DscNeoZoneBase(DscNeoEntity):
    """Link zone sensors and controls to the same device and zone updates."""

    def __init__(
        self, coordinator: DscNeoCoordinator, entry: ConfigEntry, zone_number: int,
    ) -> None:
        super().__init__(
            coordinator, entry, device_info=zone_device(coordinator, entry.entry_id, zone_number),
        )
        self.zone_number = zone_number

    def _signals(self) -> tuple[str, ...]:
        return (f"{SIGNAL_ZONE_UPDATE}_{self._entry.entry_id}_{self.zone_number}",)
