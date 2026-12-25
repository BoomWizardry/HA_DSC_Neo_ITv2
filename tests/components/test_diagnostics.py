"""Test the serialized integration export with synthetic private data."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from custom_components.dsc_neo_itv2.const import (
    CONF_HOST,
    CONF_INSTALLER_CODE,
    CONF_INTEGRATION_ID,
    CONF_PORT,
    CONF_TYPE1_KEY,
    CONF_TYPE2_KEY,
    CONF_USER_PIN,
)
from custom_components.dsc_neo_itv2.diagnostics import async_get_config_entry_diagnostics

PRIVATE_KEYS = (
    CONF_INTEGRATION_ID, CONF_TYPE1_KEY, CONF_TYPE2_KEY, CONF_INSTALLER_CODE,
    CONF_USER_PIN, CONF_HOST, CONF_PORT, "access_code", "type1_access_code",
    "type2_access_code_hex", "session_id", "master_code", "password",
    "serial_number", "user_name", "future_field",
)


def _entry():
    return SimpleNamespace(
        entry_id="private-entry", title="DSC Neo 111222333444", version=1, source="user",
        data={CONF_INTEGRATION_ID: "111222333444"}, options={},
    )


@pytest.mark.parametrize("key", PRIVATE_KEYS)
async def test_private_fields_omitted(key):
    entry = _entry()
    entry.data[key] = "private-data"
    entry.options = {key: "private-options", "nested": [{key: "private-nested"}]}
    entry.runtime_data = None
    result = await async_get_config_entry_diagnostics(None, entry)
    serialized = json.dumps(result)
    assert "private-" not in serialized
    assert "111222333444" not in serialized
    assert result == {"entry": {"version": 1}, "coordinator": None}


async def test_unloaded_entry():
    entry = _entry()
    result = await async_get_config_entry_diagnostics(None, entry)
    assert result == {"entry": {"version": 1}, "coordinator": None}


async def test_live_export():
    entry = _entry()
    entry.options = {"master_code": "private-code"}
    timing = {
        "listener_setup_ms": 10, "incoming_count": 1, "first_incoming_ms": 120,
        "session_start_ms": 120, "handshake_ms": 1100, "coverage_ms": None,
    }
    coverage = {"expected": 2, "received": 1, "missing": [2]}
    entry.runtime_data = SimpleNamespace(
        host="192.0.2.77", port=49129, panel_session_id="private-session",
        panel_firmware="5.63", connection_state="connected", has_panel_config=True,
        max_zones=64, max_partitions=8, max_users=500, assignment_encoding="lsb-first-v1",
        zones={1: SimpleNamespace(label="private-zone", raw_status=239, is_open=True)},
        partitions={1: SimpleNamespace(label="private-room", last_user_id=987, is_armed=True)},
        zone_definitions={1: 1, 2: 8}, partition_enabled={1: True},
        zone_partition_assignment={1: [1, 2]}, trouble={"label": "private-trouble"},
        messages_seen=42, enrollment_status_seen=1,
        device_enrollment_seen=0, section_replies_seen=12,
        startup_attempts=[SimpleNamespace(incoming_ms=120, outcome="connected", peer="private-peer")],
        connection_timing=lambda: {**timing, "peer": "private-peer"},
        synchronization_summary=lambda: {
            "status": "incomplete", "detail": "private-detail",
            "zones": {**coverage, "labels": ["private-label"]},
            "partitions": {"expected": 1, "received": 1, "missing": []},
        },
    )
    result = await async_get_config_entry_diagnostics(None, entry)
    serialized = json.dumps(result)
    for marker in ("111222333444", "private-", "192.0.2.77", "49129", "987", "0xEF"):
        assert marker not in serialized
    assert result["entry"] == {"version": 1}
    coord = result["coordinator"]
    assert set(coord) == {
        "connection_state", "connection_timing", "synchronization", "panel_firmware",
        "max_zones", "max_partitions", "max_users", "has_panel_config",
        "assignment_encoding", "zone_count", "enabled_zone_count", "partition_count",
        "enabled_partition_count", "message_counts", "startup_attempts",
    }
    assert coord["message_counts"] == {
        "total": 42, "enrollment_status": 1, "device_enrollment": 0, "section_replies": 12,
    }
    assert coord["connection_timing"] == timing
    assert coord["synchronization"]["zones"] == coverage
    assert coord["panel_firmware"] == "5.63"
    assert coord["assignment_encoding"] == "lsb-first-v1"

    entry.runtime_data.synchronization_summary = lambda: {"status": "offline"}
    entry.runtime_data.connection_state = "disconnected"
    offline = await async_get_config_entry_diagnostics(None, entry)
    assert offline["coordinator"]["synchronization"] == {"status": "offline"}
