"""Passive alarm recording and offline comparison, using synthetic data only."""

import json
from unittest.mock import AsyncMock, Mock, patch

import pytest

from custom_components.dsc_neo_itv2 import coordinator as dsc
from custom_components.dsc_neo_itv2 import diagnostic_recorder, panel
from tools.replay_alarm_trace import replay


@pytest.fixture
def device(hass, mock_config_entry):
    mock_config_entry.add_to_hass(hass)
    instance = dsc.DscNeoCoordinator(hass, mock_config_entry.entry_id, Mock(), "127.0.0.1", 0)
    mock_config_entry.runtime_data = instance
    panel.async_register_websocket(hass)
    yield instance
    instance.recorder.clear()


async def request(client, device, action, entry_id=None):
    await client.send_json_auto_id(
        {
            "type": "dsc_neo_itv2/panel/trace",
            "action": action,
            "entry_id": entry_id or device.entry_id,
        }
    )
    return await client.receive_json()


async def test_late_zone_and_download(hass, hass_ws_client, device):
    client = await hass_ws_client(hass)
    conn = Mock(is_open=True, send_message=AsyncMock())
    device._active_conn = conn
    device.zone_definitions = {17: 8}
    device.zone_partition_assignment = {2: [17]}
    device._touch_zone(17).label = "private-label"
    part = dsc.ModulePartitionStatus(partition=2, partition_status=bytes([2, 1, 0]))
    zones = dsc.ModuleZoneStatus(17, 1, 1, bytes([32]))
    batch = dsc.MultipleMessagePacket((part, zones, part))
    event = dsc.Notification(0, "private-name", b"private-body", batch)
    assert (await request(client, device, "status"))["result"] == {"state": "idle", "count": 0}
    assert (await request(client, device, "start"))["result"]["state"] == "recording"
    for action in ("start", "download"):
        assert (await request(client, device, action))["error"]["code"] == "trace_state"
    device._handle_notification(event)
    assert (await request(client, device, "stop"))["result"] == {"state": "stopped", "count": 4}
    device._handle_notification(event)
    trace = (await request(client, device, "download"))["result"]
    conn.send_message.assert_not_called()
    assert "private-" not in json.dumps(trace)
    assert device.entry_id not in json.dumps(trace)
    rows = trace["events"]
    assert [r["event"] for r in rows] == ["initial", "partition", "zones", "partition"]
    zone = rows[2]["active_zones"][0]
    assert zone["members"] == [rows[1]["partition"]]
    result = replay(trace)
    assert result.count("  P1 recorded=fire evidence=fire") == 2
    assert "0 partition differences" in result[-1]
    # The reader must still diagnose a recording from before late updates were fixed.
    rows[2]["partitions"][rows[1]["partition"]]["fire"] = False
    previous = replay(trace)
    assert "  P1 recorded=unknown evidence=fire" in previous
    assert "1 partition differences" in previous[-1]
    await request(client, device, "clear")
    assert not (await request(client, device, "download"))["success"]
    await request(client, device, "start")
    await request(client, device, "stop")
    assert device.recorder.export()["events"][0]["active_zones"][0]["zone"] != zone["zone"]
    device._active_conn = None
    await device.async_stop()
    assert device.recorder.status()["state"] == "idle"


async def test_permissions(hass, hass_ws_client, device, hass_read_only_access_token):
    client = await hass_ws_client(hass, hass_read_only_access_token)
    for action in ("status", "start", "stop", "download", "clear"):
        assert (await request(client, device, action))["error"]["code"] == "unauthorized"
    admin = await hass_ws_client(hass)
    assert not (await request(admin, device, "start", "missing"))["success"]
    assert device.recorder.status()["state"] == "idle"


@pytest.mark.parametrize(
    ("key", "value", "state"),
    [
        ("DURATION", 0.01, "timeout"),
        ("MAX_ROWS", 1, "limit"),
        ("MAX_BYTES", 1, "limit"),
    ],
)
async def test_limits_and_expiry(device, monkeypatch, key, value, state):
    monkeypatch.setattr(diagnostic_recorder, key, value)
    trace = device.recorder
    loop = Mock()
    loop.time.return_value = 0
    with patch.object(diagnostic_recorder.asyncio, "get_running_loop", return_value=loop):
        trace.start(device)
        if key == "DURATION":
            delay, callback, reason = loop.call_later.call_args.args
            assert delay == value
            callback(reason)
        assert trace.export()["reason"] == state
        delay, expire = loop.call_later.call_args.args
        assert delay == 900
        expire()
    assert trace.status() == {"state": "idle", "count": 0}


async def test_failure_does_not_interrupt_dispatch(device):
    trace = device.recorder
    trace.start(device)
    device.connection_state = "private-error"
    trace.capture(device)
    assert trace.export()["reason"] == "error"
    assert "private-error" not in json.dumps(trace.export())


async def test_invalid_projection(device):
    trace = device.recorder
    trace.start(device)
    trace.capture(device, dsc.ModuleStatusZoneAlarmStatus(raw_body=b"private"))
    trace.stop()
    data = trace.export()
    assert data["events"][1]["listed"] is None
    data["events"][0]["event"] = "private"
    with pytest.raises(ValueError):
        replay(data)


async def test_partial_reports_and_disarm_privacy(device):
    trace = device.recorder
    trace.start(device)
    device._update_connection_state("connected")
    device._handle_notification(
        dsc.Notification(
            0,
            "test",
            b"",
            dsc.MultipleMessagePacket(
                (
                    dsc.ModulePartitionStatus(partition=1, partition_status=b"\x02"),
                    dsc.ModuleZoneStatus(1, 2, 1, bytes([0])),
                    dsc.NotificationPartitionAlarmMemory(1, 0),
                    dsc.NotificationPartitionAlarmMemory(1, 1),
                    dsc.NotificationArmDisarm(1, dsc.ArmingMode.Disarm, 1, 123456),
                )
            ),
        )
    )
    trace.stop()
    rows = trace.export()["events"]
    assert [r["event"] for r in rows] == [
        "initial",
        "connection",
        "partition",
        "zones",
        "memory",
        "memory",
        "disarm",
    ]
    assert not rows[2]["complete"] and rows[3]["incomplete"]
    pid = rows[2]["partition"]
    assert rows[-2]["partitions"][pid]["latched"]
    assert not rows[-1]["partitions"][pid]["latched"]
    assert "user_id" not in json.dumps(rows)
    assert "  P1 recorded=unconfirmed evidence=unconfirmed" in replay(trace.export())


async def test_recorder_supports_an_independent_format(device):
    """A second investigation can reuse the lifecycle without collecting alarms."""

    class ExampleRecorder(diagnostic_recorder.DiagnosticRecorder):
        FORMAT = "example/1"

        def _project(self, panel, msg, *, initial):
            if initial:
                return {"event": "start"}
            if msg == "sample":
                return {"event": "sample", "values": values}
            return None

    values = [1]
    recorder = ExampleRecorder()
    recorder.start(device)
    recorder.capture(device, dsc.ModuleZoneStatus(1, 1, 1, bytes([32])))
    recorder.capture(device, "sample")
    values.append(2)
    recorder.stop()
    try:
        data = recorder.export()
        assert data["format"] == "example/1"
        assert [row["event"] for row in data["events"]] == ["start", "sample"]
        assert data["events"][1]["values"] == [1]
        data["events"].clear()
        assert recorder.status() == {"state": "stopped", "count": 2}
        assert device.recorder.status()["state"] == "idle"
    finally:
        recorder.clear()


async def test_replay_versions_and_marker_allowlist(device):
    from custom_components.dsc_neo_itv2.alarm_trace import TraceStep
    from tools.replay_alarm_trace import STEPS

    assert {mark.value for mark in TraceStep} == STEPS
    recorder = device.recorder
    recorder.start(device)
    recorder.capture(device, "private text")
    for mark in TraceStep:
        recorder.capture(device, mark)
    recorder.stop()
    trace = recorder.export()
    assert len(trace["events"]) == len(STEPS) + 1
    assert trace["format"] == "dsc_neo_itv2.alarm-trace/7"
    assert replay(trace) == replay({**trace, "format": "dsc_neo_itv2.alarm-trace/4"})
    assert replay(trace) == replay({**trace, "format": "dsc_neo_itv2.alarm-trace/3"})
    assert replay(trace) == replay({**trace, "format": "dsc_neo_itv2.alarm-trace/2"})
    assert any("captures_released=True" in line for line in replay(trace))
    trace["format"] = "dsc_neo_itv2.alarm-trace/1"
    with pytest.raises(ValueError):
        replay(trace)
    trace["events"] = trace["events"][:1]
    assert "initial disconnected" in replay(trace)[0]


@pytest.mark.parametrize("fails", [True, False])
async def test_disarm_refresh_trace(device, monkeypatch, fails):
    monkeypatch.setattr(dsc, "ZONE_REFRESH_DELAY", 0)
    conn = Mock(is_open=True, send_message=AsyncMock())
    if fails:
        conn.send_message.side_effect = ConnectionError("private reason")
    device._active_conn = conn
    device.recorder.start(device)
    device._check_partition_bypass(1, disarmed=True)
    await device._zone_refresh_task
    device.recorder.stop()
    rows = device.recorder.export()["events"]
    assert [row["event"] for row in rows] == [
        "initial",
        "disarm_check_queued",
        "recovery_failed" if fails else "recovery_sent",
    ]
    assert "private" not in json.dumps(rows)
    conn.send_message.assert_awaited_once()


async def test_partial_reports_and_programming_observations(device):
    from datetime import datetime

    trace = device.recorder
    trace.start(device)
    for msg in (
        dsc.ModuleStatusZoneBypassStatus(b"\x01\x00\x01" + bytes(15)),
        dsc.NotificationLifestyleZoneStatus(1, 0),
        dsc.SingleZoneBypassStatus(1, 0),
        dsc.ModuleZoneStatus(1, 2, 1, bytes([0])),
        dsc.NotificationLifestyleZoneStatus(1, 1),
        dsc.NotificationPartitionReadyStatus(1, 3),
        dsc.ProgrammingLeadInOut(1, 0, 123456, 3, 0, datetime(2026, 1, 1)),
        dsc.ModulePartitionStatus(1, b"\x02\x08"),
        dsc.ModulePartitionStatus(1, b"\x02"),
        dsc.ProgrammingLeadInOut(1, 1, 123456, 3, 0, datetime(2026, 1, 1)),
        dsc.ModuleStatusZoneBypassStatus(b"private-invalid"),
    ):
        device._handle_notification(dsc.Notification(int(msg.COMMAND), "private", b"private", msg))
    trace.stop()
    data = trace.export()
    serialized = json.dumps(data)
    assert (
        "private" not in serialized
        and "user_code" not in serialized
        and "date_time" not in serialized
    )
    lines = "\n".join(replay(data))
    assert "bypass_map valid=yes before_zones=yes all_clear=no" in lines
    assert "opening Z1 snapshot=no bypassed=yes alarm=unknown fault=unknown" in lines
    assert "bypass Z1 snapshot=no bypassed=no" in lines
    assert "zones records=1 incomplete=yes" in lines
    assert "opening Z1 snapshot=yes bypassed=no alarm=no fault=no" in lines
    assert "ready P1 ready=no" in lines
    assert "programming P1 enter mode=installer" in lines
    assert "partition P1 programming=yes ready=yes" in lines
    assert "partition P1 programming=unknown ready=yes" in lines
    assert "programming P1 exit mode=installer" in lines
    assert "bypass_map valid=no before_zones=no all_clear=unknown" in lines
    assert "123456" not in lines
    row = next(r for r in data["events"] if r["event"] == "programming")
    row["mode"] = "private"
    with pytest.raises(ValueError):
        replay(data)


async def test_startup_history_clears_on_stop(device):
    device.startup_attempts.append(dsc.StartupAttempt(123))
    device.recorder.start(device)
    device.recorder.clear()
    assert device.startup_attempts[0].outcome == "pending"
    await device.async_stop()
    assert not device.startup_attempts


async def test_trouble_reports_and_restoration(device):
    conn = Mock(is_open=True, send_message=AsyncMock())
    device._active_conn = conn
    device._touch_zone(17).label = "private-label"
    trace = device.recorder
    trace.start(device)
    for msg in (
        dsc.NotificationPartitionTroubleStatus(1, 1),
        dsc.ModulePartitionStatus(1, bytes([2, 2])),
        dsc.ModulePartitionStatus(1, bytes([2])),
        dsc.ModuleStatusSystemTroubleStatusNew((0, 129, 0, 4)),
        dsc.ModuleStatusSystemTroubleStatusNew((0,)),
        dsc.ModuleStatusSystemTroubleStatusNew(()),
        dsc.ModuleStatusSystemTroubleStatusNew((0,) * 12 + (245,)),
        dsc.ModuleStatusTroubleDetailNotification(b"private"),
        dsc.ModuleStatusTroubleDetailNotification(bytes([1, 1, 1, 3, 1, 17, 1])),
        dsc.ModuleStatusTroubleDetailNotification(bytes([1, 1, 1, 3, 1, 17, 0])),
        dsc.ModuleStatusTroubleDetailNotification(bytes([1, 1, 1, 1, 1, 17, 1])),
        dsc.NotificationPartitionTroubleStatus(1, 0),
        dsc.ModulePartitionStatus(1, bytes([2, 0])),
    ):
        device._handle_notification(dsc.Notification(int(msg.COMMAND), "private", b"private", msg))
    trace.stop()
    conn.send_message.assert_not_called()
    data = trace.export()
    assert "private" not in json.dumps(data)
    lines = "\n".join(replay(data))
    assert "partition_trouble P1 active=yes" in lines
    assert "partition_trouble P1 active=no" in lines
    for value in ("yes", "unknown", "no"):
        assert f"trouble={value}" in lines
    assert "reported=4/12 G01=clear G02=0,7 G03=clear G04=2" in lines
    assert "reported=1/12 G01=clear extra=0" in lines
    assert "reported=0/12 extra=0" in lines
    assert "G12=clear extra=1" in lines
    assert "unknown_detail length=7" in lines
    assert "zone_trouble Z1 low_battery=yes" in lines
    assert "zone_trouble Z1 low_battery=no" in lines
    assert "zone_trouble Z1 tamper=yes" in lines
    snapshots = [r for r in data["events"] if r["event"] == "system_trouble"]
    assert snapshots[-1]["groups"] == [[]] * 12
    with pytest.raises(ValueError):
        replay({**data, "format": "dsc_neo_itv2.alarm-trace/3"})
    for bad in ([[8]], [[True]], [[0, 0]], ["private"], [[]] * 13):
        snapshots[0]["groups"] = bad
        with pytest.raises(ValueError):
            replay(data)


async def test_bulk_bypass_timeout_and_late_report(device, monkeypatch):
    from custom_components.dsc_neo_itv2.dsc_itv2.messages import SingleZoneBypassWrite

    conn = Mock(is_open=True, send_message=AsyncMock())
    device._active_conn = conn
    device._touch_zone(17).label = "private-label"
    monkeypatch.setattr(dsc, "BYPASS_PHASE_TIMEOUT", 0.01)
    monkeypatch.setattr(dsc, "BYPASS_CONFIRM_TIMEOUT", 0.01)

    def report(msg):
        device._handle_notification(dsc.Notification(int(msg.COMMAND), "private", b"private", msg))

    async def send(msg):
        if isinstance(msg, SingleZoneBypassWrite):
            # A different zone is bypassed. The requested zone is explicitly clear.
            report(dsc.ModuleZoneStatus(16, 2, 2, bytes([128, 0, 0, 128])))

    conn.send_message.side_effect = send
    trace = device.recorder
    trace.start(device)
    with patch.object(device, "_schedule_zone_status_refresh") as recovery:
        with pytest.raises(RuntimeError, match="unconfirmed"):
            await device.async_bypass_zone(1, 17, True)
        recovery.assert_called_once()
    assert conn.send_message.await_count == 3
    report(dsc.ModuleZoneStatus(17, 1, 1, bytes([128])))
    report(dsc.ModuleZoneStatus(16, 2, 2, bytes([0, 0, 128])))
    report(dsc.ModuleZoneStatus(18, 1, 1, bytes([0])))
    report(dsc.ModuleZoneStatus(17, 1, 0, bytes([128])))
    report(dsc.ModuleStatusZoneBypassStatus(b"private"))
    report(dsc.ModuleStatusZoneBypassStatus(bytes([1, 0, 1]) + bytes(15)))
    report(dsc.ModuleStatusZoneBypassStatus(bytes([1, 0, 0, 0, 1]) + bytes(13)))
    device._update_connection_state("connected", new_session=True)
    report(dsc.ModuleZoneStatus(17, 1, 1, bytes([128])))
    trace.stop()
    data = trace.export()
    rows = data["events"]
    assert rows[1]["event"] == "bypass_request"
    assert rows[1]["requested"] is True
    assert set(rows[1]) == {"event", "ms", "zone", "requested"}
    assert "private" not in json.dumps(data)
    assert rows[3]["event"] == "bypass_timeout"
    assert [r["reported"] for r in rows if "reported" in r] == [
        False,
        True,
        None,
        None,
        None,
        None,
        False,
        True,
    ]
    assert "reported" not in rows[-1]
    lines = "\n".join(replay(data))
    assert "bypass_request Z1 requested=yes" in lines
    assert "records=2 incomplete=no Z1 reported=no" in lines
    assert "records=1 incomplete=yes Z1 reported=unknown" in lines
    assert "bypass_map valid=yes before_zones=no all_clear=no Z1 reported=yes" in lines
    rows[2]["reported"] = "private"
    with pytest.raises(ValueError):
        replay(data)


async def test_bulk_bypass_confirmation_and_trace_reset(device, monkeypatch):
    device._active_conn = Mock(is_open=True, send_message=AsyncMock())
    monkeypatch.setattr(dsc, "BYPASS_PHASE_TIMEOUT", 0.01)

    def refresh(_reason):
        msg = dsc.ModuleZoneStatus(16, 2, 1, bytes([128, 0]))
        device._handle_notification(dsc.Notification(int(msg.COMMAND), "private", b"", msg))

    device._schedule_zone_status_refresh = refresh
    trace = device.recorder
    trace.start(device)
    await device.async_bypass_zone(1, 16, True)
    await device.async_bypass_zone(1, 17, False)
    trace.stop()
    data = trace.export()
    lines = "\n".join(replay(data))
    assert "Z1 reported=yes" in lines and "Z2 reported=no" in lines
    assert lines.count("bypass_confirmed") == 2
    with pytest.raises(ValueError):
        replay({**data, "format": "dsc_neo_itv2.alarm-trace/4"})
    trace.clear()
    trace.start(device)
    refresh("ordinary")
    trace.stop()
    assert "reported" not in trace.export()["events"][-1]


async def test_opening_direction_and_force_readiness(device):
    trace = device.recorder
    trace.start(device)
    for status, ready in ((1, 2), (255, 0), (0, 1), (1, 3)):
        batch = dsc.MultipleMessagePacket(
            (
                dsc.NotificationPartitionReadyStatus(1, ready),
                dsc.NotificationLifestyleZoneStatus(17, status),
            )
        )
        device._handle_notification(dsc.Notification(batch.COMMAND, "bundle", b"", batch))
    for raw in (b"\x24", b"", b"\x02", b"\x08", b"\x05"):
        msg = dsc.ModulePartitionStatus(1, raw)
        device._handle_notification(dsc.Notification(msg.COMMAND, "status", b"", msg))
    trace.stop()
    data = trace.export()
    rows = data["events"][1:]
    assert [r["open"] for r in rows if r["event"] == "opening"] == [True, None, False, True]
    assert [r["readiness"] for r in rows if r["event"] == "ready"] == [
        "ready_to_force_arm",
        "unknown",
        "ready",
        "not_ready",
    ]
    assert [r["readiness"] for r in rows if r["event"] == "partition"] == [
        "ready_to_force_arm",
        "unknown",
        "ready",
        "not_ready",
        "unknown",
    ]
    lines = "\n".join(replay(data))
    for state in ("open", "closed", "unknown"):
        assert f"state={state}" in lines
    assert "ready P1 ready=yes readiness=ready_to_force_arm" in lines
    assert "partition P1 programming=unknown ready=yes readiness=ready_to_force_arm" in lines
    for row, key, value in ((rows[0], "readiness", "private"), (rows[1], "open", 1)):
        original = row[key]
        row[key] = value
        with pytest.raises(ValueError):
            replay(data)
        row[key] = original
    for row in rows:
        row.pop("open", None)
        row.pop("readiness", None)
    for version in (3, 4, 5, 6):
        lines = "\n".join(replay({**data, "format": f"dsc_neo_itv2.alarm-trace/{version}"}))
        assert "readiness=" not in lines and "state=" not in lines
