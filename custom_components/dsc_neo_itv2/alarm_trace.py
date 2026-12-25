"""Alarm, recovery and read-only session evidence for the passive diagnostic recorder."""

from __future__ import annotations

from enum import StrEnum, auto
from typing import TYPE_CHECKING, Any

from .diagnostic_recorder import DiagnosticRecorder
from .dsc_itv2 import messages as m
from .dsc_itv2.enums import ArmingMode, ProgrammingMode, ZoneStatusFlags
from .zone_definitions import BURGLARY_DEFINITIONS, FIRE_DEFINITIONS

if TYPE_CHECKING:
    from .coordinator import DscNeoCoordinator


class TraceStep(StrEnum):
    """Fixed labels only. Never pass request data or exception text."""

    STALE_NOTIFICATION_IGNORED = auto()
    DISARM_CHECK_QUEUED = auto()
    RECOVERY_CANCEL_REQUESTED = auto()
    RECOVERY_SKIPPED = auto()
    RECOVERY_OFFLINE = auto()
    RECOVERY_SENT = auto()
    RECOVERY_FAILED = auto()
    PROGRAMMING_BEGIN = auto()
    ENTER_SENT = auto()
    READ_BODY_RETURNED = auto()
    EXIT_SENT = auto()
    EXIT_OFFLINE = auto()
    SESSION_CLEANUP = auto()
    REQUEST_INTERRUPTED = auto()
    REPLY_TIMEOUT = auto()


class BypassOutcome(StrEnum):
    BYPASS_CONFIRMED = auto()
    BYPASS_TIMEOUT = auto()


class AlarmTrace(DiagnosticRecorder):
    """Observe alarm classification without retaining packets or identifiers."""

    FORMAT = "dsc_neo_itv2.alarm-trace/7"
    _target: int | None = None

    def stop(self, reason: str = "stopped") -> None:
        self._target = None
        super().stop(reason)

    def clear(self) -> None:
        self._target = None
        super().clear()

    def _zone(self, panel: DscNeoCoordinator, number: int) -> dict[str, Any]:
        definition = panel.zone_definitions.get(number)
        category = (
            "fire"
            if definition in FIRE_DEFINITIONS
            else "burglary"
            if definition in BURGLARY_DEFINITIONS
            else "other"
        )
        return {
            "zone": self._alias("z", number),
            "category": category,
            "members": [
                self._alias("p", p)
                for p, zones in panel.zone_partition_assignment.items()
                if number in zones
            ],
        }

    def _project(
        self, panel: DscNeoCoordinator, msg: object, *, initial: bool
    ) -> dict[str, Any] | None:
        # Only these inputs may appear. No repr, raw packets, labels or user data.
        row: dict[str, Any] = {}
        if isinstance(msg, m.SingleZoneBypassWrite):
            # Follow one target through late reports, never the full zone inventory.
            self._target = msg.zone_number
            return {
                "event": "bypass_request",
                "zone": self._alias("z", self._target),
                "requested": bool(msg.bypass_state),
            }
        if isinstance(msg, BypassOutcome):
            return {"event": msg.value} if self._target is not None else None
        if isinstance(msg, TraceStep):
            # Compact markers avoid duplicating unrelated alarm snapshots.
            row["event"] = msg.value
            if msg in (
                TraceStep.SESSION_CLEANUP,
                TraceStep.REQUEST_INTERRUPTED,
                TraceStep.REPLY_TIMEOUT,
            ):
                row["waiters_pending"] = bool(panel._msg_waiters or panel._section_waiters)
            if msg is TraceStep.SESSION_CLEANUP:
                row["captures_released"] = (
                    panel._section_capture is None and panel._response_capture is None
                )
            return row
        if isinstance(msg, m.ModuleStatusSystemTroubleStatusNew):
            # Preserve reported bit positions only for the twelve known groups.
            # Missing groups remain absent. Never export opaque firmware extensions.
            return {
                "event": "system_trouble",
                "groups": [
                    [bit for bit in range(8) if mask & (1 << bit)] for mask in msg.group_bytes[:12]
                ],
                "extra": max(0, len(msg.group_bytes) - 12),
            }
        if isinstance(msg, m.NotificationPartitionTroubleStatus):
            return {
                "event": "partition_trouble",
                "partition": self._alias("p", msg.partition),
                "active": bool(msg.value),
            }
        if isinstance(msg, m.ModuleStatusTroubleDetailNotification):
            power = panel.power_detail(msg)
            if power is not None:
                fault, active = power
                return {"event": "power_detail", "kind": fault.name.lower(), "active": active}
            detail = msg.zone_detail()
            if detail is None:
                return {"event": "unknown_detail", "length": len(msg.raw_body)}
            number, kind, active = detail
            return {
                "event": "zone_trouble",
                "zone": self._alias("z", number),
                "kind": {1: "tamper", 3: "low_battery"}[kind],
                "active": active,
            }
        if isinstance(msg, m.ModuleStatusZoneBypassStatus):
            mask = msg.bypass_mask()
            row = {
                "event": "bypass_map",
                "valid": mask is not None,
                "before_zones": not panel.zones,
                "all_clear": mask == 0 if mask is not None else None,
            }
            if self._target is not None:
                row["reported"] = (
                    bool(mask & (1 << (self._target - 1)))
                    if mask is not None and 1 <= self._target <= min(panel.max_zones or 128, 128)
                    else None
                )
            return row
        if isinstance(msg, (m.SingleZoneBypassStatus, m.NotificationLifestyleZoneStatus)):
            number = msg.zone_number
            zone = panel.zones.get(number)
            if zone is None:
                return None
            complete = panel.has_zone_snapshot(number)
            row = {
                "event": "bypass" if isinstance(msg, m.SingleZoneBypassStatus) else "opening",
                "zone": self._alias("z", number),
                "snapshot": complete,
                "bypassed": panel.zone_bypass_state(number),
                "alarm": zone.is_alarm if complete or zone.is_alarm else None,
                "fault": zone.is_trouble if complete else None,
            }
            if isinstance(msg, m.NotificationLifestyleZoneStatus):
                # Unknown reports leave live state intact but must not repeat it here.
                row["open"] = {0: False, 1: True}.get(msg.status)
            return row
        if isinstance(msg, m.NotificationPartitionReadyStatus):
            return {
                "event": "ready",
                "partition": self._alias("p", msg.partition_number),
                "ready": {1: True, 2: True, 3: False}.get(msg.status),
                "readiness": panel.reported_readiness(msg),
            }
        if isinstance(msg, m.ProgrammingLeadInOut):
            return {
                "event": "programming",
                "partition": self._alias("p", msg.partition),
                "phase": {0: "enter", 1: "exit"}.get(msg.programming, "unknown"),
                "mode": {
                    ProgrammingMode.InstallersProgramming: "installer",
                    ProgrammingMode.UserBypassProgramming: "bypass",
                }.get(msg.mode, "other"),
            }
        if msg is None:
            self._target = None
            row["event"] = "initial" if initial else "connection"
            if panel.connection_state not in {"connected", "disconnected", "failed", "handshaking"}:
                raise ValueError("Unexpected connection state")
            row["connection"] = panel.connection_state
        elif isinstance(msg, m.ModulePartitionStatus):
            selector = msg.partition
            if not (1 <= selector <= 128) or selector & (selector - 1):
                return None
            row.update(
                event="partition",
                partition=self._alias("p", selector.bit_length()),
                complete=len(msg.partition_status) >= 2,
                trouble=(
                    bool(msg.partition_status[1] & 0x02) if len(msg.partition_status) >= 2 else None
                ),
                programming=(
                    bool(msg.partition_status[1] & 0x08) if len(msg.partition_status) >= 2 else None
                ),
                readiness=panel.reported_readiness(msg),
                ready=(
                    (msg.partition_status[0] & 0x1F) in (2, 4) if msg.partition_status else None
                ),
            )
        elif isinstance(msg, m.NotificationPartitionAlarmMemory):
            row.update(event="memory", partition=self._alias("p", msg.partition))
        elif isinstance(msg, m.NotificationArmDisarm) and msg.arm_mode == ArmingMode.Disarm:
            row.update(event="disarm", partition=self._alias("p", msg.partition))
        elif isinstance(msg, m.ModuleStatusZoneAlarmStatus):
            body = msg.raw_body
            valid = (
                bool(body)
                and body[0] == len(body) - 1
                and all(1 <= z <= (panel.max_zones or 255) for z in body[1:])
            )
            row.update(
                event="list", listed=[self._alias("z", z) for z in body[1:]] if valid else None
            )
        elif isinstance(msg, m.ModuleZoneStatus):
            size = msg.status_size_in_bytes
            count = min(msg.zone_count, len(msg.zone_status_bytes) // size) if size > 0 else 0
            row.update(event="zones", incomplete=count != msg.zone_count, records=count)
            if self._target is not None:
                index = self._target - msg.zone_start
                row["reported"] = (
                    bool(msg.zone_status_bytes[index * size] & ZoneStatusFlags.Bypass)
                    if 0 <= index < count
                    else None
                )
        else:
            return None

        row["active_zones"] = [
            self._zone(panel, n) for n, zone in panel.zones.items() if zone.is_alarm
        ]
        row["partitions"] = {
            self._alias("p", n): {
                "alarm_bit": p.alarm_bit if p.alarm_status_received else None,
                "latched": p.alarm_latched,
                "memory": p.is_alarm_in_memory if p.memory_known else None,
                "pre_alert": p.is_fire_pre_alert if p.pre_alert_status_received else None,
                "alarm": p.is_in_alarm,
                "fire": p.is_fire_alarm,
                "burglary": p.is_burglary_alarm,
            }
            for n, p in panel.partitions.items()
        }
        return row
