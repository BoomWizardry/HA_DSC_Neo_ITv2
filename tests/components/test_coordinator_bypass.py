"""Zone bypass writes require an authenticated, serialized user-menu session."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.dsc_neo_itv2 import coordinator as coord_mod
from custom_components.dsc_neo_itv2.const import CONF_USER_PIN
from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator
from custom_components.dsc_neo_itv2.dsc_itv2.enums import ProgrammingMode
from custom_components.dsc_neo_itv2.dsc_itv2.messages import (
    ConfigurationEnter,
    ConfigurationExit,
    ModuleZoneStatus,
    SingleZoneBypassWrite,
)
from custom_components.dsc_neo_itv2.dsc_itv2.session import ConnectionSettings


@pytest.fixture
def coordinator(hass, mock_config_entry):
    """Use the production coordinator with a fake, already-connected panel."""
    mock_config_entry.add_to_hass(hass)
    coordinator = DscNeoCoordinator(
        hass=hass,
        entry_id=mock_config_entry.entry_id,
        settings=ConnectionSettings(),
        host="127.0.0.1",
        port=3072,
    )
    connection = MagicMock()
    connection.is_open = True
    connection.send_message = AsyncMock()
    coordinator._active_conn = connection

    def report(_reason):
        write = connection.send_message.await_args_list[-2].args[0]
        coordinator._update_zones(ModuleZoneStatus(
            write.zone_number, 1, 1, bytes([0x80 if write.bypass_state else 0]),
        ))

    coordinator._schedule_zone_status_refresh = report
    return coordinator, connection


@pytest.mark.parametrize("bypass", [True, False])
async def test_bypass_enters_authenticated_user_menu(coordinator, mock_config_entry, bypass):
    """A write uses the requested partition/zone and never installer mode."""
    coordinator, connection = coordinator
    await coordinator.async_bypass_zone(partition=2, zone=7, bypass=bypass)

    messages = [call.args[0] for call in connection.send_message.await_args_list]
    assert messages == [
        ConfigurationEnter(
            command_sequence=0,
            partition=2,
            programming_mode=int(ProgrammingMode.UserBypassProgramming),
            access_code=mock_config_entry.data[CONF_USER_PIN],
            read_write=1,
        ),
        SingleZoneBypassWrite(
            command_sequence=0, partition=2, zone_number=7, bypass_state=int(bypass)
        ),
        ConfigurationExit(command_sequence=0, partition=2),
    ]


async def test_missing_user_pin_uses_empty_code(hass, coordinator, mock_config_entry):
    """Allow panels whose user bypass menu does not require a PIN."""
    coordinator, connection = coordinator
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={key: value for key, value in mock_config_entry.data.items() if key != CONF_USER_PIN},
    )
    await coordinator.async_bypass_zone(partition=1, zone=7, bypass=True)
    assert connection.send_message.await_args_list[0].args[0].access_code == ""


@pytest.mark.parametrize("source", ["missing", "blank", "stored", "one_time"])
async def test_unconfirmed_bypass_pin_guidance(
    hass, coordinator, mock_config_entry, monkeypatch, source,
):
    coord, connection = coordinator
    data = dict(mock_config_entry.data)
    data.pop(CONF_USER_PIN, None)
    if source in ("blank", "stored"):
        data[CONF_USER_PIN] = "   " if source == "blank" else "0123"
    hass.config_entries.async_update_entry(mock_config_entry, data=data)
    coord.zone_partition_assignment = {2: [7]}
    coord._touch_partition(2).arm_state_received = True
    coord._update_zones(ModuleZoneStatus(7, 1, 1, bytes(1)))
    coord._schedule_zone_status_refresh = MagicMock()
    monkeypatch.setattr(coord_mod, "BYPASS_CONFIRM_TIMEOUT", 0.01)
    monkeypatch.setattr(coord_mod, "BYPASS_PHASE_TIMEOUT", 0.01)
    code = "0123" if source == "one_time" else None
    with pytest.raises(RuntimeError, match="bypass change unconfirmed") as error:
        await coord.async_bypass_zone(2, 7, True, user_code=code, from_switch=source == "missing")
    message = str(error.value)
    assert "0123" not in message
    assert "Check the keypad" in message
    if source in ("missing", "blank"):
        assert "No user PIN was sent" in message
        assert "Stored user PIN" in message
    else:
        assert "No user PIN" not in message
        assert "user PIN permissions" in message
    assert connection.send_message.await_count == 3


async def test_concurrent_bypass_sessions_do_not_interleave(coordinator):
    """Separate writes must not enter or exit another call's user menu."""
    coordinator, connection = coordinator
    await asyncio.gather(
        coordinator.async_bypass_zone(partition=1, zone=7, bypass=True),
        coordinator.async_bypass_zone(partition=2, zone=8, bypass=False),
    )
    messages = [call.args[0] for call in connection.send_message.await_args_list]
    assert [type(message) for message in messages] == [
        ConfigurationEnter,
        SingleZoneBypassWrite,
        ConfigurationExit,
        ConfigurationEnter,
        SingleZoneBypassWrite,
        ConfigurationExit,
    ]
    assert [message.partition for message in messages] == [1, 1, 1, 2, 2, 2]


async def test_write_failure_exits_user_menu_and_propagates(coordinator):
    """A failed write must not leave the panel in the user menu."""
    coordinator, connection = coordinator
    connection.send_message.side_effect = [None, RuntimeError("write failed"), None]
    with pytest.raises(RuntimeError, match="write failed"):
        await coordinator.async_bypass_zone(partition=1, zone=7, bypass=True)
    assert isinstance(connection.send_message.await_args_list[-1].args[0], ConfigurationExit)
    assert not coordinator._bypass_lock.locked()


async def test_cancellation_exits_user_menu(coordinator):
    """Cancellation after entry also attempts user-menu cleanup."""
    coordinator, connection = coordinator
    entered = asyncio.Event()

    async def send_message(message):
        if isinstance(message, ConfigurationEnter):
            entered.set()

    connection.send_message.side_effect = send_message
    task = asyncio.create_task(coordinator.async_bypass_zone(partition=1, zone=7, bypass=True))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert isinstance(connection.send_message.await_args_list[-1].args[0], ConfigurationExit)
    assert not coordinator._bypass_lock.locked()


async def test_disconnect_during_write_does_not_attempt_exit(coordinator):
    """Do not send cleanup to an already-closed connection."""
    coordinator, connection = coordinator

    async def send_message(message):
        if isinstance(message, SingleZoneBypassWrite):
            connection.is_open = False
            raise ConnectionError("disconnected")

    connection.send_message.side_effect = send_message
    with pytest.raises(ConnectionError, match="disconnected"):
        await coordinator.async_bypass_zone(partition=1, zone=7, bypass=True)
    assert connection.send_message.await_count == 2
    assert not coordinator._bypass_lock.locked()


async def test_failed_menu_entry_does_not_attempt_exit(coordinator):
    """No user-menu session was entered if the first send fails."""
    coordinator, connection = coordinator
    connection.send_message.side_effect = ConnectionError("entry failed")
    with pytest.raises(ConnectionError, match="entry failed"):
        await coordinator.async_bypass_zone(partition=1, zone=7, bypass=True)
    connection.send_message.assert_awaited_once()
    assert not coordinator._bypass_lock.locked()


@pytest.mark.parametrize("reply", [
    None,
    ModuleZoneStatus(8, 1, 1, b"\x80"),
    ModuleZoneStatus(7, 1, 1, b"\x00"),
    ModuleZoneStatus(7, 1, 2, b"\x80"),
])
async def test_bypass_needs_a_matching_complete_report(coordinator, monkeypatch, reply):
    coord, connection = coordinator
    coord._touch_zone(7).is_bypassed = True
    monkeypatch.setattr(coord_mod, "BYPASS_CONFIRM_TIMEOUT", 0.01)

    def report(_reason):
        if reply is not None:
            coord._update_zones(reply)

    coord._schedule_zone_status_refresh = report
    with pytest.raises(RuntimeError, match="unconfirmed"):
        await coord.async_bypass_zone(partition=1, zone=7, bypass=True)
    assert connection.send_message.await_count == 3
    assert coord._bypass_confirmation is None
    assert not coord._bypass_lock.locked()


async def test_confirmation_from_replacement_connection_is_invalid(coordinator):
    coord, _ = coordinator

    def report(_reason):
        coord._active_conn = MagicMock(is_open=True)
        coord._update_zones(ModuleZoneStatus(7, 1, 1, b"\x80"))

    coord._schedule_zone_status_refresh = report
    with pytest.raises(RuntimeError, match="connection changed"):
        await coord.async_bypass_zone(partition=1, zone=7, bypass=True)
    assert coord._bypass_confirmation is None


async def test_one_time_bypass_pin_never_replaces_stored_pin(coordinator, mock_config_entry):
    coord, connection = coordinator
    stored = mock_config_entry.data.get(CONF_USER_PIN)
    coord.zone_partition_assignment = {2: [7]}
    coord._touch_partition(2).arm_state_received = True
    coord._update_zones(ModuleZoneStatus(7, 1, 1, bytes(1)))
    await coord.async_bypass_zone(2, 7, True, user_code="0123")
    assert connection.send_message.await_args_list[0].args[0].access_code == "0123"
    assert mock_config_entry.data.get(CONF_USER_PIN) == stored
    await coord.async_bypass_zone(2, 7, False)
    assert connection.send_message.await_args_list[3].args[0].access_code == (stored or "")


@pytest.mark.parametrize("code", ["", "12", "1234567", "12ab", " 0123", "\uff11\uff12\uff13\uff14"])
async def test_invalid_explicit_code_does_not_fall_back(coordinator, code):
    coord, connection = coordinator
    with pytest.raises(RuntimeError, match="Invalid user code"):
        await coord.async_bypass_zone(2, 7, True, user_code=code)
    connection.send_message.assert_not_awaited()


@pytest.mark.parametrize("case", ["missing", "armed", "stale", "moved", "already"])
async def test_one_time_request_rechecks_target(coordinator, case):
    coord, connection = coordinator
    coord.zone_partition_assignment = {2: [] if case == "moved" else [7]}
    part = coord._touch_partition(2)
    part.arm_state_received = case != "missing"
    part.is_armed = case == "armed"
    if case != "stale":
        coord._update_zones(ModuleZoneStatus(7, 1, 1, bytes([128 if case == "already" else 0])))
    with pytest.raises(RuntimeError, match="state changed"):
        await coord.async_bypass_zone(2, 7, True, user_code="0123")
    connection.send_message.assert_not_awaited()


@pytest.mark.parametrize("source", ["card", "switch"])
async def test_bypass_control_rechecks_after_configuration_read(coordinator, source):
    coord, connection = coordinator
    coord.zone_partition_assignment = {2: [7]}
    coord.zone_definitions = {7: 3}
    coord.zone_attributes_functional = {7: 8}
    coord._touch_partition(2).arm_state_received = True
    coord._update_zones(ModuleZoneStatus(7, 1, 1, bytes(1)))
    kwargs = {"user_code": "0123"} if source == "card" else {"from_switch": True}
    async with coord._bypass_lock:
        task = asyncio.create_task(coord.async_bypass_zone(2, 7, True, **kwargs))
        await asyncio.sleep(0)
        coord.zone_attributes_functional[7] = 0
    with pytest.raises(RuntimeError, match="eligible"):
        await task
    connection.send_message.assert_not_awaited()
