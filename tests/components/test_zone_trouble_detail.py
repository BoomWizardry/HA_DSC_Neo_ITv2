"""Replay HS2064 trouble notifications from a contact and a motion detector."""

from unittest.mock import MagicMock, patch

import pytest

from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator
from custom_components.dsc_neo_itv2.dsc_itv2.messages import (
    decode_message,
    decode_multiple_message_packet,
)
from custom_components.dsc_neo_itv2.dsc_itv2.session import Notification


def _receive(coord, body, *, bundled=False):
    data = bytes.fromhex(body)
    msg = decode_multiple_message_packet(data) if bundled else decode_message(0x0823, data)
    coord._handle_notification(Notification(
        command=msg.COMMAND, command_name=type(msg).__name__, body=data, decoded=msg,
    ))


@pytest.mark.parametrize(("number", "active", "restore"), [
    (12, "05023901010309082301010101010c01", "01010101010c00"),
    (30, "01010101011e01", "01010101011e00"),
])
async def test_live_tamper(hass, number, active, restore):
    coord = DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    zone = coord._touch_zone(number)
    zone.raw_status = 0xC1
    zone.is_bypassed = zone.is_open = True
    with patch.object(coord, "_send_zone_signal") as signal:
        _receive(coord, active, bundled=number == 12)
        signal.assert_called_once_with(number)
        assert zone.is_tamper and zone.raw_status == 0xC3
        signal.reset_mock()
        _receive(coord, restore)
        signal.assert_called_once_with(number)
        assert not zone.is_tamper and zone.raw_status == 0xC1
    assert zone.is_bypassed and zone.is_open
    assert not coord.has_zone_snapshot(number)


async def test_ignore_unverified_details(hass):
    coord = DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    zone = coord._touch_zone(12)
    with patch.object(coord, "_send_zone_signal") as signal:
        for body in ("01010101010c", "01010101010c0100", "01010102010c01",
                     "01010103020c01", "01010103018101", "01010101010c02", "01010101010001", "01010101011e01"):
            _receive(coord, body)
        signal.assert_not_called()
    assert not zone.is_tamper and 30 not in coord.zones


async def test_battery_and_tamper_are_independent(hass):
    coord = DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    zone = coord._touch_zone(30)
    zone.raw_status = 0x80
    zone.is_bypassed = True
    with patch.object(coord, "_send_zone_signal") as signal:
        _receive(coord, "01010103011e01")
        assert zone.raw_status == 0x88 and zone.is_low_battery and not zone.is_tamper
        _receive(coord, "01010101011e01")
        assert zone.raw_status == 0x8A and zone.is_tamper and zone.is_low_battery
        _receive(coord, "01010101011e00")
        assert zone.raw_status == 0x88 and not zone.is_tamper and zone.is_low_battery
        # Synthetic restore. Only the activation was captured for battery.
        _receive(coord, "01010103011e00")
        assert zone.raw_status == 0x80 and not zone.is_low_battery
        assert signal.call_count == 4
    assert zone.is_bypassed and not zone.is_trouble
    assert not coord.has_zone_snapshot(30)
