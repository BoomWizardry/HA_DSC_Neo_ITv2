"""Disarm after an alarm: PR #5 (delays) and smarjancic 1.0.2 (latched alarm) together."""

from __future__ import annotations

from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant

from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator
from custom_components.dsc_neo_itv2.dsc_itv2.enums import ArmingMode
from custom_components.dsc_neo_itv2.dsc_itv2.messages import NotificationArmDisarm
from custom_components.dsc_neo_itv2.dsc_itv2.session import ConnectionSettings


def test_disarm_clears_delays_and_latched_alarm(hass: HomeAssistant):
    coordinator = DscNeoCoordinator(
        hass=hass,
        entry_id="test-entry",
        settings=ConnectionSettings(),
        host="0.0.0.0",
        port=3072,
    )
    coordinator._fire_event = MagicMock()
    coordinator._send_partition_signal = MagicMock()
    partition = coordinator._touch_partition(1)
    partition.is_armed = True
    partition.arming_mode = int(ArmingMode.AwayArm)
    partition.is_entry_delay = True
    partition.entry_delay_seconds = 30
    # An assigned intrusion zone identifies the cause of the latched alarm.
    coordinator.zone_definitions = {1: 3}
    coordinator.zone_partition_assignment = {1: [1]}
    coordinator._touch_zone(1).is_alarm = True
    coordinator._apply_alarm_memory(partition, False)
    coordinator._apply_alarm_memory(partition, True)
    coordinator._recompute_alarm(partition)
    assert partition.is_in_alarm
    assert partition.is_burglary_alarm

    coordinator._handle_arm_disarm(
        NotificationArmDisarm(
            partition=1, arm_mode=int(ArmingMode.Disarm), method=0, user_id=1,
        )
    )

    assert not partition.is_armed
    assert not partition.is_entry_delay
    assert partition.entry_delay_seconds == 0
    assert not partition.is_in_alarm
    assert not partition.is_burglary_alarm
    # Alarm memory itself stays until the next arm, as on the keypad.
    assert partition.is_alarm_in_memory
