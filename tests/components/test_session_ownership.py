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

    await panel._handle_connection(connection(original))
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
