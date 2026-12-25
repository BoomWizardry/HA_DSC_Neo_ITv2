"""Panel power reports are session-local and independent of group bitmaps."""

from unittest.mock import Mock, patch

import pytest

from custom_components.dsc_neo_itv2 import coordinator as dsc
from custom_components.dsc_neo_itv2.binary_sensor import DscNeoTroubleAnyEntity
from custom_components.dsc_neo_itv2.dsc_itv2 import messages as m
from tools.replay_alarm_trace import replay


@pytest.fixture
def device(hass, mock_config_entry):
    coord = dsc.DscNeoCoordinator(hass, mock_config_entry.entry_id, Mock(), "127.0.0.1", 0)
    coord.encryption_type = 2
    coord.panel_firmware = "5.63"
    coord._active_conn = Mock(is_open=True)
    yield coord, DscNeoTroubleAnyEntity(coord, mock_config_entry)
    coord.recorder.clear()


def detail(name, value):
    body = bytes([1, m.POWER_SCOPE, 1, m.PowerFault[name], 1, m.SYSTEM_AREA, value])
    return m.decode_message(0x0823, body)


def send(coord, msg, conn=None):
    event = dsc.Notification(msg.COMMAND, type(msg).__name__, b"", msg)
    coord._dispatch_event(conn or coord._active_conn, event)


def states(sensor):
    attrs = sensor.extra_state_attributes
    return attrs["ac_failure"], attrs["battery_missing"]


async def test_independent_transitions(device):
    coord, sensor = device
    assert states(sensor) == (None, None)
    with (
        patch.object(coord, "_send_trouble_signal") as signal,
        patch.object(coord, "_fire_event") as event,
        patch.object(dsc, "sync_trouble_issues") as repairs,
    ):
        send(coord, detail("AC_FAILURE", 1))
        send(coord, detail("AC_FAILURE", 1))
        send(coord, detail("AC_FAILURE", 2))
        signal.assert_called_once()
        assert states(sensor) == (True, None)
        send(
            coord, m.MultipleMessagePacket((detail("BATTERY_MISSING", 1), detail("AC_FAILURE", 0)))
        )
        assert states(sensor) == (False, True)
        assert not coord.zones and not coord.trouble.groups
        assert sensor.is_on is None
        event.assert_not_called()
        repairs.assert_not_called()
        send(coord, m.ModuleStatusSystemTroubleStatusNew((0, 1)))
        assert states(sensor) == (False, True)
        send(coord, detail("BATTERY_MISSING", 0))
        assert states(sensor) == (False, False)
        assert sensor.is_on and coord.trouble.groups == {1: 0, 2: 1}


@pytest.mark.parametrize(("kind", "firmware"), [(1, "5.63"), (2, "5.61"), (None, None)])
async def test_unverified_session(device, kind, firmware):
    coord, sensor = device
    coord.encryption_type = kind
    coord.panel_firmware = firmware
    send(coord, detail("AC_FAILURE", 1))
    assert states(sensor) == (None, None)


async def test_new_owner(device):
    coord, sensor = device
    old = coord._active_conn
    send(coord, detail("BATTERY_MISSING", 0))
    assert states(sensor) == (None, False)
    current = Mock(is_open=True, peer_addr=("localhost", 0))
    with (
        patch.object(dsc, "clear_auth_failed_issue"),
        patch.object(coord, "_spawn", side_effect=lambda coro, **kwargs: coro.close()),
    ):
        coord._dispatch_event(current, dsc.Connected("new", 2, 5, 63))
    send(coord, detail("AC_FAILURE", 1), old)
    assert states(sensor) == (None, None)


async def test_sanitized_power_replay(device):
    coord, _ = device
    coord.recorder.start(coord)
    send(coord, detail("AC_FAILURE", 1))
    send(coord, detail("BATTERY_MISSING", 0))
    coord.panel_firmware = "5.61"
    send(coord, detail("AC_FAILURE", 0))
    coord.recorder.stop()
    trace = coord.recorder.export()
    assert trace["format"] == "dsc_neo_itv2.alarm-trace/7"
    assert set(trace["events"][1]) == {"event", "ms", "kind", "active"}
    lines = "\n".join(replay(trace))
    assert "power_detail ac_failure=yes" in lines
    assert "power_detail battery_missing=no" in lines
    assert "unknown_detail length=7" in lines
    with pytest.raises(ValueError):
        replay({**trace, "format": "dsc_neo_itv2.alarm-trace/5"})
    trace["events"][1]["kind"] = "unexpected"
    with pytest.raises(ValueError):
        replay(trace)
