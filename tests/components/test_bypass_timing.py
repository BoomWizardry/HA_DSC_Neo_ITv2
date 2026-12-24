"""Timing remains independent of transport logging and omits credentials."""

import asyncio
from dataclasses import replace
import logging
from unittest.mock import AsyncMock, MagicMock

from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator
from custom_components.dsc_neo_itv2.dsc_itv2.messages import (
    ConfigurationEnter,
    ConfigurationExit,
    SingleZoneBypassWrite,
    decode_message,
    decode_programming_lead_in_out,
)
from custom_components.dsc_neo_itv2.dsc_itv2.session import Notification


async def test_timing_omits_pin_and_raw_data(hass, caplog):
    logger = "custom_components.dsc_neo_itv2.timing"
    caplog.set_level(logging.DEBUG, logger=logger)
    coord = DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    coord.zone_partition_assignment = {2: [30]}
    coord._touch_partition(2).arm_state_received = True
    coord._touch_zone(30)
    coord._zone_snapshots.add(30)

    async def send(msg):
        if isinstance(msg, ConfigurationEnter | ConfigurationExit):
            phase = int(isinstance(msg, ConfigurationExit))
            body = bytes.fromhex(f"0102{phase:02x}020001000361933598")
            decoded = decode_programming_lead_in_out(body)
        elif isinstance(msg, SingleZoneBypassWrite):
            body = bytes.fromhex("011e01")
            decoded = decode_message(0x0820, body)
        else:
            raise AssertionError("Unexpected read")
        coord._handle_notification(Notification(
            command=decoded.COMMAND, command_name="test", body=body, decoded=decoded,
        ))

    coord._active_conn = MagicMock(is_open=True)
    coord._active_conn.send_message = AsyncMock(side_effect=send)
    await coord.async_bypass_zone(2, 30, True, user_code="729631")
    lines = [r.getMessage() for r in caplog.records if r.name == logger]
    assert [line.split("ms ", 1)[1] for line in lines] == [
        "TX enter partition=2",
        "RX menu partition=2 phase=0 access=0 mode=3",
        "TX bypass zone=30 state=1",
        "RX bypass zone=30 state=1",
        "matching report",
        "TX exit partition=2",
        "RX menu partition=2 phase=1 access=0 mode=3",
        "confirmed",
        "finished",
    ]
    assert all("729631" not in line and "61933598" not in line for line in lines)
    coord._timing_start -= 16
    coord._timing("expired")
    assert coord._timing_start is None


async def test_menu_matches_only_current_interactive_bypass(hass):
    coord = DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    conn = MagicMock(is_open=True)
    coord._active_conn = conn
    signal = asyncio.Event()
    coord._bypass_menu_wait = (conn, 2, 0, signal)
    menu = decode_programming_lead_in_out(bytes.fromhex("010200020001000361933598"))
    for wrong in (replace(menu, partition=4), replace(menu, programming=1),
                  replace(menu, access=2), replace(menu, mode=0)):
        coord._receive_bypass_menu(wrong)
        assert not signal.is_set()
    coord._active_conn = MagicMock(is_open=True)
    coord._receive_bypass_menu(menu)
    assert not signal.is_set()
    coord._active_conn = conn
    coord._receive_bypass_menu(menu)
    assert signal.is_set()


async def test_lock_held_until_exit_report(hass):
    coord = DscNeoCoordinator(hass, "entry", MagicMock(), "0.0.0.0", 3072)
    menu = decode_programming_lead_in_out(bytes.fromhex("010200020001000361933598"))
    exit_sent = asyncio.Event()

    async def send(msg):
        if isinstance(msg, ConfigurationEnter):
            coord._receive_bypass_menu(menu)
        elif isinstance(msg, SingleZoneBypassWrite):
            coord._confirm_bypass_report(30, True)
        elif isinstance(msg, ConfigurationExit):
            exit_sent.set()

    coord._active_conn = MagicMock(is_open=True)
    coord._active_conn.send_message = AsyncMock(side_effect=send)
    task = asyncio.create_task(coord.async_bypass_zone(2, 30, True))
    async with asyncio.timeout(3):
        await exit_sent.wait()
        assert coord._bypass_lock.locked()
        coord._receive_bypass_menu(replace(menu, programming=1))
        await task
    assert coord._bypass_menu_wait is None
    assert not coord._bypass_lock.locked()
