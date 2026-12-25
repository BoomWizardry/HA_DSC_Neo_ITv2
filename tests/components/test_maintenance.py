"""Panel maintenance (E7): value names and the read-only coordinator read."""

from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.dsc_neo_itv2.coordinator import CONFIG_RETRY_PAUSE, DscNeoCoordinator
from custom_components.dsc_neo_itv2.dsc_itv2.enums import ProgrammingMode
from custom_components.dsc_neo_itv2.dsc_itv2.messages import (
    CommandResponse,
    ConfigurationEnter,
    ConfigurationExit,
    SectionRead,
    SectionReadResponse,
    SectionWrite,
)
from custom_components.dsc_neo_itv2.dsc_itv2.session import ConnectionSettings
from custom_components.dsc_neo_itv2.maintenance import (
    function_key_label,
    zone_title,
    zone_type_label,
)

# What the fake panel answers, by section address.
PANEL = {
    (1, 1): b"\x01", (1, 6): b"\x03", (1, 9): b"\x02",
    (861, 1): b"\x03", (861, 2): b"\x04", (861, 3): b"\x06",
    (861, 4): b"\x16", (861, 5): b"\x10",
    (5, 1): bytes([30, 45, 120, 10]),
}


# --------------------------------------------------------------------------
# Labels
# --------------------------------------------------------------------------


@pytest.mark.parametrize("value,label", [
    (5, "005 Interior Stay/Away"),
    (6, "006 Delay Stay/Away"),
    (1, "001 Delay 1"),
    (8, "008 Standard 24 Hour Fire"),
    (200, "200 Unknown type"),
])
def test_zone_type_labels(value, label):
    assert zone_type_label(value) == label


@pytest.mark.parametrize("zone,label,title", [
    (1, "Zone 1 Agter Deur", "Zone 1 Agter Deur"),
    (6, "Alice Slaapkamer 6", "Zone 6 Alice Slaapkamer 6"),
    (9, "zone 09 Sitkamer", "zone 09 Sitkamer"),
    (1, "Zone 12 Study", "Zone 1 Zone 12 Study"),
    (3, "", "Zone 3"),
])
def test_zone_titles_do_not_double_the_zone_number(zone, label, title):
    assert zone_title(zone, label) == title


def test_function_key_labels():
    assert function_key_label(2) == "02 Instant Stay Arm"
    assert function_key_label(5) == "05 [*][9] No-Entry Arm"
    assert function_key_label(63) == "63 Partition Select 3"
    assert function_key_label(50) == "50 (not in the keypad sheet)"


# --------------------------------------------------------------------------
# Coordinator read
# --------------------------------------------------------------------------


@pytest.fixture
def coordinator(hass, mock_config_entry):
    mock_config_entry.add_to_hass(hass)
    coordinator = DscNeoCoordinator(
        hass=hass, entry_id=mock_config_entry.entry_id,
        settings=ConnectionSettings(), host="127.0.0.1", port=3072,
    )
    coordinator.zone_definitions = {1: 1, 6: 3, 9: 2, 20: 0}
    connection = MagicMock()
    connection.is_open = True
    answers = dict(PANEL)

    async def send_message(message):
        if isinstance(message, SectionRead) and message.section_address in answers:
            if message.count > 1 and not connection.count_supported:
                return  # this panel ignores multi-item reads
            data = answers[message.section_address][:message.count]
            response = SectionReadResponse(
                section_address=message.section_address, section_data=data,
            )
            asyncio.get_running_loop().call_soon(
                coordinator._handle_section_read_response, response,
            )

    connection.send_message = AsyncMock(side_effect=send_message)
    connection.answers = answers
    connection.count_supported = True
    coordinator._active_conn = connection
    return coordinator, connection


def _sent(connection):
    return [c.args[0] for c in connection.send_message.await_args_list]


@pytest.fixture(autouse=True)
def fast_sleep():
    real = asyncio.sleep

    async def fast(*_args, **_kwargs):
        await real(0)

    with patch("custom_components.dsc_neo_itv2.coordinator.asyncio.sleep", new=fast):
        yield


async def test_read_is_read_only_and_always_exits(coordinator):
    coord, connection = coordinator

    data = await coord.async_read_sections(
        "5555", [((1, 6), 1), ((861, 4), 1), ((5, 1), 4)], timeout=0.2,
    )

    sent = _sent(connection)
    assert isinstance(sent[0], ConfigurationEnter)
    assert sent[0].programming_mode == int(ProgrammingMode.InstallersProgramming)
    assert sent[0].read_write == 0
    assert sent[0].access_code == "5555"
    assert isinstance(sent[-1], ConfigurationExit)
    assert not any(isinstance(m, SectionWrite) for m in sent)
    assert data == [b"\x03", b"\x16", bytes([30, 45, 120, 10])]


async def test_a_missing_answer_is_none_per_section(coordinator):
    coord, connection = coordinator
    del connection.answers[(861, 3)]

    data = await coord.async_read_sections(
        "5555", [((861, 2), 1), ((861, 3), 1)], timeout=0.05,
    )

    assert data == [b"\x04", None]


async def test_no_answer_to_the_control_read_stops_and_exits(coordinator):
    coord, connection = coordinator
    connection.answers.clear()

    with pytest.raises(RuntimeError, match="no_answer"):
        await coord.async_read_sections("0000", [((1, 6), 1)], timeout=0.05)

    sent = _sent(connection)
    assert sum(isinstance(m, SectionRead) for m in sent) == 1
    assert isinstance(sent[-1], ConfigurationExit)


async def test_refused_while_armed(coordinator):
    coord, connection = coordinator
    coord._touch_partition(1).is_armed = True

    with pytest.raises(RuntimeError, match="armed"):
        await coord.async_read_sections("5555", [((1, 6), 1)])

    connection.send_message.assert_not_awaited()


async def test_refused_while_not_connected(coordinator):
    coord, connection = coordinator
    connection.is_open = False

    with pytest.raises(RuntimeError, match="not_connected"):
        await coord.async_read_sections("5555", [((1, 6), 1)])


async def test_a_keypad_change_refreshes_the_cached_zone_types(coordinator):
    coord, connection = coordinator
    coord.has_panel_config = True
    connection.answers[(1, 6)] = b"\x05"

    with patch.object(coord, "_save_cache_now", AsyncMock()) as save:
        await coord.async_read_sections("5555", [((1, 6), 1)], timeout=0.2)

    assert coord.zone_definitions[6] == 5
    save.assert_awaited_once()


async def test_an_unchanged_panel_does_not_rewrite_the_cache(coordinator):
    coord, _connection = coordinator
    coord.has_panel_config = True

    with patch.object(coord, "_save_cache_now", AsyncMock()) as save:
        await coord.async_read_sections("5555", [((1, 6), 1)], timeout=0.2)

    save.assert_not_awaited()


def _refuse_first_session(coordinator, connection):
    """The panel answers code 16 to the first session (still leaving the last one)."""
    real = connection.send_message.side_effect
    state = {"sessions": 0}

    async def send_message(message):
        if isinstance(message, ConfigurationEnter):
            state["sessions"] += 1
        if state["sessions"] == 1 and isinstance(message, SectionRead):
            event = MagicMock(decoded=CommandResponse(command_sequence=0, response_code=16))
            asyncio.get_running_loop().call_soon(coordinator._handle_notification, event)
            return
        await real(message)

    connection.send_message.side_effect = send_message
    return state


async def test_a_code_16_refusal_is_retried_once(coordinator):
    coord, connection = coordinator
    state = _refuse_first_session(coord, connection)

    data = await coord.async_read_sections("5555", [((1, 6), 1)], timeout=0.05)

    assert state["sessions"] == 2
    assert data == [b"\x03"]


async def test_a_wrong_code_is_not_retried(coordinator):
    coord, connection = coordinator
    connection.answers.clear()

    with pytest.raises(RuntimeError, match="no_answer"):
        await coord.async_read_sections("0000", [((1, 6), 1)], timeout=0.05)

    assert sum(isinstance(m, ConfigurationEnter) for m in _sent(connection)) == 1


async def test_back_to_back_sessions_wait_for_the_panel(coordinator):
    coord, _connection = coordinator
    pauses = []

    async def record(delay, *_args):
        pauses.append(delay)

    with patch("custom_components.dsc_neo_itv2.coordinator.asyncio.sleep", new=record):
        coord._last_config_exit = __import__("time").monotonic()
        await coord.async_read_sections("5555", [((1, 6), 1)], timeout=0.05)

    assert pauses and 0.5 < pauses[0] <= 1.0


async def test_read_sections_puts_a_control_read_first(coordinator):
    coord, connection = coordinator

    data = await coord.async_read_sections(
        "5555", [((804, 6, 3), 1), ((5, 1), 4)], timeout=0.05,
    )

    reads = [m.section_address for m in _sent(connection) if isinstance(m, SectionRead)]
    assert reads == [(1, 1), (804, 6, 3), (5, 1)]
    assert data == [None, bytes([30, 45, 120, 10])]


@pytest.mark.parametrize("kind", ["sections", "config"])
@pytest.mark.parametrize("failure", ["enter", "exit", "cancel", "disconnect"])
async def test_read_session_cleanup(coordinator, kind, failure):
    coord, connection = coordinator
    send = connection.send_message.side_effect

    async def interrupt(message):
        assert coord._bypass_lock.locked()
        if failure == "enter" and isinstance(message, ConfigurationEnter):
            raise ConnectionError("enter")
        if failure == "exit" and isinstance(message, ConfigurationExit):
            raise ConnectionError("exit")
        if isinstance(message, SectionRead):
            if failure == "cancel":
                raise asyncio.CancelledError
            if failure == "disconnect":
                connection.is_open = False
        await send(message)

    connection.send_message.side_effect = interrupt
    if kind == "sections":
        read = coord.async_read_sections("5555", [((1, 6), 1)], timeout=0.2)
    else:
        read = coord.async_read_config("5555", [], timeout=0.2)

    if failure == "disconnect":
        assert await read == ([None] if kind == "sections" else [])
    elif failure == "cancel":
        with pytest.raises(asyncio.CancelledError):
            await read
    else:
        with pytest.raises(ConnectionError, match=failure):
            await read

    exits = [m for m in _sent(connection) if isinstance(m, ConfigurationExit)]
    assert len(exits) == (1 if failure in ("cancel", "exit") else 0)
    assert coord._section_capture is None
    assert coord._response_capture is None
    assert not coord._section_waiters
    assert not coord._bypass_lock.locked()


# --- Configuration requests (users, schedules): read-only session -------------


@pytest.mark.parametrize("phase", ["status", "control", "config"])
@pytest.mark.parametrize("error", [ConnectionError, TimeoutError, asyncio.CancelledError])
async def test_interrupted_send_releases_waiter(coordinator, phase, error):
    from custom_components.dsc_neo_itv2.probe import status_detail_requests

    coord, connection = coordinator
    requests = status_detail_requests([])
    request, reply_type = requests[0]
    send = connection.send_message.side_effect

    async def interrupt(message):
        if phase == "control" and isinstance(message, SectionRead):
            assert message.section_address in coord._section_waiters
            raise error("send interrupted")
        if message is request:
            assert reply_type in coord._msg_waiters
            raise error("send interrupted")
        await send(message)

    connection.send_message.side_effect = interrupt
    coord.recorder.start(coord)
    with pytest.raises(error, match="send interrupted"):
        if phase == "status":
            await coord.async_status_requests(requests)
        else:
            await coord.async_read_config("5555", requests)

    assert not coord._section_waiters
    assert not coord._msg_waiters
    assert not coord._bypass_lock.locked()
    coord.recorder.stop()
    rows = coord.recorder.export()["events"]
    coord.recorder.clear()
    interrupted = next(r for r in rows if r["event"] == "request_interrupted")
    assert interrupted["waiters_pending"] is False
    assert "send interrupted" not in str(rows)
    if phase != "status":
        assert isinstance(_sent(connection)[-1], ConfigurationExit)
        assert rows[-1]["event"] == "session_cleanup"
        assert rows[-1]["captures_released"]


async def test_status_timeout_preserves_replacement_waiter(coordinator):
    from custom_components.dsc_neo_itv2.probe import status_detail_requests

    coord, connection = coordinator
    requests = status_detail_requests([])
    _, reply_type = requests[0]
    replacement = asyncio.get_running_loop().create_future()

    async def replace_waiter(message):
        coord._msg_waiters[reply_type] = replacement

    connection.send_message.side_effect = replace_waiter
    coord.recorder.start(coord)
    assert await coord.async_status_requests(requests, timeout=0) == [None]
    assert coord._msg_waiters.get(reply_type) is replacement
    assert not replacement.done()
    coord.recorder.stop()
    last = coord.recorder.export()["events"][-1]
    coord.recorder.clear()
    assert last["event"] == "reply_timeout" and last["waiters_pending"]


async def test_config_requests_match_replies_by_type(coordinator):
    from custom_components.dsc_neo_itv2.dsc_itv2 import messages as m
    from custom_components.dsc_neo_itv2.dsc_itv2.session import Notification

    coord, connection = coordinator
    section_reply = connection.send_message.side_effect

    def notify(decoded):
        asyncio.get_running_loop().call_soon(coord._handle_notification, Notification(
            command=0, command_name=type(decoded).__name__, body=b"", decoded=decoded))

    async def send_message(message):
        await section_reply(message)
        if isinstance(message, m.AccessCodeAttributeReadRequest):
            notify(m.AccessCodeAttributeReadResponse(
                access_code_start=1, access_code_count=2, data_width=1,
                attributes=bytes([1, 0])))
        elif isinstance(message, m.UserCodeConfigurationReadRequest):
            notify(m.CommandResponse(command_sequence=0, response_code=1))

    connection.send_message.side_effect = send_message
    requests = [
        (m.AccessCodeAttributeReadRequest(command_sequence=0, access_code_start=1,
                                          access_code_count=2),
         m.AccessCodeAttributeReadResponse),
        (m.UserCodeConfigurationReadRequest(command_sequence=0, user_code_start=1,
                                            user_code_count=2),
         m.UserCodeConfigurationReadResponse),
        (m.AccessCodePartitionAssignmentReadRequest(command_sequence=0, access_code_start=1,
                                                    access_code_count=2),
         m.AccessCodePartitionAssignmentReadResponse),
    ]

    replies = await coord.async_read_config("5555", requests, timeout=0.05)

    assert isinstance(replies[0], m.AccessCodeAttributeReadResponse)
    assert replies[0].attributes == bytes([1, 0])
    assert replies[1] == 1          # refused by the panel
    assert replies[2] is None       # no answer
    sent = _sent(connection)
    assert isinstance(sent[0], ConfigurationEnter) and sent[0].read_write == 0
    assert isinstance(sent[1], SectionRead) and sent[1].section_address == (1, 1)
    assert isinstance(sent[-1], ConfigurationExit)
    assert not coord._msg_waiters


async def test_config_requests_stop_on_a_wrong_code(coordinator):
    from custom_components.dsc_neo_itv2.dsc_itv2 import messages as m

    coord, connection = coordinator
    connection.answers.clear()

    with pytest.raises(RuntimeError, match="no_answer"):
        await coord.async_read_config("0000", [
            (m.AccessCodeAttributeReadRequest(command_sequence=0, access_code_start=1,
                                              access_code_count=1),
             m.AccessCodeAttributeReadResponse)], timeout=0.05)

    sent = _sent(connection)
    assert not any(isinstance(x, m.AccessCodeAttributeReadRequest) for x in sent)
    assert isinstance(sent[-1], ConfigurationExit)


def test_user_labels_are_kept(coordinator):
    from custom_components.dsc_neo_itv2.dsc_itv2 import messages as m

    coord, _connection = coordinator
    coord._update_labels(m.NotificationLabelText(
        collection=0xD9, start=1, end=2, labels=("User 01         ", "Alice           ")))

    assert coord.user_labels == {1: "User 01", 2: "Alice"}


async def test_config_requests_follow_a_planner(coordinator):
    from custom_components.dsc_neo_itv2.dsc_itv2 import messages as m

    coord, connection = coordinator
    calls: list[int] = []

    def plan(replies):
        calls.append(len(replies))
        if len(replies) == 2:
            return None
        return (m.AccessCodeAttributeReadRequest(
            command_sequence=0, access_code_start=len(replies) + 1, access_code_count=1,
        ), m.AccessCodeAttributeReadResponse)

    replies = await coord.async_read_config("5555", plan, timeout=0.05)

    assert replies == [None, None]
    assert calls == [0, 1, 2]
    assert isinstance(_sent(connection)[-1], ConfigurationExit)


async def test_user_menu_session_uses_the_master_code_without_a_control_read(coordinator):
    from custom_components.dsc_neo_itv2.dsc_itv2 import messages as m

    coord, connection = coordinator

    await coord.async_read_config("2468", [
        (m.AccessCodeAttributeReadRequest(command_sequence=0, access_code_start=1,
                                          access_code_count=1),
         m.AccessCodeAttributeReadResponse)],
        timeout=0.05, mode=ProgrammingMode.AccessCodeProgramming)

    sent = _sent(connection)
    assert sent[0].programming_mode == int(ProgrammingMode.AccessCodeProgramming)
    assert sent[0].access_code == "2468" and sent[0].read_write == 0
    assert not any(isinstance(x, SectionRead) for x in sent)
    assert isinstance(sent[-1], ConfigurationExit)


async def test_probe_runs_each_group_in_its_own_way(coordinator):
    from custom_components.dsc_neo_itv2 import probe
    from custom_components.dsc_neo_itv2.dsc_itv2 import messages as m
    from custom_components.dsc_neo_itv2.dsc_itv2.session import Notification

    coord, connection = coordinator
    section_reply = connection.send_message.side_effect

    def notify(decoded):
        asyncio.get_running_loop().call_soon(coord._handle_notification, Notification(
            command=0, command_name=type(decoded).__name__, body=b"", decoded=decoded))

    async def send_message(message):
        await section_reply(message)
        if isinstance(message, m.CommandRequestMessage) and isinstance(
                message.request, m.ModuleStatusDoorChimeStatus):
            notify(m.ModuleStatusDoorChimeStatus(raw_body=b"\x01\x01"))
        elif isinstance(message, m.ConfigurationReadAutoArmTime):
            notify(m.CommandResponse(command_sequence=0, response_code=16))
        elif isinstance(message, m.LoggingGetEventBufferInformation) and message.raw_body == b"\x01":
            notify(m.CommandError(nack_command=0x0100, nack_code=1))

    connection.send_message.side_effect = send_message
    steps = probe.probe_steps()

    replies = dict(zip((s.key for s in steps),
                       await coord.async_probe("5555", "1234", steps, timeout=0.05),
                       strict=True))

    assert replies["door_chime"].raw_body == b"\x01\x01"
    # Every inbound message during the probe is recorded (other reply types too).
    assert {"command": "0x0819", "type": "ModuleStatusDoorChimeStatus", "body": "01 01"} in (
        coord.probe_inbound)
    assert coord._probe_capture is None
    assert replies["auto_arm_uf_01"] == 16
    assert replies["event_info_01"] == ("nack", 1)       # rejected at once
    assert replies["event_info_0101"] is None
    enters = [c for c in _sent(connection) if isinstance(c, ConfigurationEnter)]
    # Round 2 runs in the user functions menu only (master code), read-only.
    assert [(e.programming_mode, e.access_code, e.read_write) for e in enters] == [
        (2, "1234", 0)]
    assert not coord._msg_waiters


async def test_probe_refuses_a_request_that_is_not_allowed(coordinator):
    from custom_components.dsc_neo_itv2 import probe
    from custom_components.dsc_neo_itv2.dsc_itv2 import messages as m

    coord, connection = coordinator
    bad = probe.ProbeStep("bad", "Write", probe.NO_SESSION,
                          m.SectionWrite(command_sequence=0, section_address=(1, 1),
                                         section_data=b"\x00"), m.SectionReadResponse)
    with pytest.raises(ValueError):
        await coord.async_probe("5555", "1234", [bad])
    connection.send_message.assert_not_called()


async def test_wireless_reply_metadata(coordinator):
    coord, connection = coordinator
    addresses = [(804, 6, sub) for sub in (1, 2, 3, 16)]
    connection.answers.update(dict(zip(addresses[:3], [b"\x09\x24", b"\x00", b""], strict=True)))
    connection.answers.pop(addresses[3], None)
    meta = {}
    data = await coord.async_read_sections(
        "5555", [(a, 2 if a == addresses[0] else 1) for a in addresses],
        timeout=0.05, wireless_meta=meta,
    )
    assert data == [b"\x09\x24", b"\x00", None, None]
    assert set(meta) == set(addresses)
    assert [meta[a]["length"] for a in addresses] == [2, 1, 0, None]
    assert meta[addresses[1]] == {"module": None, "index": 0, "count": 1, "length": 1}
    assert [m.section_address for m in _sent(connection) if isinstance(m, SectionRead)] == [
        (1, 1), *addresses,
    ]
    assert not coord._section_waiters


async def test_zero_and_timeout_remain_distinct(coordinator):
    coord, connection = coordinator
    connection.answers[(804, 6, 3)] = b"\x00"
    connection.answers.pop((804, 6, 16), None)
    reads = [((804, 6, 3), 1), ((804, 6, 16), 1)]
    data = await coord.async_read_sections("5555", reads, timeout=0.05)
    assert data == [b"\x00", None]
    assert not coord._section_waiters


async def test_trace_tracks_consecutive_programming_sessions(coordinator):
    coord, connection = coordinator
    coord.recorder.start(coord)
    try:
        for _ in range(2):
            await coord.async_read_sections("5555", [((1, 6), 1)], timeout=0.2)
        coord.recorder.stop()
        rows = coord.recorder.export()["events"][1:]
        assert [row["event"] for row in rows] == [
            "programming_begin", "enter_sent", "read_body_returned", "exit_sent", "session_cleanup",
        ] * 2
        for row in rows:
            expected = {"event", "ms"}
            if row["event"] == "session_cleanup":
                expected.update({"captures_released", "waiters_pending"})
                assert row["captures_released"] and not row["waiters_pending"]
            assert set(row) == expected
        assert len(_sent(connection)) == 8
    finally:
        coord.recorder.clear()


@pytest.mark.parametrize("method", ["async_read_sections", "async_read_config"])
@pytest.mark.parametrize("when", ["queued", "gap", "retry"])
@pytest.mark.parametrize("change", ["armed", "arming", "closed", "replaced"])
async def test_recheck_before_programming_entry(coordinator, method, when, change):
    """Do not transfer a waiting programming request to a different connection."""
    coord, connection = coordinator
    replacement = MagicMock(is_open=True, send_message=AsyncMock())
    expected = "armed" if change in ("armed", "arming") else "not_connected"

    def change_state():
        if change == "armed":
            coord._touch_partition(2).is_armed = True
        elif change == "arming":
            coord._touch_partition(2).is_exit_delay = True
        elif change == "closed":
            connection.is_open = False
        else:
            coord._active_conn = replacement

    read = getattr(coord, method)
    if when == "queued":
        async with coord._bypass_lock:
            task = asyncio.create_task(read("5555", [], timeout=0.05))
            await asyncio.sleep(0)
            assert not task.done()
            change_state()
        with pytest.raises(RuntimeError, match=f"^{expected}$"):
            await task
    else:
        if when == "retry":
            _refuse_first_session(coord, connection)
        else:
            coord._last_config_exit = time.monotonic()

        async def change_during_wait(delay):
            if when == "gap" or delay == CONFIG_RETRY_PAUSE:
                change_state()

        with patch.object(asyncio, "sleep", change_during_wait), pytest.raises(
            RuntimeError, match=f"^{expected}$"
        ):
            await read("5555", [], timeout=0.05)

    assert [type(message) for message in _sent(connection)] == (
        [ConfigurationEnter, SectionRead, ConfigurationExit] if when == "retry" else []
    )
    replacement.send_message.assert_not_awaited()
    assert coord._response_capture is None and coord._section_capture is None
    assert not coord._bypass_lock.locked()


async def test_partial_read_cannot_save_old_options_under_new_zone_type(coordinator):
    coord, connection = coordinator
    coord.has_panel_config = True
    coord.zone_attributes_functional = {6: 11, 9: 1}
    coord.zone_attributes_physical = {6: 12, 9: 2}
    coord.zone_event_reporting = {6: 13, 9: 3}
    connection.answers[(1, 6)] = b"\x08"
    connection.answers[(2, 6)] = b"\x00"
    with patch.object(coord._store, "async_save", AsyncMock()) as save:
        await coord.async_read_sections("5555", [((1, 6), 1), ((2, 6), 2)], timeout=0.05)
    cached = save.await_args.args[0]
    assert cached.zone_attributes_functional == {"6": 0, "9": 1}
    assert cached.zone_attributes_physical == {"9": 2}
    assert cached.zone_event_reporting == {"9": 3}


@pytest.mark.parametrize("reply", [None, b"", b"\x00"])
async def test_same_type_targeted_read_saves_only_confirmed_options(coordinator, reply):
    coord, connection = coordinator
    coord.has_panel_config = True
    coord.zone_attributes_functional = {6: 11}
    coord.zone_attributes_physical = {6: 12}
    coord.zone_event_reporting = {6: 13, 9: 3}
    coord.panel_config_fetched_at = "2026-01-01T12:00:00+00:00"
    if reply is not None:
        connection.answers[(2, 6)] = reply
    with patch.object(coord._store, "async_save", AsyncMock()) as save:
        await coord.async_read_sections("5555", [((2, 6), 2), ((307, 6), 1)], timeout=0.01)
    save.assert_awaited_once()
    cached = save.await_args.args[0]
    assert cached.fetched_at == "2026-01-01T12:00:00+00:00"
    assert cached.zone_attributes_functional == ({"6": 0} if reply else {})
    assert cached.zone_attributes_physical == {}
    assert cached.zone_event_reporting == {"9": 3}


async def test_failed_programming_exit_preserves_previous_zone_settings(coordinator):
    coord, connection = coordinator
    coord.has_panel_config = True
    coord.zone_attributes_physical = {6: 12}
    connection.answers[(1, 6)] = b"\x08"
    connection.answers[(2, 6)] = b"\x00"
    send = connection.send_message.side_effect

    async def fail_exit(message):
        if isinstance(message, ConfigurationExit):
            raise ConnectionError("exit")
        await send(message)

    connection.send_message.side_effect = fail_exit
    with patch.object(coord, "_save_cache_now") as save, pytest.raises(ConnectionError):
        await coord.async_read_sections("5555", [((1, 6), 1), ((2, 6), 2)], timeout=0.05)
    assert coord.zone_definitions[6] == 3
    assert coord.zone_attributes_physical[6] == 12
    save.assert_not_awaited()
