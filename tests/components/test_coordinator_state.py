"""Coordinator state regressions reported from real panels."""

from __future__ import annotations

from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
import pytest

from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator
from custom_components.dsc_neo_itv2.dsc_itv2 import messages
from custom_components.dsc_neo_itv2.dsc_itv2.enums import ArmingMode
from custom_components.dsc_neo_itv2.dsc_itv2.messages import (
    NotificationArmDisarm,
    NotificationLabelText,
    SectionReadResponse,
)
from custom_components.dsc_neo_itv2.dsc_itv2.session import ConnectionSettings, Notification
from custom_components.dsc_neo_itv2.storage import CachedPanelConfig


def _coordinator(hass: HomeAssistant) -> DscNeoCoordinator:
    return DscNeoCoordinator(
        hass=hass,
        entry_id="test-entry",
        settings=ConnectionSettings(),
        host="0.0.0.0",
        port=3072,
    )


def test_section_200_is_an_lsb_first_partition_bitmap(hass: HomeAssistant):
    coordinator = _coordinator(hass)
    coordinator.max_partitions = 4

    coordinator._handle_section_read_response(
        SectionReadResponse(
            section_address=(200, 1),
            section_data=b"\x0a",
        )
    )

    assert coordinator.partition_enabled == {
        1: False,
        2: True,
        3: False,
        4: True,
    }


def test_unknown_partition_is_not_hidden_by_incomplete_panel_config(
    hass: HomeAssistant,
):
    coordinator = _coordinator(hass)
    coordinator.has_panel_config = True

    assert coordinator.is_partition_enabled(1)

    coordinator.partition_enabled[1] = False

    assert not coordinator.is_partition_enabled(1)


def test_confirmed_disarm_clears_entry_and_exit_delays(hass: HomeAssistant):
    coordinator = _coordinator(hass)
    coordinator._fire_event = MagicMock()
    coordinator._send_partition_signal = MagicMock()
    partition = coordinator._touch_partition(1)
    partition.is_armed = True
    partition.arming_mode = int(ArmingMode.AwayArm)
    partition.is_exit_delay = True
    partition.exit_delay_seconds = 30
    partition.is_entry_delay = True
    partition.entry_delay_seconds = 45

    coordinator._handle_arm_disarm(
        NotificationArmDisarm(
            partition=1,
            arm_mode=int(ArmingMode.Disarm),
            method=0,
            user_id=1,
        )
    )

    assert not partition.is_armed
    assert partition.arming_mode == int(ArmingMode.Disarm)
    assert not partition.is_exit_delay
    assert partition.exit_delay_seconds == 0
    assert not partition.is_entry_delay
    assert partition.entry_delay_seconds == 0


def test_cached_config_materializes_enabled_entities_with_labels(
    hass: HomeAssistant,
):
    coordinator = _coordinator(hass)

    coordinator._apply_cached_config(
        CachedPanelConfig(
            max_zones=16,
            max_partitions=2,
            zone_definitions={"1": 3, "12": 5, "13": 0},
            partition_enabled={"1": True, "2": False},
            zone_labels={"1": "Front door", "12": "Garage door"},
            partition_labels={"1": "Home"},
        )
    )

    assert coordinator.has_panel_config
    assert set(coordinator.zones) == {1, 12}
    assert coordinator.zones[1].label == "Front door"
    assert coordinator.zones[12].label == "Garage door"
    assert 13 not in coordinator.zones
    assert set(coordinator.partitions) == {1}
    assert coordinator.partitions[1].label == "Home"


def test_late_label_response_is_scheduled_for_cache_persistence(
    hass: HomeAssistant,
):
    coordinator = _coordinator(hass)
    coordinator.has_panel_config = True
    coordinator._schedule_label_cache_save = MagicMock()
    coordinator._touch_zone(12)

    coordinator._update_labels(
        NotificationLabelText(
            collection=0xD1,
            start=12,
            end=12,
            labels=("Garage door",),
        )
    )

    assert coordinator.zone_labels[12] == "Garage door"
    assert coordinator.zones[12].label == "Garage door"
    coordinator._schedule_label_cache_save.assert_called_once_with()


async def test_a_zone_change_also_wakes_the_zone_counts(hass: HomeAssistant):
    """B1: the open/bypassed counts must not wait for the next partition
    status (the panel sends Ready before the zone status)."""
    from homeassistant.helpers.dispatcher import async_dispatcher_connect

    from custom_components.dsc_neo_itv2.const import SIGNAL_ZONES_CHANGED

    coordinator = _coordinator(hass)
    calls: list[int] = []
    unsub = async_dispatcher_connect(
        hass, f"{SIGNAL_ZONES_CHANGED}_{coordinator.entry_id}", lambda: calls.append(1),
    )
    coordinator._send_zone_signal(3)
    await hass.async_block_till_done()
    unsub()

    assert calls == [1]


def test_panel_labels_lose_their_lcd_padding():
    """B7: keypad labels are two padded 16-character lines."""
    from custom_components.dsc_neo_itv2.coordinator import clean_label

    assert clean_label("Zone 1          Agter Deur      ") == "Zone 1 Agter Deur"
    assert clean_label("Sitkamer") == "Sitkamer"
    assert clean_label(None) == ""


def test_the_device_name_never_carries_the_integration_id(hass: HomeAssistant):
    """B8: entity ids are derived from the device name."""
    coordinator = _coordinator(hass)
    coordinator.panel_session_id = "123456789012"

    info = coordinator.panel_device_info

    assert info["name"] == "DSC Neo"
    assert info["serial_number"] == "123456789012"


# B3: the panel says "armed" a moment before "exit delay started".


def _arm(coordinator: DscNeoCoordinator) -> None:
    coordinator._handle_arm_disarm(
        NotificationArmDisarm(
            partition=1, arm_mode=int(ArmingMode.AwayArm), method=0, user_id=1,
        )
    )


def _exit_delay(coordinator: DscNeoCoordinator, flags: int, seconds: int) -> None:
    from custom_components.dsc_neo_itv2.dsc_itv2.messages import NotificationExitDelay

    msg = NotificationExitDelay(partition=1, delay_flags=flags, duration_in_seconds=seconds)
    coordinator._handle_notification(
        Notification(command=0, command_name="NotificationExitDelay", body=b"", decoded=msg)
    )


async def test_arming_shows_exit_delay_before_the_panel_confirms_it(hass: HomeAssistant):
    coordinator = _coordinator(hass)
    coordinator._fire_event = MagicMock()
    coordinator._touch_partition(1)

    _arm(coordinator)

    partition = coordinator.partitions[1]
    assert partition.is_armed
    assert partition.is_exit_delay  # "arming", not "armed away"

    _exit_delay(coordinator, 0x80, 20)
    assert partition.is_exit_delay
    assert 1 not in coordinator._provisional_exit
    await coordinator.async_stop()


async def test_an_unconfirmed_exit_delay_is_dropped(hass: HomeAssistant):
    from datetime import timedelta

    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    coordinator = _coordinator(hass)
    coordinator._fire_event = MagicMock()
    coordinator._touch_partition(1)

    _arm(coordinator)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=3))
    await hass.async_block_till_done()

    partition = coordinator.partitions[1]
    assert partition.is_armed
    assert not partition.is_exit_delay
    assert coordinator._provisional_exit == {}


async def test_disarming_during_the_assumed_exit_delay_clears_it(hass: HomeAssistant):
    coordinator = _coordinator(hass)
    coordinator._fire_event = MagicMock()
    coordinator._touch_partition(1)

    _arm(coordinator)
    coordinator._handle_arm_disarm(
        NotificationArmDisarm(
            partition=1, arm_mode=int(ArmingMode.Disarm), method=0, user_id=1,
        )
    )

    partition = coordinator.partitions[1]
    assert not partition.is_armed
    assert not partition.is_exit_delay
    assert coordinator._provisional_exit == {}


async def test_rearming_an_armed_partition_assumes_nothing(hass: HomeAssistant):
    coordinator = _coordinator(hass)
    coordinator._fire_event = MagicMock()
    partition = coordinator._touch_partition(1)
    partition.is_armed = True

    _arm(coordinator)

    assert not partition.is_exit_delay
    assert coordinator._provisional_exit == {}


def test_ordinary_panel_message_keeps_debug_details(hass: HomeAssistant, caplog):
    """Ordinary traffic retains the raw debug capture."""
    import logging

    coordinator = _coordinator(hass)
    caplog.set_level(logging.DEBUG, logger="custom_components.dsc_neo_itv2.coordinator")

    coordinator._active_conn = MagicMock()
    coordinator._dispatch_event(
        coordinator._active_conn,
        Notification(command=0x0811, command_name="Unknown", body=b"\x01\x02", decoded=None),
    )

    assert "Panel message Unknown (0x0811) body=01 02 decoded=None" in caplog.text


@pytest.mark.parametrize("bundled", [False, True])
def test_debug_omits_wireless_record(hass, caplog, bundled):
    coordinator = _coordinator(hass)
    coordinator._active_conn = MagicMock()
    caplog.set_level("DEBUG", logger="custom_components.dsc_neo_itv2.coordinator")
    marker = b"TEST-RADIO"
    reply = SectionReadResponse((804, 0, 9), marker)
    msg = messages.MultipleMessagePacket((reply,)) if bundled else reply
    command, body = messages.encode_message(msg)
    coordinator._section_capture = []
    coordinator._dispatch_event(
        coordinator._active_conn, Notification(command, type(msg).__name__, body, msg),
    )

    assert coordinator._section_capture == [(reply.section_address, marker)]
    assert f"Panel message {type(msg).__name__} (0x{command:04x}) bytes={len(body)}" in caplog.text
    assert marker.hex(" ") not in caplog.text
    assert marker.hex() not in caplog.text
    assert marker.decode() not in caplog.text


@pytest.mark.parametrize("command", [0x0234, 0x0615])
def test_debug_omits_undecoded_enrollment(hass, caplog, command):
    coordinator = _coordinator(hass)
    coordinator._active_conn = MagicMock()
    caplog.set_level("DEBUG", logger="custom_components.dsc_neo_itv2.coordinator")
    marker = b"TEST-RADIO"
    fallback = messages.DefaultMessage(command, marker, "private-error")
    coordinator._dispatch_event(
        coordinator._active_conn, Notification(command, "Enrollment", marker, fallback),
    )
    assert f"Panel message Enrollment (0x{command:04x}) bytes={len(marker)}" in caplog.text
    assert "private-error" not in caplog.text
    assert marker.hex(" ") not in caplog.text
    assert marker.decode() not in caplog.text


@pytest.mark.parametrize("level", ["WARNING", "DEBUG"])
@pytest.mark.parametrize("bundled", [False, True])
def test_zone_alarm_log_omits_payload(hass, caplog, level, bundled):
    coordinator = _coordinator(hass)
    coordinator._active_conn = MagicMock()
    caplog.set_level(level, logger="custom_components.dsc_neo_itv2.coordinator")
    raw = bytes([2, 11, 23])
    reply = messages.ModuleStatusZoneAlarmStatus(raw_body=raw)
    msg = messages.MultipleMessagePacket((reply,)) if bundled else reply
    command, body = messages.encode_message(msg)
    coordinator._dispatch_event(
        coordinator._active_conn, Notification(command, type(msg).__name__, body, msg),
    )

    assert coordinator.zones[11].is_alarm and coordinator.zones[23].is_alarm
    assert "Zone alarm status (0x0840" in caplog.text
    assert raw.hex(" ") not in caplog.text
    assert raw.hex() not in caplog.text
    assert repr(raw) not in caplog.text
