"""Home Assistant state updates from panel session events."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import async_get_platforms
import pytest

from custom_components.dsc_neo_itv2 import coordinator as dsc
from custom_components.dsc_neo_itv2.binary_sensor import DscNeoTroubleGroupEntity
from custom_components.dsc_neo_itv2.const import DOMAIN
from custom_components.dsc_neo_itv2.dsc_itv2.messages import SingleZoneBypassWrite
from custom_components.dsc_neo_itv2.switch import DscNeoZoneBypassSwitch

ZONE = "binary_sensor.dsc_neo_zone_001"
BYPASS = "switch.dsc_neo_zone_001_bypass"


def connection():
    return SimpleNamespace(is_open=True, peer_addr=("localhost", 0), send_message=AsyncMock())


@pytest.fixture
async def live_panel(hass, mock_config_entry, monkeypatch):
    async def start(coord):
        coord._heartbeat_loop = AsyncMock()
        coord._refresh_partition_snapshots = AsyncMock()
        coord.has_panel_config = True
        coord.partition_enabled = {1: True}
        coord.zone_partition_assignment = {1: [1]}
        coord.zone_definitions = {1: 1}
        coord.zone_attributes_functional = {1: 8}
        coord._dispatch_event(connection(), dsc.Connected("first", 2, 5, 63))
        coord._update_zones(dsc.ModuleZoneStatus(1, 1, 1, b"\x81"))

    monkeypatch.setattr(DscNeoTroubleGroupEntity, "_attr_entity_registry_enabled_default", True)
    monkeypatch.setattr(DscNeoZoneBypassSwitch, "_attr_entity_registry_enabled_default", True)
    monkeypatch.setattr(dsc.DscNeoCoordinator, "async_start", start)
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    coord = mock_config_entry.runtime_data
    yield coord
    coord._active_conn = None


async def test_live_replacement_invalidates_states_immediately(hass, live_panel):
    def states():
        return tuple(hass.states.get(key).state for key in (ZONE, BYPASS))

    assert states() == ("on", "on")
    live_panel._dispatch_event(connection(), dsc.Connected("second", 2, 5, 63))
    await hass.async_block_till_done()
    assert states() == ("unknown", "unknown")
    live_panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, b"\x00"))
    await hass.async_block_till_done()
    assert states() == ("off", "off")


async def test_partial_zone_reports_are_independent(hass, live_panel):
    coord = live_panel
    coord._dispatch_event(connection(), dsc.Connected("second", 2, 5, 63))

    async def check(msg, opening, bypass):
        coord._handle_notification(dsc.Notification(int(msg.COMMAND), type(msg).__name__, b"", msg))
        await hass.async_block_till_done()
        zone = hass.states.get(ZONE)
        assert zone.state == opening
        assert hass.states.get(BYPASS).state == bypass
        assert zone.attributes["is_bypassed"] is {"unknown": None, "on": True, "off": False}[bypass]
        assert not coord.has_zone_snapshot(1)

    await check(dsc.NotificationLifestyleZoneStatus(1, 0xFF), "unknown", "unknown")
    await check(dsc.ModuleStatusZoneBypassStatus(b"\x01" + bytes(17)), "unknown", "off")
    await check(dsc.SingleZoneBypassStatus(1, 1), "unknown", "on")
    await check(dsc.NotificationLifestyleZoneStatus(1, 0), "off", "on")
    await check(dsc.NotificationLifestyleZoneStatus(1, 1), "on", "on")
    await check(dsc.SingleZoneBypassStatus(1, 0), "on", "off")


async def test_entities_use_dispatcher_without_polling(hass, live_panel):
    entities = {
        entity.unique_id: entity
        for platform in async_get_platforms(hass, DOMAIN)
        for entity in platform.entities.values()
    }

    def state(suffix):
        entity = entities[f"{live_panel.entry_id}_{suffix}"]
        return hass.states.get(entity.entity_id)

    assert state("connection").state == "on"
    assert state("trouble_any").state == "unknown"
    assert state("trouble_group_02").state == "unknown"
    live_panel._update_partition_status(dsc.ModulePartitionStatus(1, b"\x05\x00\x00"))
    live_panel._update_system_trouble(dsc.ModuleStatusSystemTroubleStatusNew(group_bytes=(0, 1)))
    await hass.async_block_till_done()
    assert state("partition_1").state == "armed_away"
    assert state("partition_1").attributes["open_zone_count"] == 1
    assert state("trouble_any").state == state("trouble_group_02").state == "on"

    live_panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, b"\x00"))
    live_panel._update_system_trouble(dsc.ModuleStatusSystemTroubleStatusNew(group_bytes=(0,) * 12))
    await hass.async_block_till_done()
    assert state("partition_1").attributes["open_zone_count"] == 0
    assert state("trouble_any").state == state("trouble_group_02").state == "off"

    live_panel._dispatch_event(live_panel._active_conn, dsc.Closed("test"))
    await hass.async_block_till_done()
    assert state("connection").state == "off"
    for suffix in ("partition_1", "trouble_any", "trouble_group_02", "zone_1", "zone_1_bypass"):
        assert state(suffix).state == "unavailable"

    assert not [entity.entity_id for entity in entities.values() if entity.should_poll]


@pytest.mark.parametrize("partial", [False, True], ids=["no-report", "opening-only"])
async def test_toggle_requires_known_bypass_state(hass, live_panel, partial):
    live_panel._dispatch_event(connection(), dsc.Connected("second", 2, 5, 63))
    if partial:
        msg = dsc.NotificationLifestyleZoneStatus(1, 0)
        live_panel._handle_notification(
            dsc.Notification(int(msg.COMMAND), type(msg).__name__, b"", msg)
        )
    await hass.async_block_till_done()
    assert hass.states.get(BYPASS).state == "unknown"
    live_panel.async_bypass_zone = AsyncMock()
    with pytest.raises(HomeAssistantError, match="bypass state is unknown"):
        await hass.services.async_call("switch", "toggle", {"entity_id": BYPASS}, blocking=True)
    live_panel.async_bypass_zone.assert_not_awaited()


@pytest.mark.parametrize("active", [False, True])
async def test_toggle_reverses_reported_bypass_state(hass, live_panel, active):
    writes = []

    async def respond(msg):
        if isinstance(msg, SingleZoneBypassWrite):
            writes.append((msg.partition, msg.zone_number, msg.bypass_state))
            live_panel._apply_bypass_delta(msg.zone_number, bool(msg.bypass_state))

    live_panel._active_conn.send_message.side_effect = respond
    live_panel._apply_bypass_delta(1, active)
    await hass.async_block_till_done()
    await hass.services.async_call("switch", "toggle", {"entity_id": BYPASS}, blocking=True)
    await hass.async_block_till_done()
    assert writes == [(1, 1, int(not active))]
    assert hass.states.get(BYPASS).state == ("off" if active else "on")


@pytest.mark.parametrize("change", ["session", "state"])
async def test_queued_toggle_requires_original_session_and_state(
    hass, live_panel, mock_config_entry, change
):
    original = live_panel._active_conn
    switch = DscNeoZoneBypassSwitch(live_panel, mock_config_entry, 1)
    async with live_panel._bypass_lock:
        task = asyncio.create_task(switch.async_toggle())
        await asyncio.sleep(0)
        assert not task.done()
        if change == "session":
            live_panel._dispatch_event(connection(), dsc.Connected("second", 2, 5, 63))
            live_panel._apply_bypass_delta(1, True)
        else:
            live_panel._apply_bypass_delta(1, False)

    with pytest.raises(HomeAssistantError, match="bypass state changed"):
        await task
    original.send_message.assert_not_awaited()
    live_panel._active_conn.send_message.assert_not_awaited()


def report(coord, msg):
    coord._dispatch_event(
        coord._active_conn, dsc.Notification(int(msg.COMMAND), type(msg).__name__, b"", msg)
    )


def bypass_map(mask):
    return dsc.ModuleStatusZoneBypassStatus(b"\x01\x00" + mask.to_bytes(16, "little"))


@pytest.mark.parametrize("active", [False, True])
async def test_map_before_zone_updates_existing_entities(hass, live_panel, active):
    coord = live_panel
    coord._dispatch_event(connection(), dsc.Connected("second", 2, 5, 63))
    report(coord, bypass_map(int(active)))
    await hass.async_block_till_done()
    assert not coord.zones
    assert not coord.has_zone_snapshot(1)
    assert hass.states.get(ZONE).state == "unknown"
    assert hass.states.get(BYPASS).state == ("on" if active else "off")
    assert hass.states.get(ZONE).attributes["is_bypassed"] is active

    report(coord, dsc.NotificationLifestyleZoneStatus(1, 1))
    await hass.async_block_till_done()
    assert coord.zones[1].bypass_reported
    assert coord.zones[1].is_bypassed is active
    assert not coord.has_zone_snapshot(1)
    assert hass.states.get(ZONE).state == "on"
    assert hass.states.get(BYPASS).state == ("on" if active else "off")

    report(coord, dsc.SingleZoneBypassStatus(1, int(not active)))
    await hass.async_block_till_done()
    assert hass.states.get(BYPASS).state == ("off" if active else "on")
    coord._active_conn.send_message.assert_not_awaited()


async def test_early_map_precedence_and_session_scope(hass, live_panel):
    coord = live_panel
    coord._dispatch_event(connection(), dsc.Connected("second", 2, 5, 63))
    coord.has_panel_config = False
    coord.max_zones = 64
    report(coord, bypass_map(0))
    report(coord, bypass_map((1 << 64) | (1 << 63) | 3))
    report(coord, dsc.ModuleStatusZoneBypassStatus(b"\x01" + bytes(16)))
    assert not coord.zones
    report(coord, dsc.NotificationLifestyleZoneStatus(64, 0))
    assert coord.zones[64].is_bypassed
    report(coord, dsc.NotificationLifestyleZoneStatus(65, 0))
    assert not coord.zones[65].bypass_reported
    coord._update_zones(dsc.ModuleZoneStatus(1, 1, 1, b"\x00"))
    await hass.async_block_till_done()
    assert hass.states.get(BYPASS).state == "off"
    coord._dispatch_event(connection(), dsc.Connected("third", 2, 5, 63))
    report(coord, dsc.NotificationLifestyleZoneStatus(2, 1))
    assert not coord.zones[2].bypass_reported
    await hass.async_block_till_done()
    assert hass.states.get(BYPASS).state == "unknown"


async def test_map_can_confirm_toggle_before_zone_discovery(hass, live_panel):
    coord = live_panel
    conn = connection()
    coord._dispatch_event(conn, dsc.Connected("second", 2, 5, 63))
    report(coord, bypass_map(1))
    await hass.async_block_till_done()
    writes = []

    async def respond(msg):
        if isinstance(msg, SingleZoneBypassWrite):
            writes.append(msg.bypass_state)
            report(coord, bypass_map(0))

    conn.send_message.side_effect = respond
    await hass.services.async_call("switch", "toggle", {"entity_id": BYPASS}, blocking=True)
    await hass.async_block_till_done()
    assert writes == [0]
    assert hass.states.get(BYPASS).state == "off"
    assert hass.states.get(ZONE).state == "unknown"
    assert not coord.zones


async def test_invalid_or_outdated_map_cannot_establish_bypass(hass, live_panel):
    coord = live_panel
    old = coord._active_conn
    coord._dispatch_event(connection(), dsc.Connected("second", 2, 5, 63))
    msg = bypass_map(1)
    coord._dispatch_event(old, dsc.Notification(int(msg.COMMAND), type(msg).__name__, b"", msg))
    report(coord, dsc.ModuleStatusZoneBypassStatus(bytes(18)))
    await hass.async_block_till_done()
    assert hass.states.get(BYPASS).state == "unknown"
    assert not coord.zones


@pytest.mark.parametrize(
    ("message", "alarm"),
    [
        (dsc.NotificationLifestyleZoneStatus(1, 0), None),
        (dsc.SingleZoneBypassStatus(1, 1), None),
        (dsc.ModuleStatusZoneAlarmStatus(raw_body=b"\x01\x01"), True),
    ],
    ids=["opening", "bypass", "alarm-list"],
)
async def test_partial_zone_reports_cannot_confirm_clears(hass, live_panel, message, alarm):
    coord = live_panel
    coord._dispatch_event(connection(), dsc.Connected("second", 2, 5, 63))
    report(coord, message)
    await hass.async_block_till_done()
    attrs = hass.states.get(ZONE).attributes
    assert attrs["is_alarm"] is alarm
    assert attrs["is_trouble"] is None
    assert attrs["raw_status"] is None
    assert not coord.has_zone_snapshot(1)

    report(coord, dsc.ModuleZoneStatus(1, 1, 1, b"\x00"))
    await hass.async_block_till_done()
    attrs = hass.states.get(ZONE).attributes
    assert attrs["is_alarm"] is False
    assert attrs["is_trouble"] is False
    assert attrs["raw_status"] == "0x00"


async def test_zone_alarm_and_fault_survive_partial_reports_until_reconnect(hass, live_panel):
    coord = live_panel
    report(coord, dsc.ModuleZoneStatus(1, 1, 1, b"\x24"))
    report(coord, dsc.NotificationLifestyleZoneStatus(1, 0))
    report(coord, dsc.SingleZoneBypassStatus(1, 0))
    await hass.async_block_till_done()
    attrs = hass.states.get(ZONE).attributes
    assert attrs["is_alarm"] is True
    assert attrs["is_trouble"] is True
    assert attrs["raw_status"] == "0x24"

    coord._dispatch_event(connection(), dsc.Connected("second", 2, 5, 63))
    report(coord, dsc.NotificationLifestyleZoneStatus(1, 1))
    await hass.async_block_till_done()
    attrs = hass.states.get(ZONE).attributes
    assert attrs["is_alarm"] is None
    assert attrs["is_trouble"] is None
    assert attrs["raw_status"] is None
