"""Alarm-control-panel platform: one entity per panel partition."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
    CodeFormat,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_PIN_USE,
    CONF_STAY_ARMING,
    CONF_USER_PIN,
    CONN_STATE_CONNECTED,
    PIN_USE_BOTH,
    PIN_USES_ARM,
    PIN_USES_DISARM,
    SIGNAL_CONNECTION_UPDATE,
    SIGNAL_PARTITION_UPDATE,
    SIGNAL_ZONES_CHANGED,
    STAY_ARMING_NO_ENTRY_DELAY,
)
from .coordinator import DscNeoCoordinator
from .devices import partition_device
from .dsc_itv2.enums import ArmingMode

_LOGGER = logging.getLogger(__name__)

# Initially expose partition 1 only. When the panel reports a partition
# we hadn't seen, that's surfaced via SIGNAL_CONNECTION_UPDATE and we
# add it dynamically.
_DEFAULT_PARTITIONS = (1,)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: DscNeoCoordinator = entry.runtime_data
    added: set[int] = set()

    @callback
    def _add_missing() -> None:
        new = []
        # Cached membership survives the handshake clearing live state.
        known = set(coordinator.partitions)
        known.update(n for n, enabled in coordinator.partition_enabled.items() if enabled)
        for n in sorted(known):
            if n in added:
                continue
            if not coordinator.is_partition_enabled(n):
                continue
            new.append(DscNeoPartitionEntity(coordinator, entry, n))
        for ent in new:
            added.add(ent.partition_number)
        if new:
            async_add_entities(new)

    # Seed partition 1 if we don't yet know which are enabled. Once
    # installer-config arrives, _add_missing will fill in the rest.
    initial: list[DscNeoPartitionEntity] = []
    for n in _DEFAULT_PARTITIONS:
        if coordinator.is_partition_enabled(n):
            initial.append(DscNeoPartitionEntity(coordinator, entry, n))
    for ent in initial:
        added.add(ent.partition_number)
        coordinator._touch_partition(ent.partition_number)
    if initial:
        async_add_entities(initial)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass, f"{SIGNAL_CONNECTION_UPDATE}_{entry.entry_id}", _add_missing,
        )
    )
    # A connection signal may already have fired before platform setup.
    _add_missing()


class DscNeoPartitionEntity(AlarmControlPanelEntity):
    """One HA alarm-control-panel entity per panel partition."""

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_translation_key = "partition"
    _attr_supported_features = (
        AlarmControlPanelEntityFeature.ARM_AWAY
        | AlarmControlPanelEntityFeature.ARM_HOME
        | AlarmControlPanelEntityFeature.ARM_NIGHT
    )

    def __init__(
        self,
        coordinator: DscNeoCoordinator,
        entry: ConfigEntry,
        partition_number: int,
    ) -> None:
        self._coordinator = coordinator
        self._entry = entry
        self.partition_number = partition_number
        self._attr_unique_id = f"{entry.entry_id}_partition_{partition_number}"
        self._attr_device_info = partition_device(coordinator, entry.entry_id, partition_number)
        self.entity_id = f"alarm_control_panel.dsc_neo_partition_{partition_number:02d}"
        # Stored PIN: pin_use says which actions it does without a code
        # ("both" = arm and disarm, the default; "disarm_only"; "arm_only";
        # "none"). An action it doesn't cover needs a code typed in HA.
        # Without a stored PIN, HA prompts for a code for every action.
        stored_pin = entry.data.get(CONF_USER_PIN, "") or ""
        pin_use = entry.data.get(CONF_PIN_USE) or PIN_USE_BOTH
        self._arm_pin = stored_pin if pin_use in PIN_USES_ARM else ""
        self._disarm_pin = stored_pin if pin_use in PIN_USES_DISARM else ""
        self._attr_code_arm_required = not bool(self._arm_pin)
        # Keep the keypad whenever any action needs a code. An action the
        # stored PIN covers then works with an empty code.
        needs_code = not (self._arm_pin and self._disarm_pin)
        self._attr_code_format = CodeFormat.NUMBER if needs_code else None
        self._stay_mode = (
            ArmingMode.StayArmWithNoEntryDelay
            if entry.data.get(CONF_STAY_ARMING) == STAY_ARMING_NO_ENTRY_DELAY
            else ArmingMode.StayArm
        )

    _attr_name = None

    @property
    def alarm_state(self) -> AlarmControlPanelState | None:
        part = self._coordinator.partitions.get(self.partition_number)
        if part is None:
            # A connected transport alone cannot establish disarmed status.
            return None
        if part.is_in_alarm:
            return AlarmControlPanelState.TRIGGERED
        if part.is_entry_delay:
            return AlarmControlPanelState.PENDING
        if part.is_exit_delay:
            return AlarmControlPanelState.ARMING
        if part.is_armed:
            mode = part.arming_mode
            if mode in (
                int(ArmingMode.StayArm),
                int(ArmingMode.StayArmWithNoEntryDelay),
                int(ArmingMode.InstantStayArm),
            ):
                return AlarmControlPanelState.ARMED_HOME
            if mode in (
                int(ArmingMode.NightArm),
                int(ArmingMode.NightArmWithNoEntryDelay),
            ):
                return AlarmControlPanelState.ARMED_NIGHT
            return AlarmControlPanelState.ARMED_AWAY
        if part.arm_state_received:
            return AlarmControlPanelState.DISARMED
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        part = self._coordinator.partitions.get(self.partition_number)
        if part is None:
            return {}
        # Zone membership comes from the decoded partition-zone assignment
        # table (sections [201]..[208]) when available; otherwise falls
        # back to "partition 1 owns every zone, others own none".
        partition_zones = set(
            self._coordinator.zones_for_partition(self.partition_number)
        )
        zones = self._coordinator.zones
        open_zones = [
            {"zone": zn, "label": zones[zn].label}
            for zn in sorted(partition_zones)
            if zn in zones and zones[zn].is_open
        ]
        bypassed_zones = [
            {"zone": zn, "label": zones[zn].label}
            for zn in sorted(partition_zones)
            if zn in zones and zones[zn].is_bypassed
        ]
        members = self._coordinator.zone_count_members(self.partition_number)

        kind_known = part.alarm_status_received and not part.alarm_kind_unknown

        def flag(value: bool, received: bool) -> bool | None:
            # Positive events can precede the snapshot that confirms a clear.
            return value if received or value else None

        return {
            "partition_number": self.partition_number,
            "label": part.label,
            "is_ready": flag(part.is_ready, part.snapshot_received),
            "is_entry_delay": flag(part.is_entry_delay, part.snapshot_received),
            "is_exit_delay": flag(part.is_exit_delay, part.snapshot_received),
            "is_in_alarm": flag(part.is_in_alarm, part.alarm_status_received),
            "is_burglary_alarm": flag(part.is_burglary_alarm, kind_known),
            "is_fire_alarm": flag(part.is_fire_alarm, kind_known),
            "is_fire_pre_alert": flag(part.is_fire_pre_alert, part.pre_alert_status_received),
            "is_alarm_in_memory": flag(part.is_alarm_in_memory, part.memory_known),
            "is_trouble": flag(part.is_trouble, part.alarm_status_received),
            "is_programming_mode": flag(part.is_programming_mode, part.alarm_status_received),
            "is_door_chime_enabled": flag(
                part.is_door_chime_enabled, part.alarm_status_received or part.chime_reported,
            ),
            "open_zone_count": None if members is None else sum(zones[z].is_open for z in members),
            "bypassed_zone_count": (
                None if members is None else sum(zones[z].is_bypassed for z in members)
            ),
            "is_walk_test": part.is_walk_test,
            "is_audible_bell": part.is_audible_bell,
            "is_quick_exit": part.is_quick_exit,
            "is_bypassed": part.is_bypassed,
            "exit_delay_seconds": part.exit_delay_seconds,
            "entry_delay_seconds": part.entry_delay_seconds,
            "last_user_id": part.last_user_id,
            "open_zones": open_zones,
            "bypassed_zones": bypassed_zones,
            "raw_status1": f"0x{part.raw_status1:02X}",
            "raw_status2": f"0x{part.raw_status2:02X}",
            "raw_status3": f"0x{part.raw_status3:02X}",
        }

    @property
    def available(self) -> bool:
        return self._coordinator.connection_state == CONN_STATE_CONNECTED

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
        # The ``open_zones`` attribute follows the zones themselves.
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_ZONES_CHANGED}_{self._entry.entry_id}",
                self.async_write_ha_state,
            )
        )

    # ---- arm/disarm actions ----

    def _arm_code(self, supplied: str | None) -> str:
        code = (supplied or "").strip() or self._arm_pin
        if not code:
            # Never send an empty code: the panel could quick-arm on it.
            raise ServiceValidationError("Arming needs a code")
        return code

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        await self._coordinator.async_arm_partition(
            self.partition_number, ArmingMode.AwayArm, self._arm_code(code),
        )

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        await self._coordinator.async_arm_partition(
            self.partition_number, self._stay_mode, self._arm_code(code),
        )

    async def async_alarm_arm_night(self, code: str | None = None) -> None:
        await self._coordinator.async_arm_partition(
            self.partition_number, ArmingMode.NightArm, self._arm_code(code),
        )

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        pin = (code or "").strip() or self._disarm_pin
        if not pin:
            raise ServiceValidationError("Disarming needs a code")
        await self._coordinator.async_disarm_partition(self.partition_number, pin)
