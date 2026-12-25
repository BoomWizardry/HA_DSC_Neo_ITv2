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
        events=events,
        is_open=True,
        peer_addr=("localhost", 0),
        send_message=AsyncMock(),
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
        call.args[1]["active"]
        for call in panel.hass.bus.async_fire.call_args_list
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
        "disarm_check_queued",
        "recovery_cancel_requested",
        "disarm_check_queued",
        "recovery_sent",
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


async def test_eof_before_authentication_ends_handshake(panel):
    """The receive pump can finish without producing a Closed event."""
    reader = asyncio.StreamReader()
    reader.feed_eof()
    writer = Mock(wait_closed=AsyncMock())
    conn = dsc.ITv2Connection(Mock(last_received_at=None), reader, writer, ("localhost", 0))
    with patch.object(
        panel, "_update_connection_state", wraps=panel._update_connection_state
    ) as update:
        await asyncio.gather(panel._handle_connection(conn), conn._run_pump())
    assert [call.args[0] for call in update.call_args_list] == [
        dsc.CONN_STATE_HANDSHAKING,
        dsc.CONN_STATE_DISCONNECTED,
    ]
    assert panel.connection_state == dsc.CONN_STATE_DISCONNECTED
    assert panel._active_conn is None
    assert panel.connection_timing()["incoming_count"] == 1
    assert panel.connection_timing()["handshake_ms"] is None
    writer.write.assert_not_called()


@pytest.mark.parametrize("event", [dsc.Closed("closed"), dsc.Failed("failed")])
async def test_explicit_handshake_outcome_survives_eof(panel, event):
    async def events():
        yield event

    await panel._handle_connection(connection(events))
    expected = (
        dsc.CONN_STATE_FAILED if isinstance(event, dsc.Failed) else dsc.CONN_STATE_DISCONNECTED
    )
    assert panel.connection_state == expected


@pytest.mark.parametrize("terminal", [None, dsc.Closed("closed"), dsc.Failed("failed")])
@pytest.mark.parametrize("older_ends_first", [True, False])
async def test_only_last_pending_connection_ends_handshaking(panel, terminal, older_ends_first):
    started = [asyncio.Event(), asyncio.Event()]
    release = [asyncio.Event(), asyncio.Event()]
    first = 0 if older_ends_first else 1

    async def events(index):
        started[index].set()
        await release[index].wait()
        if index == first and terminal is not None:
            yield terminal

    tasks = []
    try:
        for index in range(2):
            conn = connection(lambda index=index: events(index))
            tasks.append(asyncio.create_task(panel._handle_connection(conn)))
            await asyncio.wait_for(started[index].wait(), timeout=2)
        release[first].set()
        await tasks[first]
        assert panel.connection_state == dsc.CONN_STATE_HANDSHAKING
    finally:
        for gate in release:
            gate.set()
        await asyncio.gather(*tasks)
    assert panel.connection_state == dsc.CONN_STATE_DISCONNECTED


async def test_old_handshake_eof_preserves_authenticated_owner(panel):
    connected = asyncio.Event()
    release = asyncio.Event()

    async def authenticated():
        yield dsc.Connected("new", 2, 5, 63)
        connected.set()
        await release.wait()

    newer = connection(authenticated)

    async def older():
        nonlocal task
        task = asyncio.create_task(panel._handle_connection(newer))
        await asyncio.wait_for(connected.wait(), timeout=2)
        yield report(dsc.ModulePartitionStatus(1, bytes.fromhex("02 00 00")))

    task = None
    try:
        await panel._handle_connection(connection(older))
        assert panel._active_conn is newer
        assert panel.connection_state == dsc.CONN_STATE_CONNECTED
        assert not panel.partitions
    finally:
        release.set()
        if task is not None:
            await task
        await asyncio.gather(*panel._tasks)
    assert panel.connection_state == dsc.CONN_STATE_DISCONNECTED


async def test_cancelled_handshake_does_not_leave_phantom_attempt(panel):
    started = asyncio.Event()

    async def events():
        started.set()
        await asyncio.Event().wait()
        yield dsc.Closed("unreachable")

    task = asyncio.create_task(panel._handle_connection(connection(events)))
    await asyncio.wait_for(started.wait(), timeout=2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert panel.connection_state == dsc.CONN_STATE_DISCONNECTED

    async def next_attempt():
        yield dsc.Failed("failed")

    await panel._handle_connection(connection(next_attempt))
    assert panel.connection_state == dsc.CONN_STATE_FAILED


async def test_authenticated_owner_ends_during_another_handshake(panel):
    waiting = asyncio.Event()
    release = asyncio.Event()

    async def pending():
        waiting.set()
        await release.wait()
        yield dsc.Failed("failed")

    async def owner():
        yield dsc.Connected("first", 2, 5, 63)
        await waiting.wait()
        yield dsc.Closed("closed")

    task = asyncio.create_task(panel._handle_connection(connection(owner)))
    await asyncio.sleep(0)
    other = asyncio.create_task(panel._handle_connection(connection(pending)))
    try:
        await asyncio.wait_for(task, timeout=2)
        assert panel._active_conn is None
        assert panel.connection_state == dsc.CONN_STATE_HANDSHAKING
    finally:
        release.set()
        await other
        await asyncio.gather(*panel._tasks)
    assert panel.connection_state == dsc.CONN_STATE_FAILED


async def test_startup_attempts_are_bounded_and_private(panel):
    from custom_components.dsc_neo_itv2.diagnostics import async_get_config_entry_diagnostics
    from tools.replay_alarm_trace import replay

    async def attempt(event):
        async def events():
            if event is not None:
                yield event

        await panel._handle_connection(connection(events))

    panel._listener_ready = dsc.time.monotonic()
    await attempt(
        dsc.Failed(
            "unexpected Connection_Open_Session (0x060a) in state AWAITING_OPEN_SESSION_ECHO_ACK"
        )
    )
    await attempt(dsc.Failed("private failure text"))
    await attempt(None)
    await attempt(dsc.Connected("private session", 2, 5, 63))
    await asyncio.gather(*panel._tasks)
    panel._listener_ready -= 301
    await attempt(None)
    assert len(panel.startup_attempts) == 4
    panel._listener_ready += 301
    for _ in range(15):
        await attempt(dsc.Closed("private"))
    entry = SimpleNamespace(runtime_data=panel, version=1)
    data = await async_get_config_entry_diagnostics(panel.hass, entry)
    attempts = data["coordinator"]["startup_attempts"]
    assert len(attempts) == 16
    assert [a["outcome"] for a in attempts[:5]] == [
        "repeated_open",
        "failed",
        "eof",
        "connected",
        "closed",
    ]
    assert all(set(a) == {"incoming_ms", "outcome"} for a in attempts)
    assert "private" not in str(attempts)
    lines = replay({"data": data, "private": "private"})
    assert lines == replay(data)
    assert lines[0].endswith("handshake=repeated_open")
    attempts[0]["outcome"] = "private"
    with pytest.raises(ValueError):
        replay(data)
    assert panel.startup_attempts[0].outcome == "repeated_open"
    assert panel.recorder.status()["state"] == "idle"
