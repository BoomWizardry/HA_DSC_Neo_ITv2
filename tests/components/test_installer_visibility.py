"""Installer notifications and partition status are independent evidence."""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest

from custom_components.dsc_neo_itv2 import coordinator as dsc
from custom_components.dsc_neo_itv2.alarm_control_panel import DscNeoPartitionEntity
from custom_components.dsc_neo_itv2.binary_sensor import DscNeoPartitionProgrammingMode


@pytest.fixture
def panel(hass, mock_config_entry):
    mock_config_entry.add_to_hass(hass)
    coord = dsc.DscNeoCoordinator(hass, mock_config_entry.entry_id, Mock(), "127.0.0.1", 0)
    coord._active_conn = Mock(is_open=True)
    coord._update_connection_state(dsc.CONN_STATE_CONNECTED)
    yield coord
    coord._update_connection_state(dsc.CONN_STATE_DISCONNECTED)


def notice(phase, number=1, mode=0):
    return dsc.ProgrammingLeadInOut(number, phase, 0, 3, mode, datetime(2026, 1, 1))


def receive(panel, msg, conn=None):
    event = dsc.Notification(int(msg.COMMAND), type(msg).__name__, b"", msg)
    panel._dispatch_event(conn or panel._active_conn, event)


def check(panel, entry, expected, number=1):
    alarm = DscNeoPartitionEntity(panel, entry, number)
    sensor = DscNeoPartitionProgrammingMode(panel, entry, number)
    assert alarm.extra_state_attributes["is_programming_mode"] is expected
    assert sensor.is_on is expected


async def test_installer_during_clear_status(panel, mock_config_entry):
    # Short session followed by a longer one with readiness and status updates.
    status = dsc.ModulePartitionStatus(1, bytes([2, 0, 16]))
    receive(panel, status)
    for phase in (0, 1, 0):
        receive(panel, notice(phase))
        check(panel, mock_config_entry, phase == 0)
    receive(panel, dsc.NotificationPartitionReadyStatus(1, 1))
    receive(panel, status)
    check(panel, mock_config_entry, True)
    assert panel.partitions[1].raw_status2 == 0
    receive(panel, notice(1))
    check(panel, mock_config_entry, False)
    panel._active_conn.send_message.assert_not_called()


async def test_independent_partition_and_menu_sources(panel, mock_config_entry):
    receive(panel, dsc.ModulePartitionStatus(1, bytes([2, 0])))
    receive(panel, dsc.ModulePartitionStatus(2, bytes([2, 8])))
    for mode in (1, 2, 3, 255):
        receive(panel, notice(0, mode=mode))
        check(panel, mock_config_entry, False)
    receive(panel, notice(0))
    receive(panel, notice(0, 2))
    receive(panel, notice(1, 2))
    check(panel, mock_config_entry, True, 2)
    receive(panel, notice(1, mode=3))
    receive(panel, notice(2))
    receive(panel, notice(1), Mock())
    check(panel, mock_config_entry, True)
    receive(panel, notice(1))
    check(panel, mock_config_entry, False)
    receive(panel, dsc.ModulePartitionStatus(2, bytes([2, 0])))
    check(panel, mock_config_entry, False, 2)


async def test_early_entry_and_invalid_partitions(panel, mock_config_entry):
    panel.max_partitions = 4
    for number in (0, 5, 255):
        receive(panel, notice(0, number))
    assert not panel.partitions
    receive(panel, notice(0, 3))
    check(panel, mock_config_entry, True, 3)
    assert not panel.partitions[3].alarm_status_received
    receive(panel, dsc.ModulePartitionStatus(4, bytes([2])))
    check(panel, mock_config_entry, True, 3)
    receive(panel, notice(1, 3))
    check(panel, mock_config_entry, None, 3)


async def test_missing_exit_and_late_timer(panel, mock_config_entry):
    receive(panel, dsc.ModulePartitionStatus(1, bytes([2, 0])))
    with patch.object(dsc, "async_call_later", side_effect=lambda *_: Mock()) as later:
        receive(panel, notice(0))
        first = later.call_args.args[2]
        receive(panel, notice(0))
        first(None)
        check(panel, mock_config_entry, True)
        later.call_args.args[2](None)
        check(panel, mock_config_entry, None)
        receive(panel, notice(1))
        check(panel, mock_config_entry, False)


@pytest.mark.parametrize("replacement", [True, False])
async def test_session_cleanup(panel, mock_config_entry, replacement):
    receive(panel, dsc.ModulePartitionStatus(1, bytes([2, 0])))
    with patch.object(dsc, "async_call_later") as later:
        receive(panel, notice(0))
        if replacement:
            panel._update_connection_state(dsc.CONN_STATE_CONNECTED, new_session=True)
        else:
            panel._dispatch_event(panel._active_conn, dsc.Closed("test"))
        later.return_value.assert_called_once_with()
        later.call_args.args[2](None)
        check(panel, mock_config_entry, False)


async def test_installer_events_publish_both_entities(panel, mock_config_entry, hass, monkeypatch):
    receive(panel, dsc.ModulePartitionStatus(1, bytes([2, 0])))
    alarm = DscNeoPartitionEntity(panel, mock_config_entry, 1)
    sensor = DscNeoPartitionProgrammingMode(panel, mock_config_entry, 1)
    alarm_updates, sensor_updates = [], []

    @dsc.callback
    def write_alarm():
        alarm_updates.append(alarm.extra_state_attributes["is_programming_mode"])

    @dsc.callback
    def write_sensor():
        sensor_updates.append(sensor.is_on)

    for entity, writer in ((alarm, write_alarm), (sensor, write_sensor)):
        entity.hass = hass
        monkeypatch.setattr(entity, "async_write_ha_state", writer)
        await entity.async_added_to_hass()
    try:
        receive(panel, notice(0))
        receive(panel, notice(1))
        assert alarm_updates == sensor_updates == [True, False]
    finally:
        for entity in (alarm, sensor):
            entity._call_on_remove_callbacks()
