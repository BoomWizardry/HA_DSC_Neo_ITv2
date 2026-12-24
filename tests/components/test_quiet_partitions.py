"""Replay quiet and active HS2064 partitions without a real clock."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.dsc_neo_itv2 import coordinator as dsc
from custom_components.dsc_neo_itv2.dsc_itv2.messages import decode_message


def _snapshot(coord, selector, data):
    coord._update_partition_status(
        dsc.ModulePartitionStatus(partition=selector, partition_status=bytes.fromhex(data))
    )


@pytest.mark.parametrize("data", ["020000", "022000"])
async def test_quiet_passes(hass, data):
    coord = dsc.DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    conn = MagicMock(is_open=True, send_message=AsyncMock())
    coord._active_conn = conn
    coord.max_partitions = 2
    with patch.object(dsc, "time") as clock, patch.object(dsc.asyncio, "sleep"):
        clock.monotonic.return_value = 0
        _snapshot(coord, 1, data)
        _snapshot(coord, 2, "050000")
        seq = 62
        for elapsed in (60, 122, 184, 246):
            clock.monotonic.return_value = elapsed
            seq = await coord._refresh_status_pass(conn, seq, retry=False)
    calls = [call.args[0] for call in conn.send_message.await_args_list]
    assert [m.request.partition for m in calls] == [2, 2, 1, 2, 1, 2]
    assert [m.command_sequence for m in calls] == [62, 63, 32, 33, 34, 35]


@pytest.mark.parametrize("data", ["02", "0200", "020200", "020011", "020002", "021010", "220000", "020800"])
async def test_nonquiet_snapshot_resumes_reads(hass, data):
    coord = dsc.DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    _snapshot(coord, 1, "020000")
    assert coord._defer_quiet_partition(coord.partitions[1])
    _snapshot(coord, 1, data)
    assert not coord._defer_quiet_partition(coord.partitions[1])


async def test_zone_trouble_resumes_all_partitions(hass):
    coord = dsc.DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    for selector in (1, 2, 4, 8):
        _snapshot(coord, selector, "020000")
    msg = decode_message(0x0823, bytes.fromhex("01010101011e01"))
    coord._handle_notification(dsc.Notification(
        command=msg.COMMAND, command_name="test", body=b"", decoded=msg,
    ))
    assert all(part.quiet_since is None for part in coord.partitions.values())


async def test_hs2064_idle_frames(hass):
    coord = dsc.DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    conn = MagicMock(is_open=True, send_message=AsyncMock())
    coord._active_conn = conn
    coord.max_partitions = 4
    frames = ("010103020010", "010203020010", "010403020010", "010803020010")
    with patch.object(dsc, "time") as clock, patch.object(dsc.asyncio, "sleep"):
        clock.monotonic.return_value = 0
        for frame in frames:
            coord._update_partition_status(decode_message(0x0812, bytes.fromhex(frame)))
        assert all(p.raw_status3 == 0x10 for p in coord.partitions.values())
        for elapsed in (62, 125):
            clock.monotonic.return_value = elapsed
            assert await coord._refresh_status_pass(conn, 32, retry=False) == 32
        conn.send_message.assert_not_awaited()
        clock.monotonic.return_value = 185
        assert await coord._refresh_status_pass(conn, 32, retry=False) == 36
    assert [c.args[0].request.partition for c in conn.send_message.await_args_list] == [1, 2, 4, 8]
