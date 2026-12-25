"""Binary sensor platform: zones + connectivity indicator."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONN_STATE_CONNECTED,
    SIGNAL_CONNECTION_UPDATE,
    SIGNAL_NEW_ZONE,
    SIGNAL_PARTITION_UPDATE,
    SIGNAL_TROUBLE_UPDATE,
    SIGNAL_ZONE_UPDATE,
    SIGNAL_ZONES_PRUNED,
)
from .coordinator import DscNeoCoordinator
from .devices import partition_device, zone_device
from .dsc_itv2.enums import ZoneStatusFlags
from .dsc_itv2.messages import TROUBLE_GROUP_LABELS
from .wireless_profiles import profile_from_dls_prefix
from .zone_definitions import (
    definition_name,
    device_class_for_definition,
    is_24_hour_zone,
    is_fire_zone,
    is_interior_zone,
    is_keyswitch,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: DscNeoCoordinator = entry.runtime_data
    seen_zones: set[int] = set()
    seen_diagnostics: set[int] = set()

    def _diagnostics(number: int) -> list[BinarySensorEntity]:
        if number in seen_diagnostics or not coordinator.is_zone_enabled(number):
            return []
        if is_keyswitch(coordinator.zone_definitions.get(number, 0)):
            return []
        if not _enrolled(coordinator, number):
            return []
        seen_diagnostics.add(number)
        return [
            DscNeoZoneDiagnostic(coordinator, entry, number, battery=battery)
            for battery in (False, True)
        ]

    @callback
    def _on_pruned(numbers: set[int]) -> None:
        seen_zones.difference_update(numbers)
        seen_diagnostics.difference_update(numbers)

    @callback
    def _on_new_zone(zone_no: int) -> None:
        if zone_no in seen_zones:
            return
        if not coordinator.is_zone_enabled(zone_no):
            return
        if is_keyswitch(coordinator.zone_definitions.get(zone_no, 0)):
            return
        seen_zones.add(zone_no)
        async_add_entities([DscNeoZoneEntity(coordinator, entry, zone_no), *_diagnostics(zone_no)])

    initial: list[BinarySensorEntity] = []
    for zone_no in sorted(coordinator.zones):
        if not coordinator.is_zone_enabled(zone_no):
            continue
        # Skip keyswitch zones: they're control inputs, not sensors.
        if is_keyswitch(coordinator.zone_definitions.get(zone_no, 0)):
            continue
        seen_zones.add(zone_no)
        initial.append(DscNeoZoneEntity(coordinator, entry, zone_no))
        initial.extend(_diagnostics(zone_no))
    initial.append(DscNeoConnectionSensor(coordinator, entry))
    # Diagnostic trouble bitmap: one entity per documented group
    # (matches the panel's [*][2] trouble menu) plus an aggregate.
    initial.append(DscNeoTroubleAnyEntity(coordinator, entry))
    for group_id, group_label in TROUBLE_GROUP_LABELS.items():
        initial.append(
            DscNeoTroubleGroupEntity(coordinator, entry, group_id, group_label)
        )

    # Per-partition substate entities (alarm/fire-pre-alert/etc.).
    seen_partitions: set[int] = set()

    def _build_partition_entities(partition_no: int) -> list[BinarySensorEntity]:
        if partition_no in seen_partitions:
            return []
        if not coordinator.is_partition_enabled(partition_no):
            return []
        seen_partitions.add(partition_no)
        return [
            cls(coordinator, entry, partition_no)
            for cls in _PARTITION_SUBSTATE_CLASSES
        ]

    for partition_no in sorted(coordinator.partitions):
        initial.extend(_build_partition_entities(partition_no))

    async_add_entities(initial)

    @callback
    def _check_new_entities() -> None:
        new: list[BinarySensorEntity] = []
        for partition_no in sorted(coordinator.partitions):
            new.extend(_build_partition_entities(partition_no))
        # A manual config read can discover enrollment after entity setup.
        for number in sorted(seen_zones - seen_diagnostics):
            new.extend(_diagnostics(number))
        if new:
            async_add_entities(new)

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
    entry.async_on_unload(
        async_dispatcher_connect(
            hass, f"{SIGNAL_CONNECTION_UPDATE}_{entry.entry_id}",
            _check_new_entities,
        )
    )


def _resolve_device_class(
    definition: int | None, prefix: str | None,
) -> BinarySensorDeviceClass:
    """Preserve specific panel functions, then use the enrolled hardware."""
    specific = device_class_for_definition(definition or 0)
    if specific:
        return BinarySensorDeviceClass(specific)
    hardware = profile_from_dls_prefix(prefix).device_class
    if hardware:
        return BinarySensorDeviceClass(hardware)
    if definition and is_interior_zone(definition):
        return BinarySensorDeviceClass.MOTION
    return BinarySensorDeviceClass.OPENING


def _enrolled(coord: DscNeoCoordinator, number: int) -> bool:
    profile = profile_from_dls_prefix(coord.wireless_prefixes.get(number))
    return profile.enrollment == "enrolled"


class _ZoneSensor(BinarySensorEntity):
    """Subscribe only to this zone and connection changes."""

    _attr_should_poll = False
    _attr_has_entity_name = True
    _entry: ConfigEntry
    zone_number: int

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


class DscNeoZoneDiagnostic(_ZoneSensor):
    """Independent trouble flag on an enrolled wireless zone."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self, coordinator: DscNeoCoordinator, entry: ConfigEntry, number: int, *, battery: bool,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self.zone_number = number
        self._battery = battery
        key = "low_battery" if battery else "tamper"
        if battery:
            self._attr_translation_key = "zone_low_battery"
        else:
            self._attr_translation_key = "zone_tamper"
        self._attr_unique_id = f"{entry.entry_id}_zone_{number}_{key}"
        self.entity_id = f"binary_sensor.dsc_neo_zone_{number:03d}_{key}"
        self._attr_device_info = zone_device(coordinator, entry.entry_id, number)
        self._attr_device_class = (
            BinarySensorDeviceClass.BATTERY if battery else BinarySensorDeviceClass.TAMPER
        )

    @property
    def available(self) -> bool:
        coord = self._coordinator
        return (
            coord.connection_state == CONN_STATE_CONNECTED
            and coord.is_zone_enabled(self.zone_number)
            and not is_keyswitch(coord.zone_definitions.get(self.zone_number, 0))
            and _enrolled(coord, self.zone_number)
        )

    @property
    def is_on(self) -> bool | None:
        zone = self._coordinator.zones.get(self.zone_number)
        if zone is None:
            return None
        complete = self._coordinator.has_zone_snapshot(self.zone_number)
        if self._battery:
            return zone.is_low_battery if complete or zone.battery_reported else None
        return zone.is_tamper if complete or zone.tamper_reported else None


class DscNeoZoneEntity(_ZoneSensor):
    """One HA binary_sensor per panel zone."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: DscNeoCoordinator,
        entry: ConfigEntry,
        zone_number: int,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self.zone_number = zone_number
        self._attr_unique_id = f"{entry.entry_id}_zone_{zone_number}"
        # First-registration suggestion. HA keeps the registered ID for this unique ID.
        self.entity_id = f"binary_sensor.dsc_neo_zone_{zone_number:03d}"
        self._attr_device_info = zone_device(coordinator, entry.entry_id, zone_number)

    # The primary entity inherits the device name, including any HA override.
    _attr_name = None

    @property
    def device_class(self) -> BinarySensorDeviceClass | None:
        return _resolve_device_class(
            self._coordinator.zone_definitions.get(self.zone_number),
            self._coordinator.wireless_prefixes.get(self.zone_number),
        )

    @property
    def is_on(self) -> bool | None:
        zone = self._coordinator.zones.get(self.zone_number)
        return zone.is_open if zone and zone.open_reported else None

    @property
    def available(self) -> bool:
        # An entity becomes unavailable if either the panel-config
        # cache says this zone is disabled (e.g. it was set to NullZone
        # at the keypad and then "Reload panel config" was pressed) OR
        # the panel itself is currently disconnected.
        coord = self._coordinator
        return (
            coord.connection_state == CONN_STATE_CONNECTED
            and coord.is_zone_enabled(self.zone_number)
            and not is_keyswitch(coord.zone_definitions.get(self.zone_number, 0))
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        zone = self._coordinator.zones.get(self.zone_number)
        if zone is None:
            return {}
        definition = self._coordinator.zone_definitions.get(self.zone_number, 0)
        prefix = self._coordinator.wireless_prefixes.get(self.zone_number)
        profile = profile_from_dls_prefix(prefix)
        reported = self._coordinator.has_zone_snapshot(self.zone_number)
        # ``is_open`` is intentionally omitted: it duplicates ``is_on``.
        return {
            "zone_number": zone.number,
            "wireless_enrollment": profile.enrollment,
            "wireless_enrollment_changed": self._coordinator.enrollment_changed.get(self.zone_number),
            "wireless_prefix": prefix if profile.enrollment == "enrolled" else None,
            "wireless_family": profile.family or None,
            "label": zone.label,
            "zone_definition": definition,
            "zone_type": definition_name(definition) if definition else None,
            "is_fire_zone": is_fire_zone(definition),
            "is_24_hour_zone": is_24_hour_zone(definition),
            "is_tamper": zone.is_tamper if reported or zone.tamper_reported else None,
            "is_trouble": zone.is_trouble,
            "is_low_battery": zone.is_low_battery if reported or zone.battery_reported else None,
            "is_alarm": zone.is_alarm,
            "is_bypassed": zone.is_bypassed if zone.bypass_reported else None,
            "is_delinquent": bool(zone.raw_status & ZoneStatusFlags.Delinquency) if reported else None,
            "is_alarm_in_memory": bool(zone.raw_status & ZoneStatusFlags.AlarmMemory) if reported else None,
            "raw_status": f"0x{zone.raw_status:02X}",
        }


class DscNeoConnectionSensor(BinarySensorEntity):
    """Connectivity indicator: on = panel is currently connected."""

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "panel_connection"

    def __init__(
        self, coordinator: DscNeoCoordinator, entry: ConfigEntry,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_connection"
        self._attr_device_info = coordinator.panel_device_info

    @property
    def is_on(self) -> bool:
        return self._coordinator.connection_state == CONN_STATE_CONNECTED

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # Firmware is exposed via DscNeoFirmwareSensor and the device
        # registry ``sw_version`` field; not duplicated here.
        return {
            "connection_state": self._coordinator.connection_state,
            "session_id": self._coordinator.panel_session_id,
            "host": self._coordinator.host,
            "port": self._coordinator.port,
        }

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_CONNECTION_UPDATE}_{self._entry.entry_id}",
                self.async_write_ha_state,
            )
        )


class _DscNeoTroubleBase(BinarySensorEntity):
    """Common plumbing for system-trouble binary_sensors."""

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self, coordinator: DscNeoCoordinator, entry: ConfigEntry,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self._attr_device_info = coordinator.panel_device_info

    @property
    def available(self) -> bool:
        return self._coordinator.connection_state == CONN_STATE_CONNECTED

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_TROUBLE_UPDATE}_{self._entry.entry_id}",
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


class DscNeoTroubleAnyEntity(_DscNeoTroubleBase):
    """Require full documented coverage before reporting all clear."""

    _attr_translation_key = "system_trouble"

    def __init__(
        self, coordinator: DscNeoCoordinator, entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator, entry)
        self._attr_unique_id = f"{entry.entry_id}_trouble_any"

    @property
    def is_on(self) -> bool | None:
        trouble = self._coordinator.trouble
        if trouble.any_active:
            return True
        return False if TROUBLE_GROUP_LABELS.keys() <= trouble.groups.keys() else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        groups = self._coordinator.trouble.groups
        return {
            "active_groups": [
                {
                    "group": gid,
                    "label": TROUBLE_GROUP_LABELS.get(gid, f"Trouble {gid:02d}"),
                    "bitmap": f"0x{val:02X}",
                }
                for gid, val in sorted(groups.items())
                if val != 0
            ],
            "raw_groups": {
                str(gid): f"0x{val:02X}" for gid, val in sorted(groups.items())
            },
        }


class DscNeoTroubleGroupEntity(_DscNeoTroubleBase):
    """One entity per documented trouble group (Trouble 01..12).

    Exposes the panel's per-group bitmap so an automation can react to,
    e.g., only AC trouble or only Communications trouble. The raw byte
    is surfaced as an attribute so users can correlate which sub-item
    is active against the manual's Table 4-4 until we decode the
    bit-to-item mapping per firmware.
    """
    _attr_entity_registry_enabled_default = False

    _attr_translation_key = "trouble_group"

    def __init__(
        self,
        coordinator: DscNeoCoordinator,
        entry: ConfigEntry,
        group_id: int,
        group_label: str,
    ) -> None:
        super().__init__(coordinator, entry)
        self._group_id = group_id
        self._group_label = group_label
        self._attr_unique_id = f"{entry.entry_id}_trouble_group_{group_id:02d}"
        self._attr_translation_placeholders = {"group": group_label}

    @property
    def is_on(self) -> bool | None:
        val = self._coordinator.trouble.groups.get(self._group_id)
        return bool(val) if val is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        val = self._coordinator.trouble.groups.get(self._group_id)
        bits_set = [i for i in range(8) if val & (1 << i)] if val is not None else None
        return {
            "group_id": self._group_id,
            "group_label": self._group_label,
            "bitmap": f"0x{val:02X}" if val is not None else None,
            "bits_set": bits_set,
        }


# ---------------------------------------------------------------------------
# Per-partition substate binary_sensors
# ---------------------------------------------------------------------------


class _DscNeoPartitionSubstateBase(BinarySensorEntity):
    """Common plumbing for per-partition substate binary_sensors."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    # Subclasses set these:
    _kind: str = ""              # used in unique_id
    _label: str = ""             # human label
    _attr_device_class: BinarySensorDeviceClass | None = None
    _attr_entity_category: EntityCategory | None = None

    def __init__(
        self,
        coordinator: DscNeoCoordinator,
        entry: ConfigEntry,
        partition_number: int,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self.partition_number = partition_number
        self._attr_unique_id = (
            f"{entry.entry_id}_partition_{partition_number}_{self._kind}"
        )
        self._attr_device_info = partition_device(coordinator, entry.entry_id, partition_number)
        self._attr_name = self._label
        self.entity_id = f"binary_sensor.dsc_neo_partition_{partition_number:02d}_{self._kind}"

    @property
    def available(self) -> bool:
        return self._coordinator.connection_state == CONN_STATE_CONNECTED

    def _state_value(self) -> bool:
        raise NotImplementedError

    @property
    def is_on(self) -> bool | None:
        return self._state_value()

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_PARTITION_UPDATE}_{self._entry.entry_id}_{self.partition_number}",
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


class _PartitionAlarmSensor(_DscNeoPartitionSubstateBase):
    """Report an active alarm immediately, but wait for status before reporting off."""

    @property
    def is_on(self) -> bool | None:
        if self._state_value():
            return True
        part = self._coordinator.partitions.get(self.partition_number)
        if part is None or not part.alarm_status_received or part.alarm_kind_unknown:
            return None
        return False


class DscNeoPartitionAlarmAny(_PartitionAlarmSensor):
    """On when the partition is currently in any alarm condition."""
    _attr_entity_registry_enabled_default = False
    _kind = "alarm"
    _label = "Alarm"
    _attr_translation_key = "partition_alarm"
    _attr_device_class = BinarySensorDeviceClass.SAFETY

    def _state_value(self) -> bool:
        part = self._coordinator.partitions.get(self.partition_number)
        return bool(part and part.is_in_alarm)


class DscNeoPartitionFireAlarm(_PartitionAlarmSensor):
    """On when the partition is in alarm and the cause is a fire zone."""
    _kind = "fire_alarm"
    _label = "Fire alarm"
    _attr_translation_key = "partition_fire_alarm"
    _attr_device_class = BinarySensorDeviceClass.SMOKE

    def _state_value(self) -> bool:
        part = self._coordinator.partitions.get(self.partition_number)
        return bool(part and part.is_fire_alarm)


class DscNeoPartitionBurglaryAlarm(_PartitionAlarmSensor):
    """On when the partition is in alarm and an assigned intrusion zone is active."""
    _kind = "burglary_alarm"
    _label = "Burglary alarm"
    _attr_translation_key = "partition_burglary_alarm"
    _attr_device_class = BinarySensorDeviceClass.SAFETY

    def _state_value(self) -> bool:
        part = self._coordinator.partitions.get(self.partition_number)
        return bool(part and part.is_burglary_alarm)


class DscNeoPartitionFirePreAlert(_DscNeoPartitionSubstateBase):
    """On during the fire pre-alert verify window before a full fire alarm."""
    _kind = "fire_pre_alert"
    _label = "Fire pre-alert"
    _attr_translation_key = "partition_fire_pre_alert"
    _attr_device_class = BinarySensorDeviceClass.SMOKE

    @property
    def is_on(self) -> bool | None:
        part = self._coordinator.partitions.get(self.partition_number)
        if part is None or not part.pre_alert_status_received:
            return None
        return part.is_fire_pre_alert


class DscNeoPartitionAlarmInMemory(_DscNeoPartitionSubstateBase):
    """On when there is an alarm in memory (cleared by next arm cycle)."""
    _kind = "alarm_in_memory"
    _label = "Alarm in memory"
    _attr_translation_key = "partition_alarm_in_memory"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def _state_value(self) -> bool:
        part = self._coordinator.partitions.get(self.partition_number)
        return bool(part and part.is_alarm_in_memory)


class DscNeoPartitionTrouble(_DscNeoPartitionSubstateBase):
    """On when the partition has any trouble condition.

    Source bits (whichever arrives first wins):
      * ``ModulePartitionStatus`` status-byte-2 bit 0x02 (``TroublesPresent``)
      * Unsolicited cmd 0x023F (``NotificationPartitionTroubleStatus``)

    This is a coarse "something is wrong" indicator. Per-group detail
    (AC loss, low battery, cellular, ...) only populates when the panel
    firmware supports ``ModuleStatus_System_Trouble_Status_New``
    (cmd 0x0822); older TL280 firmware does not.
    """
    _kind = "trouble"
    _label = "Trouble"
    _attr_translation_key = "partition_trouble"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def _state_value(self) -> bool:
        part = self._coordinator.partitions.get(self.partition_number)
        return bool(part and part.is_trouble)


class DscNeoPartitionExitDelay(_DscNeoPartitionSubstateBase):
    """On during the exit-delay countdown after an arm command."""
    _attr_entity_registry_enabled_default = False
    _kind = "exit_delay"
    _label = "Exit delay"
    _attr_translation_key = "partition_exit_delay"
    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def _state_value(self) -> bool:
        part = self._coordinator.partitions.get(self.partition_number)
        return bool(part and part.is_exit_delay)


class DscNeoPartitionEntryDelay(_DscNeoPartitionSubstateBase):
    """On during the entry-delay countdown after a delay-zone trips."""
    _attr_entity_registry_enabled_default = False
    _kind = "entry_delay"
    _label = "Entry delay"
    _attr_translation_key = "partition_entry_delay"
    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def _state_value(self) -> bool:
        part = self._coordinator.partitions.get(self.partition_number)
        return bool(part and part.is_entry_delay)


class DscNeoPartitionReadyToArm(_DscNeoPartitionSubstateBase):
    """On when the partition is ready to arm (no open zones)."""
    _kind = "ready"
    _label = "Ready to arm"
    _attr_translation_key = "partition_ready"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def _state_value(self) -> bool:
        part = self._coordinator.partitions.get(self.partition_number)
        return bool(part and part.is_ready)


class DscNeoPartitionChimeEnabled(_DscNeoPartitionSubstateBase):
    """On when door chime is enabled for this partition."""
    _attr_entity_registry_enabled_default = False
    _kind = "chime_enabled"
    _label = "Door chime enabled"
    _attr_translation_key = "partition_chime"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool | None:
        part = self._coordinator.partitions.get(self.partition_number)
        if part is None or not (part.alarm_status_received or part.chime_reported):
            return None
        return part.is_door_chime_enabled


class DscNeoPartitionProgrammingMode(_DscNeoPartitionSubstateBase):
    """On when the keypad is in installer programming mode."""
    _attr_entity_registry_enabled_default = False
    _kind = "programming_mode"
    _label = "Installer programming"
    _attr_translation_key = "partition_programming"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def _state_value(self) -> bool:
        part = self._coordinator.partitions.get(self.partition_number)
        return bool(part and part.is_programming_mode)


# Order matters for friendly UI grouping; the alarm-related ones come first.
_PARTITION_SUBSTATE_CLASSES = (
    DscNeoPartitionAlarmAny,
    DscNeoPartitionFireAlarm,
    DscNeoPartitionBurglaryAlarm,
    DscNeoPartitionFirePreAlert,
    DscNeoPartitionAlarmInMemory,
    DscNeoPartitionTrouble,
    DscNeoPartitionExitDelay,
    DscNeoPartitionEntryDelay,
    DscNeoPartitionReadyToArm,
    DscNeoPartitionChimeEnabled,
    DscNeoPartitionProgrammingMode,
)
