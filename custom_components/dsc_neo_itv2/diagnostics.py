"""Export a limited troubleshooting summary for DSC Neo."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .coordinator import DscNeoCoordinator


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry,
) -> dict[str, Any]:
    """Select fields explicitly. Even the default title contains the integration ID."""
    coord: DscNeoCoordinator | None = getattr(entry, "runtime_data", None)
    entry_dump = {"version": entry.version}
    if coord is None:
        return {"entry": entry_dump, "coordinator": None}

    # Keep the nested schemas explicit so future internal fields stay private.
    timing = coord.connection_timing()
    sync = coord.synchronization_summary()
    coverage = {"status": sync["status"]}
    for group in ("zones", "partitions"):
        if group in sync:
            coverage[group] = {
                key: sync[group][key] for key in ("expected", "received", "missing")
            }

    encoding = coord.assignment_encoding
    return {
        "entry": entry_dump,
        "coordinator": {
            "connection_state": coord.connection_state,
            "startup_attempts": [
                {"incoming_ms": attempt.incoming_ms, "outcome": attempt.outcome}
                for attempt in coord.startup_attempts
            ],
            "connection_timing": {
                key: timing[key] for key in (
                    "listener_setup_ms", "incoming_count", "first_incoming_ms",
                    "session_start_ms", "handshake_ms", "coverage_ms",
                )
            },
            "message_counts": {
                "total": coord.messages_seen,
                "enrollment_status": coord.enrollment_status_seen,
                "device_enrollment": coord.device_enrollment_seen,
                "section_replies": coord.section_replies_seen,
            },
            "synchronization": coverage,
            "panel_firmware": coord.panel_firmware,
            "max_zones": coord.max_zones,
            "max_partitions": coord.max_partitions,
            "max_users": coord.max_users,
            "has_panel_config": coord.has_panel_config,
            "assignment_encoding": encoding if encoding in (None, "lsb-first-v1") else "unknown",
            "zone_count": len(coord.zones),
            "enabled_zone_count": sum(1 for d in coord.zone_definitions.values() if d),
            "partition_count": len(coord.partitions),
            "enabled_partition_count": sum(1 for e in coord.partition_enabled.values() if e),
        },
    }
