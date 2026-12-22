"""Regression cases for HS2064 partition discovery and TL280 5.61 snapshots."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from custom_components.dsc_neo_itv2 import coordinator as dsc


@pytest.fixture
def panel():
    """Exercise the coordinator without starting a listener or writing to HA."""
    with patch.object(dsc, "PanelConfigStore"), patch.object(dsc, "async_dispatcher_send"):
        instance = dsc.DscNeoCoordinator(Mock(), "test", Mock(), "127.0.0.1", 0)
        with patch.object(instance, "_schedule_zone_status_refresh"):
            yield instance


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
            task = asyncio.create_task(panel._read_sections_session("", [], 1))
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
