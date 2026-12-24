"""Replay TL280 5.63 chime broadcasts across multiple partitions."""

from unittest.mock import MagicMock, patch

from custom_components.dsc_neo_itv2.binary_sensor import DscNeoPartitionChimeEnabled
from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator
from custom_components.dsc_neo_itv2.dsc_itv2.messages import (
    ModulePartitionStatus,
    decode_message,
    decode_multiple_message_packet,
)
from custom_components.dsc_neo_itv2.dsc_itv2.session import Notification


def _receive(coord, msg):
    coord._handle_notification(Notification(
        command=msg.COMMAND, command_name="test", body=b"", decoded=msg,
    ))


async def test_live_chime_map(hass, mock_config_entry):
    coord = DscNeoCoordinator(hass, mock_config_entry.entry_id, MagicMock(), "0.0.0.0", 3072)
    maison, lounge = (coord._touch_partition(n) for n in (1, 2))
    sensor = DscNeoPartitionChimeEnabled(coord, mock_config_entry, 1)
    assert sensor.is_on is None
    with patch.object(coord, "_send_partition_signal") as signal:
        for mask, first, second in (
            (2, False, True), (3, True, True), (1, True, False), (0, False, False),
        ):
            _receive(coord, decode_message(0x0819, bytes([mask])))
            assert sensor.is_on is first
            assert lounge.is_door_chime_enabled is second
        assert signal.call_count == 5
        _receive(coord, decode_message(0x0819, b"\x00"))
        assert signal.call_count == 5
    assert not maison.alarm_status_received
    assert set(coord.partitions) == {1, 2}


async def test_bundled_chime_and_snapshot_reconciliation(hass):
    coord = DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    maison = coord._touch_partition(1)
    _receive(coord, decode_multiple_message_packet(bytes.fromhex("05023901010205021001030103081901")))
    assert maison.is_door_chime_enabled and coord.zones[3].is_open
    for invalid in (b"", b"\x00\x00"):
        _receive(coord, decode_message(0x0819, invalid))
        assert maison.is_door_chime_enabled
    coord._update_partition_status(ModulePartitionStatus(1, bytes.fromhex("021010")))
    assert not maison.is_door_chime_enabled
    assert maison.is_alarm_in_memory
