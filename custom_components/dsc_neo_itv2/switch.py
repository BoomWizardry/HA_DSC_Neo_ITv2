"""Switch platform: per-zone bypass toggles.

Each enabled, non-24-hour, non-keyswitch zone gets one ``switch``
entity. Turning the switch on tells the panel to bypass the zone for
the next arm cycle (and stays on until either an arm/disarm cycle
clears it on the panel side or the user toggles it off explicitly).

The integration excludes 24-hour and keyswitch zones from this control.
A known disabled bypass attribute makes the switch unavailable while
preserving the user's registry preferences.

Bypass state is sourced from ``ZoneState.is_bypassed`` (panel-pushed,
not stored locally) so the UI always reflects the panel's truth.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .bypass_policy import allows_bypass_control
from .const import (
    CONN_STATE_CONNECTED,
    SIGNAL_CONNECTION_UPDATE,
    SIGNAL_NEW_ZONE,
    SIGNAL_ZONE_UPDATE,
    SIGNAL_ZONES_PRUNED,
)
from .coordinator import DscNeoCoordinator
from .devices import zone_device

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: DscNeoCoordinator = entry.runtime_data
    seen_zones: set[int] = set()

    def _eligible(zone_no: int) -> bool:
        # Register by type so later attribute changes can reactivate the switch.
        return coordinator.is_zone_enabled(zone_no) and allows_bypass_control(
            coordinator.zone_definitions.get(zone_no), None,
        )

    @callback
    def _on_pruned(numbers: set[int]) -> None:
        seen_zones.difference_update(numbers)

    @callback
    def _on_new_zone(zone_no: int) -> None:
        if zone_no in seen_zones:
            return
        if not _eligible(zone_no):
            return
        seen_zones.add(zone_no)
        async_add_entities([DscNeoZoneBypassSwitch(coordinator, entry, zone_no)])

    initial: list[SwitchEntity] = []
    for zone_no in sorted(coordinator.zones):
        if not _eligible(zone_no):
            continue
        seen_zones.add(zone_no)
        initial.append(DscNeoZoneBypassSwitch(coordinator, entry, zone_no))
    if initial:
        async_add_entities(initial)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, f"{SIGNAL_ZONES_PRUNED}_{entry.entry_id}", _on_pruned,
        )
    )
    entry.async_on_unload(
        async_dispatcher_connect(
            hass, f"{SIGNAL_NEW_ZONE}_{entry.entry_id}", _on_new_zone,
        )
    )


class DscNeoZoneBypassSwitch(SwitchEntity):
    """A togglable bypass for one panel zone.

    On = zone is currently bypassed on the panel (won't trigger an
    intrusion alarm). Off = normal monitoring.
    """
    _attr_entity_registry_enabled_default = False

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_translation_key = "zone_bypass"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: DscNeoCoordinator,
        entry: ConfigEntry,
        zone_number: int,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self.zone_number = zone_number
        self._attr_unique_id = f"{entry.entry_id}_zone_{zone_number}_bypass"
        self._attr_device_info = zone_device(coordinator, entry.entry_id, zone_number)
        self.entity_id = f"switch.dsc_neo_zone_{zone_number:03d}_bypass"

    @property
    def is_on(self) -> bool | None:
        zone = self._coordinator.zones.get(self.zone_number)
        return zone.is_bypassed if zone and zone.bypass_reported else None

    def _eligible(self) -> bool:
        coord = self._coordinator
        return coord.is_zone_enabled(self.zone_number) and allows_bypass_control(
            coord.zone_definitions.get(self.zone_number),
            coord.zone_attributes_functional.get(self.zone_number),
        )

    @property
    def available(self) -> bool:
        return self._coordinator.connection_state == CONN_STATE_CONNECTED and self._eligible()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        zone = self._coordinator.zones.get(self.zone_number)
        if zone is None:
            return {}
        return {
            "zone_number": zone.number,
            "label": zone.label,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set_bypass(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set_bypass(False)

    async def _set_bypass(self, bypass: bool) -> None:
        # Resolve at click time because a config reload can move a zone.
        coord = self._coordinator
        if not self._eligible():
            raise HomeAssistantError("Zone is no longer eligible for the bypass switch")
        partitions = [
            number for number, zones in coord.zone_partition_assignment.items()
            if self.zone_number in zones and coord.is_partition_enabled(number)
        ]
        if len(partitions) != 1:
            raise HomeAssistantError(
                f"Zone {self.zone_number} has no unique enabled partition. "
                "Check panel assignments or use dsc_neo_itv2.bypass_zone "
                "with an explicit partition."
            )
        try:
            await coord.async_bypass_zone(
                partition=partitions[0], zone=self.zone_number, bypass=bypass, from_switch=True,
            )
        except RuntimeError as exc:
            raise HomeAssistantError(str(exc)) from exc

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_ZONE_UPDATE}_{self._entry.entry_id}_{self.zone_number}",
                self.async_write_ha_state,
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_CONNECTION_UPDATE}_{self._entry.entry_id}",
                self.async_write_ha_state,
            )
        )
