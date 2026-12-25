"""Home Assistant zone state while a replacement session synchronizes."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from custom_components.dsc_neo_itv2 import coordinator as dsc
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
