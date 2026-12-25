"""Overlapping connections must not share live alarm or recovery state."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from custom_components.dsc_neo_itv2 import coordinator as dsc


@pytest.fixture
def panel():
    """Run real connection handlers without starting either periodic loop."""
    with (
        patch.object(dsc, "PanelConfigStore"),
        patch.object(dsc, "async_dispatcher_send"),
        patch.object(dsc, "clear_auth_failed_issue"),
    ):
        coord = dsc.DscNeoCoordinator(Mock(), "test", Mock(), "127.0.0.1", 0)
        coord._heartbeat_loop = AsyncMock(return_value=None)
        coord._refresh_partition_snapshots = AsyncMock(return_value=None)
        coord.hass.async_create_background_task = asyncio.create_task
        yield coord


def connection(events=None):
    return SimpleNamespace(
        events=events, is_open=True, peer_addr=("localhost", 0), send_message=AsyncMock(),
    )


def report(message):
    return dsc.Notification(int(message.COMMAND), type(message).__name__, b"", message)


async def test_late_clear_after_replacement_disconnects(panel):
    alarm = report(dsc.ModulePartitionStatus(1, bytes.fromhex("05 01 00")))
    clear = report(dsc.ModulePartitionStatus(1, bytes.fromhex("02 00 00")))

    async def replacement():
        yield dsc.Connected("B", 2, 5, 63)
        yield alarm
        yield dsc.Closed("B disconnected")

    async def original():
        yield dsc.Connected("A", 2, 5, 63)
        await panel._handle_connection(connection(replacement))
        yield clear

    async def fresh():
        yield dsc.Connected("C", 2, 5, 63)
        yield clear

    panel.recorder.start(panel)
    await panel._handle_connection(connection(original))
    panel.recorder.stop()
    rows = panel.recorder.export()["events"]
    panel.recorder.clear()
    assert rows[-1]["event"] == "stale_notification_ignored"
    assert set(rows[-1]) == {"event", "ms"}
    assert panel.connection_state == dsc.CONN_STATE_DISCONNECTED
    assert panel._active_conn is None
    assert panel.partitions[1].is_in_alarm
    assert [
        call.args[1]["active"] for call in panel.hass.bus.async_fire.call_args_list
        if call.args[0] == dsc.EVENT_PARTITION_ALARM
    ] == [True]

    await panel._handle_connection(connection(fresh))
    assert panel.partitions[1].alarm_status_received
    assert not panel.partitions[1].is_in_alarm
    await asyncio.gather(*panel._tasks)


async def test_replacement_disarm_gets_its_own_recovery_read(panel, monkeypatch):
    monkeypatch.setattr(dsc, "ZONE_REFRESH_DELAY", 0)

    def connect_and_disarm(name):
        conn = connection()
        panel._dispatch_event(conn, dsc.Connected(name, 2, 5, 63))
        panel._dispatch_event(conn, report(dsc.ModulePartitionStatus(1, bytes.fromhex("05 00 00"))))
        panel._dispatch_event(conn, report(dsc.NotificationArmDisarm(1, 0, 0, 0)))
        return conn

    panel.recorder.start(panel)
    old = connect_and_disarm("A")
    await asyncio.sleep(0)  # A's recovery task has started its delay.
    current = connect_and_disarm("B")
    results = await asyncio.gather(*panel._tasks, return_exceptions=True)
    assert all(result is None or isinstance(result, asyncio.CancelledError) for result in results)

    old.send_message.assert_not_awaited()
    current.send_message.assert_awaited_once()
    request = current.send_message.await_args.args[0]
    assert isinstance(request.request, dsc.ModuleZoneStatus)
    assert request.command_sequence == 65
    assert not panel._disarm_checks
    panel.recorder.stop()
    rows = panel.recorder.export()["events"]
    panel.recorder.clear()
    assert [r["event"] for r in rows if r["event"].startswith(("disarm_", "recovery_"))] == [
        "disarm_check_queued", "recovery_cancel_requested", "disarm_check_queued", "recovery_sent",
    ]


def alarm_list(*zones):
    return report(dsc.ModuleStatusZoneAlarmStatus(raw_body=bytes([len(zones), *zones])))


@pytest.mark.parametrize("listed", [(), (2,)])
async def test_alarm_omission_needs_a_complete_zone_report(panel, monkeypatch, listed):
    monkeypatch.setattr(dsc, "ZONE_REFRESH_DELAY", 0)
    conn = panel._active_conn = connection()
    panel.max_zones = 8
    panel._dispatch_event(conn, alarm_list(1))
    panel._dispatch_event(conn, alarm_list(*listed))
    panel._dispatch_event(conn, alarm_list(*listed))
    await asyncio.gather(*panel._tasks)

    assert panel.zones[1].is_alarm
    if listed:
        assert panel.zones[2].is_alarm
    conn.send_message.assert_awaited_once()
    request = conn.send_message.await_args.args[0].request
    assert isinstance(request, dsc.ModuleZoneStatus)
    assert (request.zone_start, request.zone_count) == (1, 8)
    panel._dispatch_event(conn, report(dsc.ModuleZoneStatus(2, 1, 1, bytes(1))))
    assert panel.zones[1].is_alarm
    panel._dispatch_event(conn, report(dsc.ModuleZoneStatus(1, 1, 1, bytes(1))))
    assert not panel.zones[1].is_alarm


@pytest.mark.parametrize("size,data", [(2, bytes(3)), (0, bytes(2))])
def test_short_record_cannot_clear_zone_alarm(panel, size, data):
    panel._update_zones(dsc.ModuleZoneStatus(1, 2, 1, bytes([32, 32])))
    panel._update_zones(dsc.ModuleZoneStatus(1, 2, size, data))
    assert panel.zones[2].is_alarm
    assert panel.zones[2].raw_status == 32
    assert panel.zones[1].is_alarm == (size == 0)


async def test_late_zone_push_avoids_alarm_recovery_read(panel, monkeypatch):
    monkeypatch.setattr(dsc, "ZONE_REFRESH_DELAY", 0)
    conn = panel._active_conn = connection()
    panel._dispatch_event(conn, alarm_list(1))
    panel._dispatch_event(conn, alarm_list())
    assert panel.zones[1].is_alarm
    panel._dispatch_event(conn, report(dsc.ModuleZoneStatus(1, 1, 1, bytes(1))))
    await asyncio.gather(*panel._tasks)
    conn.send_message.assert_not_awaited()
    assert not panel.zones[1].is_alarm


async def test_alarm_confirmation_retries_after_busy_session_and_missing_reply(panel, monkeypatch):
    monkeypatch.setattr(dsc, "ZONE_REFRESH_DELAY", 0)
    conn = panel._active_conn = connection()
    async with panel._bypass_lock:
        panel._dispatch_event(conn, alarm_list(1))
        panel._dispatch_event(conn, alarm_list())
        await asyncio.gather(*panel._tasks)
    conn.send_message.assert_not_awaited()
    assert panel.zones[1].is_alarm

    for expected in (1, 2):
        await panel._refresh_status_pass(conn, 32, retry=False)
        await asyncio.gather(*panel._tasks)
        assert conn.send_message.await_count == expected
        assert panel.zones[1].is_alarm
    panel._dispatch_event(conn, report(dsc.ModuleZoneStatus(1, 1, 1, bytes([32]))))
    await panel._refresh_status_pass(conn, 32, retry=False)
    await asyncio.gather(*panel._tasks)
    assert conn.send_message.await_count == 2
    assert panel.zones[1].is_alarm


async def test_reconnect_discards_unconfirmed_alarm_checks(panel, monkeypatch):
    monkeypatch.setattr(dsc, "ZONE_REFRESH_DELAY", 0)
    old = panel._active_conn = connection()
    panel._dispatch_event(old, alarm_list(1))
    panel._dispatch_event(old, alarm_list())
    assert panel.zones[1].is_alarm
    current = connection()
    panel._dispatch_event(current, dsc.Connected("B", 2, 5, 63))
    await panel._refresh_status_pass(current, 32, retry=False)
    await asyncio.gather(*panel._tasks, return_exceptions=True)
    old.send_message.assert_not_awaited()
    current.send_message.assert_not_awaited()


async def test_bundled_omission_then_positive_listing_needs_no_read(panel, monkeypatch):
    monkeypatch.setattr(dsc, "ZONE_REFRESH_DELAY", 0)
    conn = panel._active_conn = connection()
    batch = dsc.MultipleMessagePacket((alarm_list(1).decoded, alarm_list(2).decoded))
    panel._dispatch_event(conn, report(batch))
    assert panel.zones[1].is_alarm and panel.zones[2].is_alarm
    panel._dispatch_event(conn, alarm_list(1, 2))
    await asyncio.gather(*panel._tasks)
    conn.send_message.assert_not_awaited()
    assert panel.zones[1].is_alarm and panel.zones[2].is_alarm


@pytest.mark.parametrize("body", [b"", bytes([2, 2]), bytes([1, 0]), bytes([1, 9])])
def test_invalid_alarm_list_preserves_zones_without_requesting_status(panel, body):
    panel.max_zones = 8
    panel._schedule_zone_status_refresh = Mock()
    panel._handle_notification(alarm_list(1))
    panel._handle_notification(report(dsc.ModuleStatusZoneAlarmStatus(raw_body=body)))
    assert set(panel.zones) == {1}
    assert panel.zones[1].is_alarm
    panel._schedule_zone_status_refresh.assert_not_called()
