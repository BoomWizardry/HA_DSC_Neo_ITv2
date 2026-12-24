"""Bypass pushes, delayed recovery and cross-partition state."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.dsc_neo_itv2 import coordinator as coord_mod
from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator
from custom_components.dsc_neo_itv2.dsc_itv2.messages import (
    CommandRequestMessage,
    ModuleZoneStatus,
    MultipleMessagePacket,
    NotificationArmDisarm,
    SingleZoneBypassWrite,
    decode_message,
)
from custom_components.dsc_neo_itv2.dsc_itv2.session import Notification


def _receive(coord, msg):
    coord._handle_notification(Notification(
        command=msg.COMMAND, command_name=type(msg).__name__, body=b"", decoded=msg,
    ))


def _panel(hass):
    coord = DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    conn = MagicMock(is_open=True)
    conn.send_message = AsyncMock()
    coord._active_conn = conn
    coord.max_zones = 64
    coord.zone_partition_assignment = {2: [30], 4: [40]}
    coord._update_zones(ModuleZoneStatus(30, 1, 1, b"\x88"))
    coord._update_zones(ModuleZoneStatus(40, 1, 1, b"\x80"))
    coord._touch_partition(2).is_armed = True
    return coord, conn


@pytest.mark.parametrize("keep_40", [True, False])
async def test_disarm_bitmap(hass, monkeypatch, keep_40):
    monkeypatch.setattr(coord_mod, "ZONE_REFRESH_DELAY", 0)
    coord, conn = _panel(hass)
    mask = (1 << 39) if keep_40 else 0
    body = b"\x01\x00" + mask.to_bytes(16, "little")
    packet = MultipleMessagePacket(messages=(
        NotificationArmDisarm(2, 0, 0, 0), decode_message(0x0813, body),
    ))
    _receive(coord, packet)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not coord.zones[30].is_bypassed and coord.zones[30].raw_status == 8
    assert coord.zones[30].is_low_battery
    assert coord.zones[40].is_bypassed is keep_40
    assert set(coord.zones) == {30, 40}
    conn.send_message.assert_not_awaited()


@pytest.mark.parametrize("body", [None, bytes(18), b"\x01\x00" + bytes(15)])
async def test_missing_or_unrecognized_map_recovers(hass, monkeypatch, body):
    monkeypatch.setattr(coord_mod, "ZONE_REFRESH_DELAY", 0)
    coord, conn = _panel(hass)
    _receive(coord, NotificationArmDisarm(2, 0, 0, 0))
    if body is not None:
        _receive(coord, decode_message(0x0813, body))
    await hass.async_block_till_done(wait_background_tasks=True)
    conn.send_message.assert_awaited_once()
    assert isinstance(conn.send_message.await_args.args[0], CommandRequestMessage)
    assert coord.zones[30].is_bypassed and coord.zones[40].is_bypassed


async def test_push_inside_write_confirms_before_exit(hass):
    coord, conn = _panel(hass)

    async def send(msg):
        if isinstance(msg, SingleZoneBypassWrite):
            _receive(coord, decode_message(0x0820, bytes.fromhex("011e00")))

    conn.send_message.side_effect = send
    with patch.object(coord, "_schedule_zone_status_refresh") as refresh:
        await coord.async_bypass_zone(2, 30, False)
        refresh.assert_not_called()
    assert coord._bypass_confirmation is None
    assert coord.zones[30].raw_status == 8


async def test_late_zone_report_resolves_mismatch(hass, monkeypatch):
    monkeypatch.setattr(coord_mod, "ZONE_REFRESH_DELAY", 0)
    coord, conn = _panel(hass)
    coord._check_partition_bypass(2)
    _receive(coord, decode_message(0x0820, bytes.fromhex("011e00")))
    await hass.async_block_till_done(wait_background_tasks=True)
    conn.send_message.assert_not_awaited()
