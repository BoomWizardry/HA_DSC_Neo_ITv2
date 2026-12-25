"""Regression cases for HS2064 partition discovery and TL280 5.61 snapshots."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from custom_components.dsc_neo_itv2 import alarm_control_panel as alarms
from custom_components.dsc_neo_itv2 import binary_sensor as sensors
from custom_components.dsc_neo_itv2 import button as buttons
from custom_components.dsc_neo_itv2 import coordinator as dsc
from custom_components.dsc_neo_itv2 import sensor as counts
from custom_components.dsc_neo_itv2.diagnostics import async_get_config_entry_diagnostics


@pytest.fixture
def panel():
    """Exercise the coordinator without starting a listener or writing to HA."""
    with patch.object(dsc, "PanelConfigStore"), patch.object(dsc, "async_dispatcher_send"):
        instance = dsc.DscNeoCoordinator(Mock(), "test", Mock(), "127.0.0.1", 0)
        with patch.object(instance, "_schedule_zone_status_refresh"):
            yield instance


@pytest.mark.parametrize(
    ("cached", "forced", "expected"),
    [(False, False, True), (True, False, False), (True, True, True)],
)
async def test_initial_wireless_discovery(panel, cached, forced, expected):
    """Only initial discovery and explicit reloads read wireless enrollment."""
    conn = SimpleNamespace(is_open=True, send_message=AsyncMock())
    panel._active_conn = conn
    panel.max_zones = 64
    panel.max_partitions = 8
    panel.installer_code = "1234"
    panel.has_panel_config = cached
    panel._force_reload_config = forced
    with (
        patch.object(dsc.asyncio, "sleep", new_callable=AsyncMock),
        patch.object(panel, "_read_panel_config", new_callable=AsyncMock) as read,
    ):
        await panel._initial_state_pull(conn)
    assert conn.send_message.await_count >= 2
    if expected:
        read.assert_awaited_once_with(conn, 64, 8, read_wireless=True)
    else:
        read.assert_not_awaited()
    assert not panel._force_reload_config
    if not forced:
        assert panel.reload_status == "idle"


@pytest.mark.parametrize("late", [True, False])
async def test_installer_discovery_requires_both_dimensions(panel, late):
    """Retry a partial capability response without probing guessed slots."""
    panel.installer_code = "1234"
    panel.discovering = True
    panel.max_zones = 0
    panel.max_partitions = 8

    async def send(message):
        if late and conn.send_message.await_count == 2:
            panel.max_zones = 64

    conn = SimpleNamespace(is_open=True, send_message=AsyncMock(side_effect=send))
    panel._active_conn = conn
    with (
        patch.object(dsc.asyncio, "sleep", new_callable=AsyncMock),
        patch.object(panel, "_read_panel_config", new_callable=AsyncMock) as read,
    ):
        await panel._initial_state_pull(conn)
    assert conn.send_message.await_count == 2
    if late:
        read.assert_awaited_once_with(conn, 64, 8, read_wireless=True)
    else:
        read.assert_not_awaited()


def status(panel, selector, data):
    panel._update_partition_status(
        dsc.ModulePartitionStatus(partition=selector, partition_status=bytes.fromhex(data))
    )


def test_zone_assignment_bytes(panel):
    """Bit zero starts a group, and zone 1 may belong to multiple partitions."""
    panel.max_zones = 64
    for partition, index, mask in [(1, 1, 5), (1, 2, 128), (4, 1, 1), (4, 5, 128)]:
        panel._handle_section_read_response(
            SimpleNamespace(section_address=(200 + partition, index), section_data=bytes([mask]))
        )
    assert panel.zone_partition_assignment == {1: [1, 3, 16], 4: [1, 40]}


def test_only_third_partition_armed_after_restart(panel):
    """Replay the four responses when only partition 3 was armed away."""
    panel.has_panel_config = True
    panel.partition_enabled = {i: i <= 4 for i in range(1, 9)}
    for selector, data in [(1, "020010"), (2, "020010"), (4, "050000"), (8, "020010")]:
        status(panel, selector, data)
    assert set(panel.partitions) == {1, 2, 3, 4}
    assert [i for i, part in panel.partitions.items() if part.is_armed] == [3]
    assert panel.partitions[3].arming_mode == dsc.ArmingMode.AwayArm


def test_delay_clears_on_same_partition(panel):
    status(panel, 8, "250010")
    assert set(panel.partitions) == {4}
    assert panel.partitions[4].is_exit_delay
    status(panel, 8, "050000")
    assert panel.partitions[4].is_armed
    assert not panel.partitions[4].is_exit_delay


def test_empty_reply_preserves_armed_state(panel):
    status(panel, 1, "050000")
    status(panel, 1, "")
    assert panel.partitions[1].is_armed


def test_disabled_and_ambiguous_selectors(panel):
    panel.has_panel_config = True
    panel.partition_enabled = {1: True, 2: True, 3: True, 4: False}
    for selector in (0, 3, 8, 256):
        status(panel, selector, "050000")
    assert not panel.partitions


def test_cancelled_reader_leaves_active_session_intact(panel):
    async def run():
        async with panel._bypass_lock:
            active = panel._response_capture = [16]
            panel._active_conn = Mock(is_open=True)
            task = asyncio.create_task(panel.async_read_sections("", [], timeout=1))
            await asyncio.sleep(0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert panel._response_capture is active

    asyncio.run(run())


def test_partition_discovery_on_first_snapshot(panel):
    """Discover each partition once per connection, even after an earlier event."""
    panel._touch_partition(3)
    with patch.object(dsc, "async_dispatcher_send") as send:
        for selector in (2, 4, 8, 2, 4, 8):
            status(panel, selector, "020010")
        panel.partitions.clear()
        status(panel, 4, "050000")
    signal = f"{dsc.SIGNAL_CONNECTION_UPDATE}_{panel.entry_id}"
    assert sum(c.args == (panel.hass, signal) for c in send.call_args_list) == 4


def test_alarm_sensors_wait_for_own_status_after_reconnect(panel):
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    entities = [
        cls(panel, SimpleNamespace(entry_id="test"), 3)
        for cls in (
            sensors.DscNeoPartitionAlarmAny,
            sensors.DscNeoPartitionFireAlarm,
            sensors.DscNeoPartitionBurglaryAlarm,
        )
    ]
    status(panel, 4, "050100")
    assert entities[0].is_on is True
    panel.connection_state = dsc.CONN_STATE_DISCONNECTED
    assert all(not entity.available for entity in entities)
    # Reuse the registered entities as the handshake resets live data.
    panel.partitions.clear()
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    assert all(entity.is_on is None for entity in entities)
    status(panel, 1, "020000")
    panel._touch_partition(3)
    assert all(entity.is_on is None for entity in entities)
    status(panel, 4, "05")
    assert all(entity.is_on is None for entity in entities)
    status(panel, 4, "050100")
    assert entities[0].is_on is True
    status(panel, 4, "05")
    assert entities[0].is_on is True
    status(panel, 4, "020000")
    assert all(entity.is_on is False for entity in entities)


def test_alarm_before_first_status_is_visible(panel):
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    entity = sensors.DscNeoPartitionAlarmAny(panel, SimpleNamespace(entry_id="test"), 3)
    part = panel._touch_partition(3)
    panel._apply_alarm_memory(part, False)
    panel._apply_alarm_memory(part, True)
    panel._recompute_alarm(part)
    assert entity.is_on is True
    status(panel, 4, "05")
    assert entity.is_on is True


@pytest.mark.parametrize("failure", ["missing", "empty", "definition", "bitmap", "disconnect", "cancel", "success"])
async def test_manual_refresh_preserves_map_until_complete(panel, failure):
    panel.installer_code = "1234"
    panel.max_zones = 17
    panel.max_partitions = 2
    panel.has_panel_config = True
    panel.zone_definitions = {8: 3}
    panel.zone_attributes_functional = {8: 11}
    panel.zone_attributes_physical = {8: 12}
    panel.zone_event_reporting = {8: 13}
    panel.wireless_prefixes = {8: "101"}
    panel.partition_enabled = {1: True, 2: False}
    panel.zone_partition_assignment = {1: [8]}
    exits = []

    async def send(message):
        if isinstance(message, dsc.ConfigurationExit):
            exits.append(message)
        if not isinstance(message, dsc.SectionRead):
            return
        assert panel.zone_partition_assignment == {1: [8]}
        address = message.section_address
        if failure == "definition" and address == (1, 7):
            return
        if failure == "bitmap" and address == (200, 1):
            return
        value = {(1, 1): 3, (200, 1): 3, (201, 1): 1, (202, 1): 1, (202, 3): 1}.get(address, 0)
        data = bytes([value])
        if address[0] == 804:
            assert address == (804, 0, 1)
            assert panel.wireless_prefixes == {8: "101"}
            data = bytes.fromhex("40 01 10 20 30 40 50 01")
        if address == (201, 2):
            if failure == "missing":
                return
            if failure == "empty":
                data = b""
            if failure == "disconnect":
                conn.is_open = False
                return
            if failure == "cancel":
                raise asyncio.CancelledError
        panel._handle_section_read_response(
            dsc.SectionReadResponse(section_address=address, section_data=data)
        )

    conn = SimpleNamespace(is_open=True, send_message=send)
    panel._active_conn = conn
    with (
        patch.object(dsc.asyncio, "sleep"),
        patch.object(panel, "_save_cache_now", return_value=True) as save,
        patch.object(dsc, "refresh_child"),
        patch.object(panel, "async_prune_stale_entities") as prune,
    ):
        if failure == "cancel":
            with pytest.raises(asyncio.CancelledError):
                await panel._reload_pull(conn, panel._reload_id)
        else:
            await panel._reload_pull(conn, panel._reload_id)
        expected_error = {
            "disconnect": "disconnected", "cancel": "cancelled", "success": None,
        }.get(failure, "incomplete_configuration")
        assert panel.reload_status == ("completed" if failure == "success" else "failed")
        assert panel.reload_error == expected_error
        assert panel._pending_config is None
        assert len(exits) == int(conn.is_open)
        assert panel.has_panel_config
        if failure == "success":
            assert panel.zone_partition_assignment == {1: [1], 2: [1, 17]}
            assert panel.wireless_prefixes == {1: "320"}
            assert panel.assignment_encoding == "lsb-first-v1"
            save.assert_awaited_once()
            prune.assert_called_once()
        else:
            assert panel.wireless_prefixes == {8: "101"}
            assert panel.zone_definitions == {8: 3}
            assert _zone_options(panel, 8) == (11, 12, 13)
            assert panel.partition_enabled == {1: True, 2: False}
            assert panel.zone_partition_assignment == {1: [8]}
            assert panel.assignment_encoding is None
            save.assert_not_called()
            prune.assert_not_called()


def refresh_connection(panel):
    sent = []

    async def send(message):
        sent.append(message)

    panel.max_partitions = 4
    panel.max_zones = 2
    panel._active_conn = SimpleNamespace(is_open=True, send_message=send)
    return panel._active_conn, sent


async def test_retry_only_missing_startup_data(panel):
    conn, sent = refresh_connection(panel)
    status(panel, 1, "020000")
    status(panel, 2, "05")
    status(panel, 8, "050000")
    panel._update_zones(dsc.ModuleZoneStatus(1, 2, 1, bytes(1)))
    panel._touch_zone(2)
    with patch.object(dsc.asyncio, "sleep"):
        seq = await panel._refresh_status_pass(conn, 63, retry=True)
    assert [m.command_sequence for m in sent] == [66, 63, 32]
    assert sent[0].request == dsc.ModuleZoneStatus(1, 2)
    assert [m.request.partition for m in sent[1:]] == [2, 4]
    assert seq == 33


async def test_split_zone_replies_and_disabled_partitions_need_no_retry(panel):
    conn, sent = refresh_connection(panel)
    panel.has_panel_config = True
    panel.partition_enabled = {1: True, 2: False, 3: False, 4: False}
    panel.zone_definitions = {1: 1, 2: 1}
    panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, bytes(1)))
    panel._update_zones(dsc.ModuleZoneStatus(2, 1, 1, bytes(1)))
    status(panel, 1, "0200")
    await panel._refresh_status_pass(conn, 32, retry=True)
    assert not sent


async def test_periodic_refresh_without_cache_uses_observed_partitions(panel):
    conn, sent = refresh_connection(panel)
    panel._touch_partition(3)
    with patch.object(dsc.asyncio, "sleep"):
        await panel._refresh_status_pass(conn, 32, retry=False)
    assert [m.request.partition for m in sent] == [4]


async def test_refresh_defers_busy_session_and_stops_on_replacement(panel):
    conn, sent = refresh_connection(panel)
    async with panel._bypass_lock:
        await panel._refresh_status_pass(conn, 32, retry=True)
    assert not sent

    async def replace_connection(_delay):
        panel._active_conn = Mock()

    with patch.object(dsc.asyncio, "sleep", replace_connection):
        await panel._refresh_status_pass(conn, 32, retry=True)
    assert [m.command_sequence for m in sent] == [66]


async def test_startup_retry_is_bounded(panel):
    conn, sent = refresh_connection(panel)
    waits = []

    async def sleep(delay):
        if delay != 0.6:
            waits.append(delay)
        if len(waits) == 3:
            conn.is_open = False

    with (
        patch.object(panel, "_initial_state_pull") as initial,
        patch.object(dsc.asyncio, "sleep", sleep),
    ):
        await panel._refresh_partition_snapshots(conn)
    initial.assert_awaited_once_with(conn)
    assert waits == [5, 60, 60]
    assert [m.command_sequence for m in sent] == [66, 32, 33, 34, 35]


def test_sync_without_config_does_not_guess_membership(panel):
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    panel.max_partitions = 8
    panel.max_zones = 64
    status(panel, 4, "0500")
    panel._update_zones(dsc.ModuleZoneStatus(1, 2, 1, bytes(2)))
    summary = panel.synchronization_summary()
    assert summary["status"] == "unknown"
    assert summary["zones"] == {"expected": None, "received": 2, "missing": None}
    assert summary["partitions"] == {"expected": None, "received": 1, "missing": None}


def test_sync_tracks_complete_records_for_enabled_entities(panel):
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    panel.has_panel_config = True
    panel.partition_enabled = {1: True, 2: False, 3: True}
    panel.zone_definitions = {1: 1, 2: 0, 3: 1}
    panel._touch_zone(3)
    panel._update_zones(dsc.ModuleZoneStatus(1, 3, 2, bytes(5)))
    status(panel, 1, "020000")
    status(panel, 4, "05")
    summary = panel.synchronization_summary()
    assert summary["status"] == "incomplete"
    assert summary["zones"] == {"expected": 2, "received": 1, "missing": [3]}
    assert summary["partitions"] == {"expected": 2, "received": 1, "missing": [3]}
    panel._update_zones(dsc.ModuleZoneStatus(3, 1, 1, bytes(1)))
    status(panel, 4, "0500")
    assert panel.synchronization_summary()["status"] == "complete"
    panel.connection_state = dsc.CONN_STATE_DISCONNECTED
    assert panel.synchronization_summary() == {"status": "offline"}


async def test_sync_in_diagnostics_export(panel):
    entry = SimpleNamespace(
        runtime_data=panel, entry_id="test", title="test", version=1,
        source="user", data={}, options={},
    )
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    panel.has_panel_config = True
    panel.partition_enabled = {1: True}
    result = await async_get_config_entry_diagnostics(panel.hass, entry)
    summary = result["coordinator"]["synchronization"]
    assert result["coordinator"]["connection_timing"] == panel.connection_timing()
    assert summary["status"] == "incomplete"
    assert summary["zones"]["expected"] is None
    assert summary["partitions"]["missing"] == [1]


@pytest.mark.parametrize("event", [dsc.Closed("old socket"), dsc.Failed("old socket")])
def test_late_disconnect_does_not_override_active_connection(panel, event):
    current, _ = refresh_connection(panel)
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    panel._dispatch_event(Mock(), event)
    assert panel.connection_state == dsc.CONN_STATE_CONNECTED
    assert panel._active_conn is current
    panel._dispatch_event(current, dsc.Closed("current socket"))
    assert panel.connection_state == dsc.CONN_STATE_DISCONNECTED


async def test_second_handshake_keeps_active_connection_available(panel):
    current, _ = refresh_connection(panel)
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    states = []

    async def events():
        states.append(panel.connection_state)
        yield dsc.Failed("second connection failed")

    await panel._handle_connection(SimpleNamespace(events=events))
    assert states == [dsc.CONN_STATE_CONNECTED]
    assert panel.connection_state == dsc.CONN_STATE_CONNECTED
    assert panel._active_conn is current


async def test_timing_separates_first_attempt_and_successful_session(panel):
    panel._listener_ready = 10.0
    panel._listener_setup_ms = 25
    panel._first_incoming = 11.0
    panel._incoming_count = 1

    async def events():
        yield dsc.Connected("test", 2, 5, 63)
        assert panel.connection_timing() == {
            "listener_setup_ms": 25, "incoming_count": 2, "first_incoming_ms": 1000,
            "session_start_ms": 170000, "handshake_ms": 250, "coverage_ms": None,
        }

    conn = SimpleNamespace(events=events, peer_addr=("localhost", 0), is_open=True)
    with (
        patch.object(dsc, "time") as clock,
        patch.object(dsc, "clear_auth_failed_issue"),
        patch.object(panel, "_spawn", side_effect=lambda coro, **kwargs: coro.close()),
    ):
        clock.monotonic.side_effect = [180.0, 180.25]
        await panel._handle_connection(conn)
    assert panel.connection_timing()["handshake_ms"] is None
    assert panel.connection_timing()["first_incoming_ms"] == 1000


def test_timing_freezes_first_complete_coverage(panel):
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    panel._session_ready = 20.0
    panel.has_panel_config = True
    panel.zone_definitions = {1: 1}
    panel.partition_enabled = {1: True}
    panel._record_coverage()
    assert panel.connection_timing()["coverage_ms"] is None
    panel._zone_snapshots.add(1)
    status(panel, 1, "0200")
    with patch.object(dsc, "time") as clock:
        clock.monotonic.return_value = 22.5
        panel._record_coverage()
        clock.monotonic.return_value = 80.0
        panel._record_coverage()
    assert panel.connection_timing()["coverage_ms"] == 2500


@pytest.mark.parametrize(
    ("cls", "flag", "key"),
    [
        (counts.DscNeoOpenZonesCountSensor, dsc.ZoneStatusFlags.Open, "open_zones"),
        (counts.DscNeoBypassedZonesCountSensor, dsc.ZoneStatusFlags.Bypass, "bypassed_zones"),
    ],
)
def test_partition_counts_wait_for_complete_zone_records(panel, cls, flag, key):
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    panel.has_panel_config = True
    panel.zone_definitions = {1: 1, 2: 1, 3: 0}
    panel.zone_partition_assignment = {1: [1, 2, 3], 2: [1], 3: []}
    entry = SimpleNamespace(entry_id="test")
    first, shared, empty = (cls(panel, entry, n) for n in (1, 2, 3))
    assert empty.native_value == 0
    assert first.native_value is None
    panel._touch_zone(2)
    panel._update_zones(dsc.ModuleZoneStatus(1, 2, 2, bytes(3)))
    assert shared.native_value == 0
    assert first.native_value is None
    assert key not in first.extra_state_attributes
    panel._update_zones(dsc.ModuleZoneStatus(2, 1, 1, bytes([flag])))
    assert first.native_value == 1
    assert first.extra_state_attributes[key][0]["zone"] == 2
    panel._update_zones(dsc.ModuleZoneStatus(2, 1, 1, bytes(1)))
    assert first.native_value == 0
    assert first.extra_state_attributes[key] == []
    panel._zone_snapshots.clear()
    assert first.native_value is None


def test_zone_count_fallback_waits_for_panel_range(panel):
    panel.max_zones = 2
    panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, bytes(1)))
    assert panel.zone_count_members(1) is None
    panel._update_zones(dsc.ModuleZoneStatus(2, 1, 1, bytes(1)))
    assert panel.zone_count_members(1) == [1, 2]
    assert panel.zone_count_members(2) is None


def test_registered_status_entities_across_reconnect(panel):
    entry = SimpleNamespace(entry_id="test", data={})
    control = alarms.DscNeoPartitionEntity(panel, entry, 3)
    system = counts.DscNeoPartitionSystemStatusSensor(panel, entry, 3)
    burglary = counts.DscNeoPartitionBurglaryStatusSensor(panel, entry, 3)
    fire = counts.DscNeoPartitionFireStatusSensor(panel, entry, 3)
    pre_alert = sensors.DscNeoPartitionFirePreAlert(panel, entry, 3)
    entities = (control, system, burglary, fire, pre_alert)

    def summaries():
        return system.native_value, burglary.native_value, fire.native_value, pre_alert.is_on

    panel.connection_state = dsc.CONN_STATE_CONNECTED
    status(panel, 4, "050100")
    assert control.alarm_state == alarms.AlarmControlPanelState.TRIGGERED
    assert summaries()[:2] == ("alarm", None)
    panel.connection_state = dsc.CONN_STATE_DISCONNECTED
    assert all(not entity.available for entity in entities)
    panel.partitions.clear()
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    assert all(entity.available for entity in entities)
    assert control.alarm_state is None
    assert summaries() == (None, None, None, None)
    status(panel, 1, "020000")
    panel._touch_partition(3)
    assert control.alarm_state is None
    assert summaries() == (None, None, None, None)
    status(panel, 4, "05")
    assert control.alarm_state == alarms.AlarmControlPanelState.ARMED_AWAY
    assert summaries() == ("armed", "armed", None, None)
    status(panel, 4, "02")
    assert summaries() == (None, None, None, None)
    status(panel, 4, "0200")
    assert summaries() == ("ok", "ready", None, None)
    status(panel, 4, "020001")
    assert summaries()[2:] == ("pre_alert", True)
    status(panel, 4, "0200")
    assert summaries()[2:] == ("pre_alert", True)
    status(panel, 4, "020000")
    assert control.alarm_state == alarms.AlarmControlPanelState.DISARMED
    assert summaries() == ("ok", "ready", "ok", False)


def test_fire_summary_waits_only_for_assigned_fire_zones(panel):
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    panel.has_panel_config = True
    panel.zone_partition_assignment = {1: [1, 2, 3], 2: [4]}
    panel.zone_definitions = {1: 8, 2: 8, 3: 1, 4: 8}
    fire = counts.DscNeoPartitionFireStatusSensor(panel, SimpleNamespace(entry_id="test"), 1)
    status(panel, 1, "020000")
    panel._touch_zone(1)
    assert fire.native_value is None
    panel._update_zones(dsc.ModuleZoneStatus(2, 1, 1, bytes([dsc.ZoneStatusFlags.Fault])))
    assert fire.native_value == "trouble"
    panel._update_zones(dsc.ModuleZoneStatus(2, 1, 1, bytes(1)))
    assert fire.native_value is None
    panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, bytes(1)))
    assert fire.native_value == "ok"
    panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, bytes([dsc.ZoneStatusFlags.Alarm])))
    assert fire.native_value is None
    status(panel, 1, "020100")
    assert fire.native_value == "alarm"


def test_status_summaries_keep_early_alarm_evidence(panel):
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    entry = SimpleNamespace(entry_id="test", data={})
    part = panel._touch_partition(1)
    panel._apply_alarm_memory(part, False)
    panel._apply_alarm_memory(part, True)
    panel._recompute_alarm(part)
    assert counts.DscNeoPartitionSystemStatusSensor(panel, entry, 1).native_value == "alarm"
    assert counts.DscNeoPartitionBurglaryStatusSensor(panel, entry, 1).native_value is None
    panel.zone_partition_assignment = {1: [1]}
    panel.zone_definitions = {1: 8}
    panel._touch_zone(1).is_alarm = True
    panel._recompute_alarm(part)
    assert counts.DscNeoPartitionFireStatusSensor(panel, entry, 1).native_value == "alarm"


def test_passive_counts_include_batched_messages_once(panel):
    assert panel.messages_seen == 0
    batch = dsc.MultipleMessagePacket(messages=(
        dsc.DefaultMessage(command=0x0234),
        dsc.DefaultMessage(command=0x0615),
        dsc.DefaultMessage(command=0x0234),
    ))
    panel._handle_notification(dsc.Notification(0, "batch", b"", batch))
    panel._handle_notification(dsc.Notification(0x4721, "section", b"", None))
    panel._handle_notification(dsc.Notification(0xFFFF, "other", b"", None))
    assert panel.messages_seen == 5
    assert panel.enrollment_status_seen == 2
    assert panel.device_enrollment_seen == 1
    assert panel.section_replies_seen == 1


def test_unhandled_info_log_omits_payload_and_decoder_error(panel, caplog):
    caplog.set_level("INFO", logger=dsc.__name__)
    payload = b"private-data"
    unknown = dsc.DefaultMessage(command=0x0615, data=payload, deserialization_error="private-error")
    panel._handle_notification(dsc.Notification(0x0615, "unknown", payload, unknown))
    panel._handle_notification(dsc.Notification(0x0234, "unknown", payload, None))
    assert "cmd=0x0615" in caplog.text
    assert "cmd=0x0234" in caplog.text
    assert "private-error" not in caplog.text
    assert payload.hex(" ") not in caplog.text


async def test_wireless_cache_omits_serials_and_invalid_replies(panel):
    records = {1: bytes(8), 3: b"bad", 9: bytes.fromhex("40 01 10 20 30 40 50 01")}

    async def send(message):
        address = message.section_address
        panel._handle_section_read_response(dsc.SectionReadResponse(address, records[address[2]]))

    conn = SimpleNamespace(is_open=True, send_message=send)
    panel._active_conn = conn
    panel.zone_definitions = {1: 1, 3: 12, 9: 42, 10: 0}
    panel._apply_enrollments(await panel._read_enrollments(conn, list(records)))
    assert panel.wireless_prefixes == {1: "000", 9: "320"}
    assert not panel._section_waiters
    with patch.object(panel._store, "async_save", new_callable=AsyncMock) as save:
        await panel._save_cache_now()
    snapshot = save.await_args.args[0].to_dict()
    assert snapshot["wireless_prefixes"] == {"1": "000", "9": "320"}
    snapshot["wireless_prefixes"]["10"] = "140"
    panel.wireless_prefixes = {}
    panel._apply_cached_config(dsc.CachedPanelConfig.from_dict(snapshot))
    assert panel.wireless_prefixes == {1: "000", 9: "320"}


async def test_wireless_timeout_stops_optional_reads(panel):
    conn = SimpleNamespace(is_open=True, send_message=AsyncMock())
    panel._active_conn = conn
    assert await panel._read_enrollments(conn, [1, 2], timeout=0) == {}
    conn.send_message.assert_awaited_once()
    assert not panel._section_waiters


def test_partition_attributes_wait_for_each_status_byte(panel):
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    entry = SimpleNamespace(entry_id="test", data={})
    control = alarms.DscNeoPartitionEntity(panel, entry, 1)
    status(panel, 1, "02")
    attrs = control.extra_state_attributes
    assert attrs["partition_number"] == 1
    assert attrs["is_ready"] is True
    assert attrs["is_in_alarm"] is None
    assert attrs["is_trouble"] is None
    assert attrs["is_fire_pre_alert"] is None
    status(panel, 1, "0222")
    attrs = control.extra_state_attributes
    assert attrs["is_trouble"] is True
    assert attrs["is_door_chime_enabled"] is True
    assert attrs["is_in_alarm"] is False
    assert attrs["is_fire_pre_alert"] is None
    status(panel, 1, "020001")
    assert control.extra_state_attributes["is_fire_pre_alert"] is True
    assert control.extra_state_attributes["is_trouble"] is False


def test_partition_attribute_counts_require_zone_coverage(panel):
    panel.connection_state = dsc.CONN_STATE_CONNECTED
    panel.has_panel_config = True
    panel.zone_definitions = {1: 1, 2: 1}
    panel.zone_partition_assignment = {1: [1, 2]}
    entry = SimpleNamespace(entry_id="test", data={})
    control = alarms.DscNeoPartitionEntity(panel, entry, 1)
    status(panel, 1, "020000")
    panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, bytes([1])))
    assert control.extra_state_attributes["open_zone_count"] is None
    assert control.extra_state_attributes["bypassed_zone_count"] is None
    panel._update_zones(dsc.ModuleZoneStatus(2, 1, 1, bytes([0x80])))
    assert control.extra_state_attributes["open_zone_count"] == 1
    assert control.extra_state_attributes["bypassed_zone_count"] == 1
    panel._zone_snapshots.clear()
    assert control.extra_state_attributes["open_zone_count"] is None


def partition_alarm_events(panel):
    return [
        (data["partition"], data["active"], data["kind"])
        for event, data in (call.args for call in panel.hass.bus.async_fire.call_args_list)
        if event == dsc.EVENT_PARTITION_ALARM
    ]


@pytest.mark.parametrize("fire_partition", [1, 2])
def test_alarm_kind_uses_only_assigned_zones(panel, fire_partition):
    other = 3 - fire_partition
    panel.zone_partition_assignment = {fire_partition: [1], other: [2]}
    panel.zone_definitions = {1: 8, 2: 17}
    panel._update_zones(dsc.ModuleZoneStatus(1, 2, 1, bytes([32, 32])))
    status(panel, fire_partition, "020100")
    status(panel, other, "050100")
    assert panel.partitions[fire_partition].is_fire_alarm
    assert not panel.partitions[fire_partition].is_burglary_alarm
    assert panel.partitions[other].is_burglary_alarm
    assert not panel.partitions[other].is_fire_alarm
    status(panel, other, "050000")
    assert panel.partitions[fire_partition].is_in_alarm
    assert partition_alarm_events(panel) == [
        (fire_partition, True, "fire"), (other, True, "burglary"), (other, False, "restored"),
    ]


def test_shared_fire_zone_needs_each_partition_to_report_alarm(panel):
    panel.zone_partition_assignment = {1: [1], 2: [1]}
    panel.zone_definitions = {1: 8}
    panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, bytes([32])))
    status(panel, 1, "020100")
    status(panel, 2, "020000")
    assert not panel.partitions[2].is_in_alarm
    assert partition_alarm_events(panel) == [(1, True, "fire")]
    status(panel, 2, "020100")
    assert partition_alarm_events(panel) == [(1, True, "fire"), (2, True, "fire")]


@pytest.mark.parametrize("assignment,definition,flags", [
    ({}, 8, 32), ({1: []}, 8, 32), ({2: [1]}, 8, 32),
    ({1: [1]}, 46, 32), ({1: [1]}, 255, 32), ({1: [1]}, 8, 64),
])
def test_unclassified_partition_alarm_stays_triggered(panel, assignment, definition, flags):
    panel.zone_partition_assignment = assignment
    panel.zone_definitions = {1: definition}
    entry = SimpleNamespace(entry_id="test", data={})
    control = alarms.DscNeoPartitionEntity(panel, entry, 1)
    panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, bytes([flags])))
    status(panel, 1, "020100")
    status(panel, 1, "020100")
    assert control.alarm_state == alarms.AlarmControlPanelState.TRIGGERED
    assert control.extra_state_attributes["is_in_alarm"] is True
    for key in ("is_fire_alarm", "is_burglary_alarm"):
        assert control.extra_state_attributes[key] is None
    assert sensors.DscNeoPartitionFireAlarm(panel, entry, 1).is_on is None
    assert sensors.DscNeoPartitionBurglaryAlarm(panel, entry, 1).is_on is None
    assert counts.DscNeoPartitionFireStatusSensor(panel, entry, 1).native_value is None
    assert counts.DscNeoPartitionBurglaryStatusSensor(panel, entry, 1).native_value is None
    status(panel, 1, "020000")
    assert sensors.DscNeoPartitionFireAlarm(panel, entry, 1).is_on is False
    assert sensors.DscNeoPartitionBurglaryAlarm(panel, entry, 1).is_on is False
    assert partition_alarm_events(panel) == [(1, True, "unknown"), (1, False, "restored")]


def test_simultaneous_assigned_alarms_keep_both_flags(panel):
    panel.zone_partition_assignment = {1: [1, 2]}
    panel.zone_definitions = {1: 8, 2: 3}
    panel._update_zones(dsc.ModuleZoneStatus(1, 2, 1, bytes([32, 32])))
    status(panel, 1, "050100")
    assert panel.partitions[1].is_fire_alarm
    assert panel.partitions[1].is_burglary_alarm
    assert partition_alarm_events(panel) == [(1, True, "fire")]


def test_multiple_partition_alarms_without_zone_evidence(panel):
    """Keypad-style scenario. No source or alarm type is present in the input."""
    panel.zone_partition_assignment = {1: [1], 3: [2]}
    panel.zone_definitions = {1: 8, 2: 17}
    status(panel, 1, "020100")
    status(panel, 4, "020100")
    assert partition_alarm_events(panel) == [(1, True, "unknown"), (3, True, "unknown")]
    assert panel.partitions[1].is_in_alarm and panel.partitions[3].is_in_alarm


def test_alarm_memory_rise_without_zone_evidence_keeps_general_alarm(panel):
    status(panel, 1, "050000")
    status(panel, 1, "051000")
    assert panel.partitions[1].is_in_alarm
    assert panel.partitions[1].alarm_kind_unknown
    status(panel, 1, "020000")
    assert partition_alarm_events(panel) == [(1, True, "unknown"), (1, False, "restored")]


@pytest.mark.parametrize("zone_first", [False, True])
@pytest.mark.parametrize("source", ["status", "list"])
def test_alarm_flags_follow_zone_evidence_in_either_order(panel, zone_first, source):
    panel.zone_partition_assignment = {1: [1]}
    panel.zone_definitions = {1: 8}
    entry = SimpleNamespace(entry_id="test", data={})
    fire = sensors.DscNeoPartitionFireAlarm(panel, entry, 1)
    control = alarms.DscNeoPartitionEntity(panel, entry, 1)

    def report():
        if source == "status":
            panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, bytes([32])))
        else:
            panel._handle_zone_alarm_status(dsc.ModuleStatusZoneAlarmStatus(raw_body=bytes([1, 1])))

    if zone_first:
        report()
        assert not panel.partitions
    status(panel, 1, "020100")
    with patch.object(panel, "_send_partition_signal") as signal:
        if not zone_first:
            assert fire.is_on is None
            report()
            signal.assert_called_once_with(1)
        signal.reset_mock()
        report()
        signal.assert_not_called()
    assert fire.is_on is True
    assert control.extra_state_attributes["is_fire_alarm"] is True
    assert partition_alarm_events(panel) == [(1, True, "fire" if zone_first else "unknown")]


def test_delayed_clear_waits_for_complete_evidence_and_keeps_alarm(panel):
    panel.zone_partition_assignment = {1: [1, 2]}
    panel.zone_definitions = {1: 8, 2: 3}
    panel._update_zones(dsc.ModuleZoneStatus(1, 2, 1, bytes([32, 32])))
    status(panel, 1, "020100")
    part = panel.partitions[1]
    with patch.object(panel, "_send_partition_signal") as signal:
        panel._handle_zone_alarm_status(dsc.ModuleStatusZoneAlarmStatus(raw_body=bytes([1, 2])))
        panel._update_zones(dsc.ModuleZoneStatus(1, 1, 2, bytes([0])))
        assert part.is_fire_alarm and part.is_burglary_alarm
        signal.assert_not_called()
        panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, bytes([0])))
        assert not part.is_fire_alarm and part.is_burglary_alarm
        signal.assert_called_once_with(1)
        panel._update_zones(dsc.ModuleZoneStatus(2, 1, 1, bytes([0])))
        assert part.is_in_alarm and part.alarm_kind_unknown
    assert partition_alarm_events(panel) == [(1, True, "fire")]
    status(panel, 1, "020000")
    panel._update_zones(dsc.ModuleZoneStatus(1, 1, 1, bytes([32])))
    assert not part.is_in_alarm and not part.is_fire_alarm
    assert partition_alarm_events(panel) == [(1, True, "fire"), (1, False, "restored")]


def test_late_shared_evidence_updates_active_partitions_once_per_report(panel):
    panel.zone_partition_assignment = {1: [1, 2], 2: [1], 3: [2], 4: [3]}
    panel.zone_definitions = {1: 8, 2: 3, 3: 8}
    status(panel, 1, "050000")
    status(panel, 1, "051000")  # Memory latch only
    status(panel, 2, "020100")
    status(panel, 4, "020000")
    status(panel, 8, "020100")
    with patch.object(panel, "_send_partition_signal") as signal:
        panel._update_zones(dsc.ModuleZoneStatus(1, 2, 1, bytes([32, 32])))
        assert [c.args[0] for c in signal.call_args_list] == [1, 2]
    assert panel.partitions[1].is_fire_alarm and panel.partitions[1].is_burglary_alarm
    assert panel.partitions[2].is_fire_alarm and not panel.partitions[2].is_burglary_alarm
    assert not panel.partitions[3].is_in_alarm and not panel.partitions[3].is_burglary_alarm
    assert panel.partitions[4].alarm_kind_unknown
    assert partition_alarm_events(panel) == [
        (1, True, "unknown"), (2, True, "unknown"), (4, True, "unknown"),
    ]


def _zone_options(panel, number):
    return (
        panel.zone_attributes_functional.get(number),
        panel.zone_attributes_physical.get(number),
        panel.zone_event_reporting.get(number),
    )


@pytest.mark.parametrize("definition,attributes,reporting,expected", [
    pytest.param(8, b"\x05\x06", b"\x07", (5, 6, 7), id="complete"),
    pytest.param(3, b"\x00\x00", b"\x00", (0, 0, 0), id="known-zero"),
    pytest.param(8, b"\x05", None, (5, None, None), id="changed-type-short"),
    pytest.param(3, b"\x00", b"\x07", (0, None, 7), id="same-type-short"),
    pytest.param(3, None, None, (None, None, None), id="same-type-missing"),
    pytest.param(3, b"", b"", (None, None, None), id="empty"),
    pytest.param(3, None, b"\x00", (None, None, 0), id="reporting-only"),
    pytest.param(0, None, None, (None, None, None), id="disabled"),
])
async def test_zone_options_after_full_refresh(panel, definition, attributes, reporting, expected):
    """Only confirmed bytes from this refresh should survive a cache round trip."""
    panel.installer_code = "fixture"
    panel.max_zones = 2
    panel.max_partitions = 1
    panel.has_panel_config = True
    panel.zone_definitions = {1: 3, 2: 3}
    panel.zone_labels = {1: "Example"}
    panel.wireless_prefixes = {1: "101"}
    panel.zone_attributes_functional = {1: 11}
    panel.zone_attributes_physical = {1: 12}
    panel.zone_event_reporting = {1: 13}
    replies = {
        (1, 1): bytes([definition]), (2, 1): attributes, (307, 1): reporting,
        (1, 2): b"\x03", (2, 2): b"\x01\x02", (307, 2): b"\x03",
        (200, 1): b"\x01", (201, 1): b"\x03",
    }

    def deliver(address, data):
        reply = dsc.SectionReadResponse(section_address=address, section_data=data)
        panel._handle_notification(dsc.Notification(int(reply.COMMAND), "fixture", b"", reply))

    async def send(message):
        if isinstance(message, dsc.SectionRead):
            assert _zone_options(panel, 1) == (11, 12, 13)
            address = message.section_address
            data = replies.get(address)
            if data is not None:
                deliver(address, data)

    conn = panel._active_conn = SimpleNamespace(is_open=True, send_message=send)
    panel._store.async_save = AsyncMock()
    with (
        patch.object(dsc.asyncio, "sleep"),
        patch.object(panel, "async_prune_stale_entities"),
        patch.object(dsc, "refresh_child"),
        patch.object(panel, "_read_enrollments", return_value={}),
    ):
        await panel._reload_pull(conn, panel._reload_id)
    panel._store.async_save.assert_awaited_once()
    assert _zone_options(panel, 1) == expected
    deliver((2, 1), b"\x0b\x0c")
    assert _zone_options(panel, 1) == expected
    snapshot = panel._store.async_save.await_args.args[0].to_dict()
    panel._apply_cached_config(dsc.CachedPanelConfig.from_dict(snapshot))
    assert _zone_options(panel, 1) == expected
    assert _zone_options(panel, 2) == (1, 2, 3)
    assert panel.zone_labels == {1: "Example"}
    assert panel.wireless_prefixes == {}


def test_smaller_panel_drops_out_of_range_options(panel):
    panel.zone_definitions = {3: 3}
    panel.zone_attributes_functional = {3: 11}
    panel.zone_attributes_physical = {3: 12}
    panel.zone_event_reporting = {3: 13}
    replies = {
        key: dsc.SectionReadResponse(section_address=key, section_data=b"\x01")
        for key in ((1, 1), (200, 1), (201, 1))
    }
    assert panel._commit_panel_sections(replies, 1, 1)
    assert _zone_options(panel, 3) == (None, None, None)


@pytest.mark.parametrize("previous", [None, "2026-01-01T12:00:00+00:00"])
async def test_late_label_save_preserves_fetch_time(panel, previous):
    panel.has_panel_config = True
    panel.panel_config_fetched_at = previous
    panel.hass.async_create_background_task = asyncio.create_task
    with (
        patch.object(dsc, "refresh_child"),
        patch.object(dsc.asyncio, "sleep", AsyncMock()),
        patch.object(panel._store, "async_save", AsyncMock()) as save,
    ):
        panel._update_labels(dsc.NotificationLabelText(
            collection=0xD1, start=1, end=1, labels=("Example",),
        ))
        await panel._label_cache_save_task
    cached = save.await_args.args[0]
    assert cached.zone_labels == {"1": "Example"}
    assert cached.fetched_at == panel.panel_config_fetched_at == previous


@pytest.mark.parametrize("discovery", [False, True])
async def test_only_full_config_advances_fetch_time(panel, discovery):
    panel.discovering = discovery
    panel.partition_enabled = {1: True}
    panel.panel_config_fetched_at = "2026-01-01T12:00:00+00:00"
    fetched = "2026-01-02T12:00:00+00:00"

    def stamp(cached):
        cached.fetched_at = fetched

    with (
        patch.object(dsc.CachedPanelConfig, "stamp", autospec=True, side_effect=stamp) as clock,
        patch.object(panel, "async_prune_stale_entities"),
        patch.object(panel._store, "async_save", AsyncMock()) as save,
    ):
        await panel._publish_panel_config()
        assert panel.panel_config_fetched_at == fetched
        if discovery:
            save.assert_not_awaited()
            with patch.object(dsc, "PanelConfigStore", return_value=SimpleNamespace(async_save=save)):
                await panel.async_adopt("permanent")
        save.assert_awaited_once()
        assert save.await_args.args[0].fetched_at == fetched
        with patch.object(dsc.asyncio, "sleep", AsyncMock()):
            await panel._save_label_cache_after_delay()
        clock.assert_called_once()
        assert save.await_args.args[0].fetched_at == fetched


async def test_reload_button_queued_until_capabilities(panel):
    button = buttons.DscNeoReloadConfigButton(panel, SimpleNamespace(entry_id="test"))
    assert button.extra_state_attributes["reload_status"] == "idle"
    assert not await panel.async_reload_panel_config()
    assert not panel._force_reload_config
    assert panel.reload_status == "idle"
    panel.installer_code = "1234"
    panel.has_panel_config = True
    await button.async_press()
    assert button.extra_state_attributes["reload_status"] == "queued"
    assert not panel._tasks
    conn = panel._active_conn = SimpleNamespace(is_open=True, send_message=AsyncMock())
    with patch.object(dsc.asyncio, "sleep"), patch.object(panel, "_read_panel_config", return_value=None) as read:
        await panel._initial_state_pull(conn)
        read.assert_not_awaited()
        assert panel.reload_status == "queued"
        panel.max_zones = panel.max_partitions = 1
        await panel._initial_state_pull(conn)
        read.assert_awaited_once()
        assert button.extra_state_attributes["reload_status"] == "completed"
        assert button.extra_state_attributes["reload_error"] is None
        assert not panel._force_reload_config


async def test_reload_tracks_latest_request(panel):
    panel.hass.async_create_background_task = asyncio.create_task
    panel.installer_code = "1234"
    panel.max_zones = panel.max_partitions = 1
    panel._active_conn = SimpleNamespace(is_open=True, peer_addr=("localhost", 0))
    with patch.object(panel, "_read_panel_config", side_effect=RuntimeError("private detail")):
        assert await panel.async_reload_panel_config()
        await asyncio.gather(*panel._tasks)
    assert (panel.reload_status, panel.reload_error) == ("failed", "read_failed")
    with patch.object(panel, "_read_panel_config", return_value=None):
        assert await panel.async_reload_panel_config()
        assert (panel.reload_status, panel.reload_error) == ("running", None)
        panel._active_conn = None
        assert await panel.async_reload_panel_config()
        await asyncio.gather(*panel._tasks)
    assert panel.reload_status == "queued"
    assert panel._force_reload_config


async def test_reload_button_publishes_cache_failure(hass):
    with patch.object(dsc, "PanelConfigStore"):
        panel = dsc.DscNeoCoordinator(hass, "test", Mock(), "127.0.0.1", 0)
    panel.max_zones = panel.max_partitions = 1
    panel.installer_code = "1234"
    panel.partition_enabled = {1: True}
    panel._active_conn = SimpleNamespace(is_open=True, peer_addr=("localhost", 0), send_message=AsyncMock())
    panel._store.async_save = AsyncMock(side_effect=OSError("private detail"))
    button = buttons.DscNeoReloadConfigButton(panel, SimpleNamespace(entry_id="test"))
    button.hass = hass
    updates = []

    @dsc.callback
    def capture():
        attrs = button.extra_state_attributes
        updates.append((attrs["reload_status"], attrs["reload_error"]))

    with (
        patch.object(button, "async_write_ha_state", capture),
        patch.object(dsc.asyncio, "sleep"),
        patch.object(panel, "_request_panel_sections"),
        patch.object(panel, "_commit_panel_sections", return_value=True),
        patch.object(panel, "async_prune_stale_entities"),
    ):
        await button.async_added_to_hass()
        await button.async_press()
        await asyncio.gather(*panel._tasks)
        button._call_on_remove_callbacks()
    assert updates[0] == ("running", None)
    assert updates[-1] == ("failed", "cache_save_failed")


@pytest.mark.parametrize(
    ("notice", "snapshot", "expected", "ready"),
    [
        (1, "02", "ready", True),
        (2, "04", "ready_to_force_arm", True),
        (3, "08", "not_ready", False),
        (0, "00", "unknown", False),
        (255, "1f", "unknown", False),
    ],
)
def test_partition_readiness_sources(panel, notice, snapshot, expected, ready):
    entry = SimpleNamespace(entry_id="test", data={})
    control = alarms.DscNeoPartitionEntity(panel, entry, 3)
    sensor = sensors.DscNeoPartitionReadyToArm(panel, entry, 3)
    status(panel, 4, "02 00 10")
    msg = dsc.NotificationPartitionReadyStatus(3, notice)
    panel._handle_notification(dsc.Notification(msg.COMMAND, "ready", b"", msg))
    assert control.extra_state_attributes["readiness"] == expected
    assert control.extra_state_attributes["is_ready"] is ready
    assert sensor._state_value() is ready
    status(panel, 4, "08")
    status(panel, 4, snapshot)
    assert control.extra_state_attributes["readiness"] == expected
    assert control.extra_state_attributes["is_ready"] is ready
    assert sensor._state_value() is ready


def test_readiness_transitions_and_new_session(panel):
    entry = SimpleNamespace(entry_id="test", data={})
    control = alarms.DscNeoPartitionEntity(panel, entry, 1)
    old = panel._active_conn = Mock(is_open=True)
    msg = dsc.NotificationPartitionReadyStatus(1, 2)
    notice = dsc.Notification(msg.COMMAND, "ready", b"", msg)
    panel._dispatch_event(old, notice)
    assert control.extra_state_attributes["readiness"] == "ready_to_force_arm"
    status(panel, 1, "")
    assert control.extra_state_attributes["readiness"] == "ready_to_force_arm"
    status(panel, 1, "22 00 00")
    assert control.extra_state_attributes["readiness"] == "ready"
    status(panel, 1, "05 00 10")
    assert control.extra_state_attributes["readiness"] == "unknown"
    panel._dispatch_event(old, notice)
    current = Mock(is_open=True, peer_addr=("localhost", 0))
    with (
        patch.object(dsc, "clear_auth_failed_issue"),
        patch.object(panel, "_spawn", side_effect=lambda coro, **kwargs: coro.close()),
    ):
        panel._dispatch_event(current, dsc.Connected("new", 2, 5, 63))
    panel._dispatch_event(old, notice)
    assert control.extra_state_attributes["readiness"] == "unknown"
    panel._touch_partition(1)
    assert control.extra_state_attributes["readiness"] == "unknown"


def test_readiness_disarm_and_bundled_updates(panel):
    control = alarms.DscNeoPartitionEntity(panel, SimpleNamespace(entry_id="test", data={}), 1)
    status(panel, 1, "04")
    panel._handle_arm_disarm(dsc.NotificationArmDisarm(1, dsc.ArmingMode.Disarm, 1, 0))
    assert control.extra_state_attributes["readiness"] == "unknown"
    for code, expected in [(2, "ready_to_force_arm"), (1, "ready")]:
        batch = dsc.MultipleMessagePacket((
            dsc.NotificationPartitionReadyStatus(1, code),
            dsc.NotificationLifestyleZoneStatus(17, int(code == 2)),
        ))
        panel._handle_notification(dsc.Notification(batch.COMMAND, "bundle", b"", batch))
        assert control.extra_state_attributes["readiness"] == expected
        assert control.extra_state_attributes["is_ready"] is True
