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
    decode_multiple_message_packet,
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


@pytest.mark.parametrize("bundled", [False, True])
async def test_entry_delay_from_lounge(hass, bundled):
    coord, _ = _panel(hass)
    msg = (
        decode_multiple_message_packet(bytes.fromhex("0702310102010114050210011e01"))
        if bundled else decode_message(0x0231, bytes.fromhex("0102010114"))
    )
    _receive(coord, msg)
    part = coord.partitions[2]
    assert part.is_entry_delay and part.entry_delay_seconds == 20
    with patch.object(coord, "_schedule_zone_status_refresh"):
        _receive(coord, NotificationArmDisarm(2, 0, 2, 1))
    assert not part.is_entry_delay and part.entry_delay_seconds == 0
    _receive(coord, decode_message(0x0231, bytes.fromhex("0102010100")))
    assert not part.is_entry_delay


@pytest.mark.parametrize("order", ["bundled", "adjacent", "expired", "delta", "incomplete"])
async def test_clear_map_before_disarm(hass, monkeypatch, order):
    monkeypatch.setattr(coord_mod, "ZONE_REFRESH_DELAY", 0)
    coord, conn = _panel(hass)
    body = b"\x01" + bytes(17)
    if order == "bundled":
        _receive(coord, decode_multiple_message_packet(
            b"\x14\x08\x13" + body + bytes.fromhex("05023901020109023201020002020001")
        ))
    else:
        _receive(coord, decode_message(0x0813, body))
        if order == "expired":
            coord._clear_map_at -= 1
        elif order == "delta":
            _receive(coord, decode_message(0x0820, bytes.fromhex("011e01")))
        elif order == "incomplete":
            _receive(coord, decode_message(0x0813, body[:-1]))
        _receive(coord, NotificationArmDisarm(2, 0, 2, 1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not coord.partitions[2].is_armed
    assert coord._clear_map_at is None
    assert conn.send_message.await_count == int(order not in ("bundled", "adjacent"))


@pytest.mark.parametrize("split", [False, True])
async def test_maison_arm_phases(hass, split):
    coord, _ = _panel(hass)
    with patch.object(coord, "_fire_event") as fire:
        _receive(coord, decode_multiple_message_packet(
            bytes.fromhex("09023201010102020000070230010180013c")
        ))
        end = bytes.fromhex("0702300101000100")
        final = bytes.fromhex("14081301000402000000000000000000000000000009023201010402020000")
        if split:
            _receive(coord, decode_message(0x0230, end[3:]))
        _receive(coord, decode_multiple_message_packet(final if split else end + final))
    for kind in (coord_mod.EVENT_ARM, coord_mod.EVENT_USER_ACTIVITY):
        assert [
            (data["arm_mode"], data["arm_phase"])
            for (event, data), _kwargs in fire.call_args_list if event == kind
        ] == [(1, "exit_start"), (4, "exit_complete")]
    assert coord.partitions[1].arming_mode == 4
    assert not coord.partitions[1].is_exit_delay


async def test_arm_phase_scope_and_expiry(hass):
    coord, _ = _panel(hass)
    coord._touch_partition(1).is_armed = True
    with patch.object(coord, "_fire_event") as fire:
        _receive(coord, decode_message(0x0230, bytes.fromhex("0101000100")))
        _receive(coord, NotificationArmDisarm(2, 2, 2, 0))
        coord.partitions[1].exit_ended_at -= 1
        _receive(coord, NotificationArmDisarm(1, 4, 2, 0))
    assert [
        data["arm_phase"] for (event, data), _kwargs in fire.call_args_list
        if event == coord_mod.EVENT_ARM
    ] == ["unclassified", "unclassified"]


async def test_lounge_separate_start_frames(hass):
    coord, _ = _panel(hass)
    part = coord.partitions[2]
    part.is_armed = False
    with patch.object(coord, "_fire_event") as fire:
        _receive(coord, decode_message(0x0232, bytes.fromhex("01020202020000")))
        assert part.is_exit_delay and part.is_armed
        _receive(coord, decode_message(0x0230, bytes.fromhex("010181011e")))
        fire.assert_not_called()
        _receive(coord, decode_message(0x0230, bytes.fromhex("010281011e")))
        _receive(coord, decode_message(0x0230, bytes.fromhex("010285010a")))
        _receive(coord, decode_multiple_message_packet(
            bytes.fromhex("070230010200010009023201020202020000")
        ))
    assert [c.args[1]["arm_phase"] for c in fire.call_args_list] == [
        "exit_start", "exit_start", "exit_complete", "exit_complete",
    ]
    assert not coord._pending_arm_events


@pytest.mark.parametrize("finish", ["timeout", "stop", "disarm"])
async def test_unpaired_start(hass, finish):
    coord, _ = _panel(hass)
    coord.partitions[2].is_armed = False
    with (
        patch.object(coord_mod, "async_call_later") as later,
        patch.object(coord, "_fire_event") as fire,
        patch.object(coord, "_schedule_zone_status_refresh"),
    ):
        _receive(coord, NotificationArmDisarm(2, 2, 2, 0))
        fire.assert_not_called()
        if finish == "timeout":
            later.call_args.args[2](None)
        elif finish == "stop":
            coord._clear_arm_timers()
        else:
            _receive(coord, NotificationArmDisarm(2, 0, 2, 1))
        assert not coord._pending_arm_events
        if finish == "stop":
            fire.assert_not_called()
        else:
            assert fire.call_args_list[0].args[1]["arm_phase"] == "unclassified"
            if finish == "disarm":
                assert fire.call_args_list[2].args[0] == coord_mod.EVENT_DISARM
