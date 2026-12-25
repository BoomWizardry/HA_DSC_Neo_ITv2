"""E7 phase 1c: the DSC Panel sidebar page's websocket API (read-only)."""

from __future__ import annotations

import json
import re
from unittest.mock import AsyncMock, MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.dsc_neo_itv2 import panel as panel_mod
from custom_components.dsc_neo_itv2.dsc_itv2 import messages as msg
from custom_components.dsc_neo_itv2.maintenance_catalog import CATALOG, PAGE_AREAS

ANSWERS = {
    ((1, 1), 1): b"\x01", ((2, 1), 1): bytes([0xAD, 0x00]),
    ((1, 6), 1): b"\x03", ((2, 6), 1): bytes([0xAD, 0x00]),
    ((804, 6, 1), 1): bytes([0x09, 0x24]), ((804, 6, 3), 1): b"\x03",
    ((804, 6, 16), 1): b"\x01",
    # Zone 1: wireless door contact (options 1, 2 Reed Switch, 4).
    ((804, 1, 1), 1): b"\x0b", ((804, 1, 3), 1): b"\x00", ((804, 1, 16), 1): b"\x03",
    ((861, 1), 1): b"\x03", ((861, 2), 1): b"\x04", ((861, 3), 1): b"\x06",
    ((861, 4), 1): b"\x16", ((861, 5), 1): b"\x10",
    ((5, 1), 4): bytes([15, 20, 20, 10]),
    ((851, 452), 1): b"\x14", ((851, 453), 1): b"\x04",
    ((851, 455), 4): bytes([10, 0, 0, 5]), ((851, 456), 2): bytes([0x0C, 0x00]),
}

ANSWERS_BACKUP: dict = {}

# Users 1 (master), 2 and 3 programmed (PIN, PIN, tag); the rest empty.
_TYPES = {1: 1, 2: 1, 3: 2}
_ATTRS = {1: 0x01, 2: 0x00, 3: 0x04}
_LABELS = {1: "User 01", 2: "Alice", 3: "Home Assistant"}


def _users_range(req):
    start = getattr(req, "user_code_start", None) or req.access_code_start
    count = getattr(req, "user_code_count", None) or req.access_code_count
    return start, count


def _code_types(req):
    start, count = _users_range(req)
    return msg.UserCodeConfigurationReadResponse(
        user_code_start=start, user_code_count=count, data_width=1,
        code_types=bytes(_TYPES.get(u, 0) for u in range(start, start + count)))


def _attrs(req):
    start, count = _users_range(req)
    return msg.AccessCodeAttributeReadResponse(
        access_code_start=start, access_code_count=count, data_width=1,
        attributes=bytes(_ATTRS.get(u, 0) for u in range(start, start + count)))


def _parts(req):
    start, count = _users_range(req)
    return msg.AccessCodePartitionAssignmentReadResponse(
        access_code_start=start, access_code_count=count, data_width=1,
        partition_bitmask=bytes(1 if u in _TYPES else 0 for u in range(start, start + count)))


def _labels(req):
    inner = req.request
    return msg.NotificationLabelText(
        collection=0xD9, start=inner.start, end=inner.end,
        labels=tuple(_LABELS.get(u, f"User {u:02d}") + "      "
                     for u in range(inner.start, inner.end + 1)))


def _user_code(req):
    return msg.AccessCodeReadResponse(
        access_code_start=req.access_code_start, access_code_count=1,
        access_codes=(f"{req.access_code_start}{req.access_code_start}77",))


USER_REPLIES = {
    msg.UserCodeConfigurationReadRequest: _code_types,
    msg.AccessCodeAttributeReadRequest: _attrs,
    msg.AccessCodePartitionAssignmentReadRequest: _parts,
    msg.CommandRequestMessage: _labels,
    msg.AccessCodeReadRequest: _user_code,
}


class _Partition:
    is_armed = False
    is_exit_delay = False


@pytest.fixture
def panel(hass: HomeAssistant, mock_config_entry):
    coordinator = MagicMock()
    coordinator.connection_state = "connected"
    coordinator.partitions = {1: _Partition()}
    coordinator.zone_definitions = {1: 1, 6: 3, 20: 0}
    coordinator.zone_attributes_functional = {}
    coordinator.zone_labels = {1: "Zone 1 Agter Deur", 6: "Alice Slaapkamer 6"}
    coordinator.partition_enabled = {1: True, 2: False}

    async def read_sections(_code, reads, **_kwargs):
        return [ANSWERS.get(r) for r in reads]

    coordinator.async_read_sections = AsyncMock(side_effect=read_sections)
    coordinator.max_users = 95
    coordinator.panel_users = None
    coordinator.user_labels = {}

    async def read_config(_code, requests, **_kwargs):
        def answer(req):
            return USER_REPLIES.get(type(req), lambda _r: None)(req)

        if not callable(requests):
            return [answer(req) for req, _t in requests]
        replies: list = []
        sent.clear()
        while (step := requests(replies)) is not None:
            sent.append(step[0])
            replies.append(answer(step[0]))
        return replies

    sent: list = []
    coordinator.sent_config = sent

    coordinator.async_read_config = AsyncMock(side_effect=read_config)
    mock_config_entry.add_to_hass(hass)
    mock_config_entry.runtime_data = coordinator
    panel_mod.async_register_websocket(hass)
    return coordinator


def _has_code(text: str, code: str) -> bool:
    """The code as a value of its own: not a run of digits inside a timestamp
    (a read time such as 19:39:40.224681 contains 2468)."""
    import re

    return re.search(rf"(?<![0-9]){code}(?![0-9])", text) is not None


async def _call(client, msg_type, **data):
    await client.send_json_auto_id({"type": f"dsc_neo_itv2/panel/{msg_type}", **data})
    return await client.receive_json()


async def _session(client, code="4321"):
    msg = await _call(client, "start", code=code)
    assert msg["success"], msg
    return msg["result"]["session_id"]


def test_the_communicator_decodes_ip_and_port():
    by_key = {s.key: s for s in CATALOG}
    assert by_key["comm_server"].decode(bytes([10, 0, 0, 5, 0, 1])) == "10.0.0.5"
    assert by_key["comm_port"].decode(bytes([0x0C, 0x00])) == 3072
    assert by_key["comm_port"].decode(bytes([0x0C])) is None
    assert by_key["comm_options"].describe(by_key["comm_options"].decode(b"\x14")) == (
        "Option 3, Option 5"
    )


async def test_info_lists_areas_items_and_state(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)

    msg = await _call(client, "info")

    result = msg["result"]
    assert result["connection_state"] == "connected"
    assert result["armed"] is False
    assert result["has_stored_code"] is True
    assert [a["area"] for a in result["areas"]] == list(PAGE_AREAS)
    zones = result["areas"][0]
    assert zones["items"] == [
        {"item": 1, "title": "Zone 1 Agter Deur"},
        {"item": 6, "title": "Zone 6 Alice Slaapkamer 6"},
    ]
    zone_type = zones["settings"][0]
    assert zone_type["key"] == "zone_type"
    assert {"value": 5, "label": "005 Interior Stay/Away"} in zone_type["choices"]
    comm = result["areas"][-1]
    assert comm["locked"] is True
    assert all(s["locked"] for s in comm["settings"])
    assert result["areas"][3]["items"] == [{"item": 1, "title": "Partition 1"}]
    panel.async_read_sections.assert_not_called()


async def test_info_never_contains_a_code(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)

    msg = await _call(client, "info")

    assert "5555" not in str(msg)


async def test_start_checks_the_code_with_one_read(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)

    msg = await _call(client, "start", code="4321")

    assert msg["success"]
    assert "4321" not in str(msg)
    panel.async_read_sections.assert_awaited_once_with("4321", [])


async def test_start_falls_back_to_the_stored_code(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)

    await _session(client, code="")

    assert panel.async_read_sections.await_args.args[0] == "5555"


@pytest.mark.parametrize(("error", "code"), [
    ("armed", "armed"), ("not_connected", "not_connected"), ("no_answer", "no_answer"),
    ("something else", "no_answer"),
])
async def test_start_errors_are_mapped(hass, hass_ws_client, panel, error, code):
    panel.async_read_sections.side_effect = RuntimeError(error)
    client = await hass_ws_client(hass)

    msg = await _call(client, "start", code="4321")

    assert not msg["success"]
    assert msg["error"]["code"] == code


async def test_read_wireless_decodes_zone_6(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)
    session = await _session(client)

    msg = await _call(client, "read", session_id=session, area="wireless")

    items = msg["result"]["items"]
    assert items["6"]["wl_disarm_activity"] == {
        "value": 3, "text": "03 Yes - 5s Delay", "raw": "03",
    }
    assert items["6"]["wl_device_options"]["value"] == [1, 4]
    assert items["6"]["wl_device_options"]["raw"] == "09 24"
    # Zone 1 is a door contact (Reed Switch).
    assert items["1"]["wl_device_options"]["value"] == [1, 2, 4]


async def test_a_zone_without_wireless_answers_shows_no_answer(hass, hass_ws_client, panel):
    for address in ((804, 1, 1), (804, 1, 3), (804, 1, 16)):
        ANSWERS_BACKUP[address] = ANSWERS.pop((address, 1))
    try:
        client = await hass_ws_client(hass)
        session = await _session(client)
        items = (await _call(client, "read", session_id=session, area="wireless"))["result"]["items"]
    finally:
        for address, data in ANSWERS_BACKUP.items():
            ANSWERS[(address, 1)] = data
    assert items["1"]["wl_event_counter"] == {"value": None, "text": "no answer", "raw": None}


async def test_read_zones_times_keypads_and_communicator(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)
    session = await _session(client)

    zones = (await _call(client, "read", session_id=session, area="zones"))["result"]
    times = (await _call(client, "read", session_id=session, area="times"))["result"]
    keys = (await _call(client, "read", session_id=session, area="keypads"))["result"]
    comm = (await _call(client, "read", session_id=session, area="communicator"))["result"]

    assert zones["items"]["6"]["zone_attributes"]["value"] == [1, 3, 4, 6, 8]
    assert {k: v["value"] for k, v in times["items"]["1"].items()} == {
        "entry_delay_1": 15, "entry_delay_2": 20, "exit_delay": 20, "settle_delay": 10,
    }
    # The four delays come from one block read.
    assert ((5, 1), 4) in panel.async_read_sections.await_args_list[2].args[1]
    assert keys["items"]["1"]["fkey_4"]["text"] == "22 [*][7][2] Command Output 2"
    assert comm["items"]["1"]["comm_server"]["value"] == "10.0.0.5"
    assert comm["items"]["1"]["comm_port"]["value"] == 3072


async def test_read_only_known_items(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)
    session = await _session(client)

    msg = await _call(client, "read", session_id=session, area="zones", items=[6, 20, 99])

    assert list(msg["result"]["items"]) == ["6"]


async def test_reads_never_touch_code_sections(hass, hass_ws_client, panel, monkeypatch):
    def bad_reads(_area, _item):
        return [((851, 450), 1), ((6, 1), 1), ((1, 6), 1)]

    monkeypatch.setattr(panel_mod, "reads_for", bad_reads)
    client = await hass_ws_client(hass)
    session = await _session(client)

    await _call(client, "read", session_id=session, area="zones", items=[6])

    assert panel.async_read_sections.await_args.args[1] == [((1, 6), 1)]


async def test_read_needs_a_session(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)

    msg = await _call(client, "read", session_id="nope", area="zones")

    assert msg["error"]["code"] == "no_session"
    panel.async_read_sections.assert_not_called()


async def test_end_closes_the_session(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)
    session = await _session(client)

    assert (await _call(client, "end", session_id=session))["success"]
    msg = await _call(client, "read", session_id=session, area="zones")

    assert msg["error"]["code"] == "no_session"


async def test_closing_the_connection_ends_the_session(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)
    session = await _session(client)
    await client.close()
    await hass.async_block_till_done()

    assert session not in hass.data[panel_mod._DATA_SESSIONS]


async def test_an_armed_read_is_refused(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)
    session = await _session(client)
    panel.async_read_sections.side_effect = RuntimeError("armed")

    msg = await _call(client, "read", session_id=session, area="times")

    assert msg["error"]["code"] == "armed"


async def test_non_admins_are_refused(hass, hass_ws_client, panel, hass_read_only_access_token):
    client = await hass_ws_client(hass, hass_read_only_access_token)

    msg = await _call(client, "info")

    assert msg["error"]["code"] == "unauthorized"


async def test_there_is_no_write_command():
    commands = [c for c in vars(panel_mod) if c.startswith("ws_")]
    assert sorted(commands) == [
        "ws_end", "ws_info", "ws_probe", "ws_read", "ws_read_users", "ws_reveal_codes",
        "ws_snapshot", "ws_snapshot_delete", "ws_snapshot_get", "ws_snapshot_unlock",
        "ws_snapshots", "ws_start", "ws_status", "ws_status_details", "ws_trace",
    ]


async def test_the_panel_is_skipped_without_the_frontend(hass):
    await panel_mod.async_register_panel(hass)

    assert not hass.data.get(panel_mod._DATA_PANEL)


# --------------------------------------------------------------------------
# Snapshots
# --------------------------------------------------------------------------


@pytest.fixture
def snap_dir(tmp_path, monkeypatch, mock_config_entry):
    folder = tmp_path / "dsc_neo_itv2" / "snapshots"
    monkeypatch.setattr(panel_mod, "_snapshot_dir", lambda _hass: folder)
    return folder / mock_config_entry.entry_id


async def test_snapshot_saves_every_area_without_codes(hass, hass_ws_client, panel, snap_dir):
    client = await hass_ws_client(hass)
    session = await _session(client, code="4321")
    await _call(client, "read", session_id=session, area="zones")
    reads_before = panel.async_read_sections.await_count

    msg = await _call(client, "snapshot", session_id=session)

    assert msg["success"], msg
    name = msg["result"]["name"]
    assert re.match(r"snapshot-\d{8}-\d{6}\.json$", name)
    # Zones came from the session; every other area with items was read now
    # (wireless sirens and keys have none: no panel session for them).
    # sirens, keys: none; users and auto-arm/late to open: master code
    assert panel.async_read_sections.await_count == reads_before + len(PAGE_AREAS) - 5
    content = json.loads((snap_dir / name).read_text(encoding="utf-8"))
    assert content["format"] == "dsc_neo_itv2.snapshot/1"
    assert list(content["areas"]) == [  # master-code areas only when read with it
        a for a in PAGE_AREAS if a not in ("users", "user_schedules")]
    zone6 = content["areas"]["zones"]["items"]["6"]
    assert zone6["title"] == "Zone 6 Alice Slaapkamer 6"
    assert zone6["settings"]["zone_attributes"]["value"] == [1, 3, 4, 6, 8]
    assert zone6["settings"]["zone_type"]["source"] == "RM [001]"
    wl6 = content["areas"]["wireless"]["items"]["6"]["settings"]
    assert wl6["wl_disarm_activity"]["text"] == "03 Yes - 5s Delay"
    comm = content["areas"]["communicator"]["items"]["1"]["settings"]
    assert comm["comm_port"]["value"] == 3072
    text = (snap_dir / name).read_text(encoding="utf-8")
    assert not _has_code(text, "4321") and not _has_code(text, "5555")
    assert msg["result"]["snapshots"] == [
        {"name": name, "size": len(text.encode()), "secure": False}]


async def test_snapshot_needs_a_session(hass, hass_ws_client, panel, snap_dir):
    client = await hass_ws_client(hass)

    msg = await _call(client, "snapshot", session_id="nope")

    assert msg["error"]["code"] == "no_session"
    assert not snap_dir.exists()


async def test_snapshot_refused_while_armed_when_a_read_is_needed(
    hass, hass_ws_client, panel, snap_dir,
):
    client = await hass_ws_client(hass)
    session = await _session(client)
    panel.async_read_sections.side_effect = RuntimeError("armed")

    msg = await _call(client, "snapshot", session_id=session)

    assert msg["error"]["code"] == "armed"
    assert not snap_dir.exists()


async def test_snapshot_list_and_download(hass, hass_ws_client, panel, snap_dir):
    snap_dir.mkdir(parents=True)
    (snap_dir / "snapshot-20261212-150000.json").write_text("{}", encoding="utf-8")
    (snap_dir / "snapshot-20261212-160000.json").write_text('{"a": 1}', encoding="utf-8")
    (snap_dir / "notes.txt").write_text("x", encoding="utf-8")
    client = await hass_ws_client(hass)

    listing = (await _call(client, "snapshots"))["result"]
    got = await _call(client, "snapshot_get", name="snapshot-20261212-160000.json")

    assert [f["name"] for f in listing["snapshots"]] == [
        "snapshot-20261212-160000.json", "snapshot-20261212-150000.json",
    ]
    assert listing["folder"] == f"dsc_neo_itv2/snapshots/{snap_dir.name}"
    assert got["result"]["content"] == '{"a": 1}'


@pytest.mark.parametrize("name", [
    "../secrets.yaml", "notes.txt", "snapshot-20261212-170000.json", "snapshot-x.json",
])
async def test_download_only_existing_snapshot_names(
    hass, hass_ws_client, panel, snap_dir, name,
):
    snap_dir.mkdir(parents=True)
    (snap_dir / "notes.txt").write_text("x", encoding="utf-8")
    client = await hass_ws_client(hass)

    msg = await _call(client, "snapshot_get", name=name)

    assert msg["error"]["code"] == "bad_name"


async def test_snapshot_rereads_areas_older_than_five_minutes(
    hass, hass_ws_client, panel, snap_dir,
):
    client = await hass_ws_client(hass)
    session = await _session(client)
    for area in PAGE_AREAS:
        await _call(client, "read", session_id=session, area=area)
    stored = hass.data[panel_mod._DATA_SESSIONS][session]["reads"]
    stored["times"]["read_at"] = "2026-12-12T10:00:00+00:00"  # long ago
    reads_before = panel.async_read_sections.await_count

    msg = await _call(client, "snapshot", session_id=session)

    assert msg["success"], msg
    # Only the stale area was read again; the fresh ones came from the session.
    assert panel.async_read_sections.await_count == reads_before + 1
    assert panel.async_read_sections.await_args.args[1] == [((5, 1), 4)]


# --------------------------------------------------------------------------
# Wireless settings
# --------------------------------------------------------------------------


async def test_wireless_options_do_not_filter_other_replies(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)
    session = await _session(client)

    res = (await _call(client, "read", session_id=session, area="wireless"))["result"]

    assert res["hidden"] == {}
    assert res["items"]["1"]["wl_event_counter"]["value"] == 3
    assert res["items"]["6"]["wl_event_counter"]["value"] == 1
    assert "wl_zone_eol" in res["items"]["6"]


async def test_snapshot_preserves_wireless_replies(hass, hass_ws_client, panel, snap_dir):
    client = await hass_ws_client(hass)
    session = await _session(client)

    name = (await _call(client, "snapshot", session_id=session))["result"]["name"]

    content = json.loads((snap_dir / name).read_text(encoding="utf-8"))
    door = content["areas"]["wireless"]["items"]["1"]
    assert "hidden" not in door
    assert door["settings"]["wl_event_counter"]["raw"] == "03"
    assert "wl_zone_eol" in content["areas"]["wireless"]["items"]["6"]["settings"]


async def test_info_lists_every_area_with_icon_and_items(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)

    info = (await _call(client, "info"))["result"]

    by_area = {a["area"]: a for a in info["areas"]}
    assert list(by_area) == list(PAGE_AREAS)
    assert all(a["icon"].startswith("mdi:") for a in info["areas"])
    assert [i["title"] for i in by_area["pgm"]["items"]] == ["PGM 1", "PGM 2", "PGM 3", "PGM 4"]
    assert len(by_area["receivers"]["items"]) == 4
    assert by_area["wireless_keys"]["items"] == []          # nothing enrolled: no tab
    assert by_area["times"]["merged_into"] == "partitions"
    assert by_area["event_reporting"]["locked"] and by_area["event_reporting"]["lock_note"]


async def test_pgm_attributes_get_names_for_the_pgm_type(hass, hass_ws_client, panel):
    ANSWERS[((9, 1), 1)] = bytes([121])            # PGM 1: command output 1
    ANSWERS[((10, 1), 1)] = bytes([0x03, 0x00])    # options 1, 2
    try:
        client = await hass_ws_client(hass)
        session = await _session(client)
        res = (await _call(client, "read", session_id=session, area="pgm"))["result"]
    finally:
        del ANSWERS[((9, 1), 1)], ANSWERS[((10, 1), 1)]
    attrs = res["items"]["1"]["pgm_attributes"]
    assert attrs["text"] == "True Output, Timed Output"
    assert attrs["names"] == {"1": "True Output", "2": "Timed Output", "3": "Code Required"}


# --- Codes tab: never-read sections, shown on demand ------------------------

CODE_ANSWERS = {
    ((6, 1), 1): bytes([0x12, 0x34, 0x56, 0x78]),
    ((301, 1), 1): bytes([0x01, 0x23, 0xFF, 0xFF]),
    ((6, 2), 1): bytes([0x24, 0x68, 0x55, 0x55]),   # master code 2468 + filler
    ((41,), 1): b"\x00",                             # 4-digit access codes
}


@pytest.fixture
def code_panel(panel):
    async def read_sections(_code, reads, **_kwargs):
        return [CODE_ANSWERS.get(r, ANSWERS.get(r)) for r in reads]

    panel.async_read_sections.side_effect = read_sections
    return panel


async def test_reveal_needs_the_code_typed_again(hass, hass_ws_client, code_panel):
    client = await hass_ws_client(hass)
    session = await _session(client)
    before = code_panel.async_read_sections.await_count

    msg = await _call(client, "reveal_codes", session_id=session, code="  ", master_code="2468")

    assert msg["error"]["code"] == "installer_code_needed"
    assert code_panel.async_read_sections.await_count == before


async def test_reveal_reads_the_code_sections_with_the_typed_code(
    hass, hass_ws_client, code_panel,
):
    client = await hass_ws_client(hass)
    session = await _session(client, code="4321")

    msg = await _call(client, "reveal_codes", session_id=session, code="9999", master_code="2468")

    assert msg["success"], msg
    args = code_panel.async_read_sections.await_args.args
    assert args[0] == "9999"
    assert [r[0] for r in args[1]] == [
        *(c.address for c in panel_mod.CODE_SECTIONS), (41,)]
    assert len(msg["result"]["codes"]) == len(panel_mod.CODE_SECTIONS)
    codes = {c["key"]: c["value"] for c in msg["result"]["codes"]}
    assert codes["installer_code"] == "12345678"
    assert codes["phone_1"] == "0123"          # F padding cut
    assert codes["maintenance_code"] is None   # no answer


async def test_a_wrong_code_reveals_nothing(hass, hass_ws_client, code_panel):
    client = await hass_ws_client(hass)
    session = await _session(client)
    code_panel.async_read_sections.side_effect = RuntimeError("no_answer")

    msg = await _call(client, "reveal_codes", session_id=session, code="0000", master_code="2468")

    assert msg["error"]["code"] == "no_answer"


async def test_reveal_needs_a_session(hass, hass_ws_client, code_panel):
    client = await hass_ws_client(hass)

    msg = await _call(client, "reveal_codes", session_id="nope", code="1234", master_code="2468")

    assert msg["error"]["code"] == "no_session"
    code_panel.async_read_sections.assert_not_called()


@pytest.mark.parametrize("logger", [
    "custom_components.dsc_neo_itv2", "homeassistant.components.websocket_api",
])
async def test_reveal_refused_while_debug_logging(hass, hass_ws_client, code_panel, logger):
    import logging

    client = await hass_ws_client(hass)
    session = await _session(client)
    before = code_panel.async_read_sections.await_count
    log = logging.getLogger(logger)
    old = log.level
    log.setLevel(logging.DEBUG)
    try:
        msg = await _call(client, "reveal_codes", session_id=session, code="1234",
                          master_code="2468")
    finally:
        log.setLevel(old)

    assert msg["error"]["code"] == "debug_logging"
    assert code_panel.async_read_sections.await_count == before


async def test_revealed_codes_stay_out_of_session_and_snapshot(
    hass, hass_ws_client, code_panel, snap_dir,
):
    client = await hass_ws_client(hass)
    session = await _session(client)
    assert (await _call(client, "reveal_codes", session_id=session, code="9999", master_code="2468"))["success"]

    stored = json.dumps(hass.data[panel_mod._DATA_SESSIONS][session], default=str)
    assert not _has_code(stored, "12345678") and not _has_code(stored, "9999")
    msg = await _call(client, "snapshot", session_id=session)
    assert msg["success"], msg
    content = next(snap_dir.iterdir()).read_text("utf-8")
    assert not _has_code(content, "12345678") and not _has_code(content, "0123")


async def test_reveal_needs_the_master_code(hass, hass_ws_client, code_panel):
    client = await hass_ws_client(hass)
    session = await _session(client)
    before = code_panel.async_read_sections.await_count

    msg = await _call(client, "reveal_codes", session_id=session, code="9999", master_code="")

    assert msg["error"]["code"] == "master_code_needed"
    assert code_panel.async_read_sections.await_count == before


async def test_a_wrong_master_code_shows_nothing_and_locks_after_three(
    hass, hass_ws_client, code_panel,
):
    client = await hass_ws_client(hass)
    session = await _session(client)

    for attempt in (1, 2, 3):
        msg = await _call(client, "reveal_codes", session_id=session, code="9999",
                          master_code="1357")
        assert "result" not in msg or msg["result"] is None
        assert msg["error"]["code"] == ("reveal_locked" if attempt == 3
                                        else "wrong_master_code")
    before = code_panel.async_read_sections.await_count
    msg = await _call(client, "reveal_codes", session_id=session, code="9999",
                      master_code="2468")

    assert msg["error"]["code"] == "reveal_locked"
    assert code_panel.async_read_sections.await_count == before
    # A new session starts unlocked.
    session2 = await _session(client)
    msg = await _call(client, "reveal_codes", session_id=session2, code="9999",
                      master_code="2468")
    assert msg["success"], msg


async def test_a_master_code_without_answer_shows_nothing(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)
    session = await _session(client)

    msg = await _call(client, "reveal_codes", session_id=session, code="9999",
                      master_code="2468")

    assert msg["error"]["code"] == "master_code_unreadable"
    assert hass.data[panel_mod._DATA_SESSIONS][session].get("reveal_failures", 0) == 0



# --- Users ([*][5]) -----------------------------------------------------------

async def test_users_lists_programmed_users_with_names_and_roles(
    hass, hass_ws_client, panel,
):
    client = await hass_ws_client(hass)
    session = await _session(client)

    res = (await _call(client, "read_users", session_id=session, master_code="2468"))["result"]

    assert [i["item"] for i in res["item_list"]] == [1, 2, 3]
    assert [i["title"] for i in res["item_list"]] == [
        "User 1 (master code)", "User 2 Alice", "User 3 Home Assistant"]
    assert res["items"]["1"]["user_attributes"]["text"] == "Supervisor"
    assert res["items"]["3"]["user_code_type"]["text"] == "Proximity tag"
    assert res["items"]["3"]["user_attributes"]["text"] == "Can bypass zones"
    assert res["items"]["2"]["user_partitions"]["text"] == "Partition 1"
    assert res["items"]["2"]["user_label"]["text"] == "Alice"
    assert panel.panel_users == [1, 2, 3]
    # No access code is read for the Users tab; the scan stopped after
    # user 3 and 11 empty users (code types for users 1-16, two batches).
    sent = panel.sent_config
    assert msg.AccessCodeReadRequest not in [type(r) for r in sent]
    types = [r for r in sent if isinstance(r, msg.UserCodeConfigurationReadRequest)]
    assert [(r.user_code_start, r.user_code_count) for r in types] == [(1, 8), (9, 8)]
    attrs = [r for r in sent if isinstance(r, msg.AccessCodeAttributeReadRequest)]
    assert [(r.access_code_start, r.access_code_count) for r in attrs] == [(1, 3)]
    info = (await _call(client, "info"))["result"]
    users = next(a for a in info["areas"] if a["area"] == "users")
    assert [i["item"] for i in users["items"]] == [1, 2, 3]


async def test_users_refused_by_the_panel_shows_an_error(
    hass, hass_ws_client, panel, monkeypatch,
):
    monkeypatch.delitem(USER_REPLIES, msg.UserCodeConfigurationReadRequest)
    client = await hass_ws_client(hass)
    session = await _session(client)

    res = await _call(client, "read_users", session_id=session, master_code="2468")

    assert res["error"]["code"] == "users_refused"
    assert panel.panel_users is None


async def test_users_need_the_master_code(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)
    session = await _session(client)
    info = (await _call(client, "info"))["result"]
    users = next(a for a in info["areas"] if a["area"] == "users")
    assert users["items"] == []          # nothing listed before a Users read

    assert (await _call(client, "read", session_id=session, area="users"))[
        "error"]["code"] == "master_code_for_users"
    assert (await _call(client, "read_users", session_id=session, master_code=" "))[
        "error"]["code"] == "master_code_for_users"
    panel.async_read_config.assert_not_called()


async def test_users_are_read_in_the_user_menu_with_the_master_code(
    hass, hass_ws_client, panel,
):
    from custom_components.dsc_neo_itv2.dsc_itv2.enums import ProgrammingMode

    client = await hass_ws_client(hass)
    session = await _session(client, code="4321")

    await _call(client, "read_users", session_id=session, master_code="2468")

    call = panel.async_read_config.await_args
    assert call.args[0] == "2468"
    assert call.kwargs["mode"] == ProgrammingMode.AccessCodeProgramming
    stored = json.dumps(hass.data[panel_mod._DATA_SESSIONS][session], default=str)
    assert not _has_code(stored, "2468")


async def test_a_snapshot_never_reads_users_itself(hass, hass_ws_client, panel, snap_dir):
    client = await hass_ws_client(hass)
    session = await _session(client)

    msg_ = await _call(client, "snapshot", session_id=session)

    assert msg_["success"], msg_
    panel.async_read_config.assert_not_called()
    content = json.loads(next(snap_dir.iterdir()).read_text("utf-8"))
    assert "users" not in content["areas"]


async def test_a_programmed_user_after_a_gap_restarts_the_count(
    hass, hass_ws_client, panel, monkeypatch,
):
    monkeypatch.setitem(_TYPES, 12, 1)    # 8 empty users (4-11), then user 12
    monkeypatch.setitem(_TYPES, 30, 1)    # beyond 11 empty after 12: not found
    client = await hass_ws_client(hass)
    session = await _session(client)

    res = (await _call(client, "read_users", session_id=session, master_code="2468"))["result"]

    assert [i["item"] for i in res["item_list"]] == [1, 2, 3, 12]


async def test_codes_tab_adds_user_codes_after_both_codes(hass, hass_ws_client, code_panel):
    client = await hass_ws_client(hass)
    session = await _session(client)
    await _call(client, "read_users", session_id=session, master_code="2468")

    msg_ = await _call(client, "reveal_codes", session_id=session, code="9999",
                       master_code="2468")

    assert msg_["success"], msg_
    codes = {c["key"]: c["value"] for c in msg_["result"]["codes"]}
    assert codes["user_code_2"] == "2277"
    from custom_components.dsc_neo_itv2.dsc_itv2.enums import ProgrammingMode

    last = code_panel.async_read_config.await_args
    assert last.args[0] == "2468"     # user codes: master code, user menu mode
    assert last.kwargs["mode"] == ProgrammingMode.AccessCodeProgramming
    assert msg_["result"]["users_known"] is True
    stored = json.dumps(hass.data[panel_mod._DATA_SESSIONS][session], default=str)
    assert "2277" not in stored


async def test_a_wrong_master_code_reads_no_user_codes(hass, hass_ws_client, code_panel):
    client = await hass_ws_client(hass)
    session = await _session(client)
    await _call(client, "read_users", session_id=session, master_code="2468")

    await _call(client, "reveal_codes", session_id=session, code="9999", master_code="1357")

    for call in code_panel.async_read_config.await_args_list:
        requests = call.args[1]
        if not callable(requests):
            assert all(type(r) is not msg.AccessCodeReadRequest for r, _t in requests)
    assert msg.AccessCodeReadRequest not in [type(r) for r in code_panel.sent_config]


# --- Secure snapshots and deleting ---------------------------------------------

@pytest.fixture
def fast_scrypt(monkeypatch):
    from custom_components.dsc_neo_itv2 import secure_box

    monkeypatch.setattr(secure_box, "SCRYPT_N", 2**10)


async def test_a_secure_snapshot_holds_only_encrypted_codes(
    hass, hass_ws_client, code_panel, snap_dir, fast_scrypt,
):
    client = await hass_ws_client(hass)
    session = await _session(client)

    res = await _call(client, "snapshot", session_id=session, secure=True, code="9999",
                      master_code="2468")

    assert res["success"], res
    text = next(snap_dir.iterdir()).read_text("utf-8")
    content = json.loads(text)
    assert content["secure"]["cipher"] == "AES-256-GCM"
    assert "users" in content["areas"]                 # read fresh with the master code
    for value in ("12345678", "2277", "9999", "2468", "0123"):
        assert not _has_code(text, value)
    assert [s["secure"] for s in res["result"]["snapshots"]] == [True]

    opened = await _call(client, "snapshot_unlock", session_id=session,
                         name=res["result"]["name"], code="9999",
                         master_code="2468")
    assert opened["success"], opened
    codes = {c["key"]: c["value"] for c in opened["result"]["codes"]}
    assert codes["installer_code"] == "12345678"
    assert codes["user_code_2"] == "2277"


async def test_a_secure_snapshot_with_a_wrong_master_code_is_not_saved(
    hass, hass_ws_client, code_panel, snap_dir, fast_scrypt,
):
    client = await hass_ws_client(hass)
    session = await _session(client)

    res = await _call(client, "snapshot", session_id=session, secure=True, code="9999",
                      master_code="1357")

    assert res["error"]["code"] == "wrong_master_code"
    assert not snap_dir.exists() or not list(snap_dir.iterdir())


async def test_a_secure_snapshot_needs_both_codes(
    hass, hass_ws_client, code_panel, snap_dir, fast_scrypt,
):
    client = await hass_ws_client(hass)
    session = await _session(client)

    res = await _call(client, "snapshot", session_id=session, secure=True, code="9999")

    assert res["error"]["code"] == "master_code_needed"


async def test_opening_with_wrong_codes_counts_towards_the_lock(
    hass, hass_ws_client, code_panel, snap_dir, fast_scrypt,
):
    client = await hass_ws_client(hass)
    session = await _session(client)
    name = (await _call(client, "snapshot", session_id=session, secure=True, code="9999",
                        master_code="2468"))["result"]["name"]

    for attempt in (1, 2, 3):
        res = await _call(client, "snapshot_unlock", session_id=session, name=name,
                          code="9999", master_code="0000")
        assert res["error"]["code"] == ("reveal_locked" if attempt == 3
                                        else "wrong_master_code")
    res = await _call(client, "snapshot_unlock", session_id=session, name=name,
                      code="9999", master_code="2468")
    assert res["error"]["code"] == "reveal_locked"


async def test_a_plain_snapshot_has_nothing_to_open(hass, hass_ws_client, panel, snap_dir):
    client = await hass_ws_client(hass)
    session = await _session(client)
    res = await _call(client, "snapshot", session_id=session)
    assert res["result"]["snapshots"][0]["secure"] is False

    opened = await _call(client, "snapshot_unlock", session_id=session,
                         name=res["result"]["name"], code="9999", master_code="2468")

    assert opened["error"]["code"] == "not_secure"


async def test_deleting_a_snapshot(hass, hass_ws_client, panel, snap_dir):
    client = await hass_ws_client(hass)
    session = await _session(client)
    name = (await _call(client, "snapshot", session_id=session))["result"]["name"]

    res = await _call(client, "snapshot_delete", name=name)

    assert res["success"] and res["result"]["snapshots"] == []
    assert not (snap_dir / name).exists()
    for bad in (name, "../configuration.yaml", "snapshot-x.json"):
        assert (await _call(client, "snapshot_delete", name=bad))["error"]["code"] == "bad_name"


async def test_a_secure_snapshot_does_not_read_fresh_areas_again(
    hass, hass_ws_client, code_panel, snap_dir, fast_scrypt, monkeypatch,
):
    client = await hass_ws_client(hass)
    session = await _session(client)
    for area in PAGE_AREAS:
        if area != "users":
            await _call(client, "read", session_id=session, area=area)
    before = code_panel.async_read_sections.await_count
    real_read_codes = panel_mod._read_codes

    async def slow_read_codes(*args, **kwargs):
        # The codes take long: the clock moves past the freshness window.
        result = await real_read_codes(*args, **kwargs)
        later = panel_mod._dt.datetime.now(panel_mod._dt.UTC) + panel_mod._dt.timedelta(
            minutes=6)
        monkeypatch.setattr(panel_mod._dt, "datetime", _FrozenDatetime(later))
        return result

    monkeypatch.setattr(panel_mod, "_read_codes", slow_read_codes)

    res = await _call(client, "snapshot", session_id=session, secure=True, code="9999",
                      master_code="2468")

    assert res["success"], res
    # Only the codes session itself: no area was read again.
    assert code_panel.async_read_sections.await_count == before + 1


_REAL_DATETIME = panel_mod._dt.datetime


class _FrozenDatetime:
    """datetime stand-in whose now() is fixed (fromisoformat still works)."""

    def __init__(self, now):
        self._now = now

    def now(self, tz=None):
        return self._now

    def fromisoformat(self, text):
        return _REAL_DATETIME.fromisoformat(text)

    def __getattr__(self, name):
        return getattr(_REAL_DATETIME, name)



async def test_the_page_commands_are_off_when_the_option_is_off(
    hass, hass_ws_client, panel, mock_config_entry,
):
    from custom_components.dsc_neo_itv2.const import CONF_ENABLE_PANEL

    hass.config_entries.async_update_entry(
        mock_config_entry, data={**mock_config_entry.data, CONF_ENABLE_PANEL: False})
    client = await hass_ws_client(hass)

    assert (await _call(client, "info"))["error"]["code"] == "not_found"
    assert (await _call(client, "start", code="4321"))["error"]["code"] == "not_found"
    panel.async_read_sections.assert_not_called()



async def test_a_full_read_of_a_few_minutes_is_not_read_again(
    hass, hass_ws_client, panel, snap_dir,
):
    client = await hass_ws_client(hass)
    session = await _session(client)
    for area in PAGE_AREAS:
        await _call(client, "read", session_id=session, area=area)
    stored = hass.data[panel_mod._DATA_SESSIONS][session]["reads"]
    three_min_ago = (panel_mod._dt.datetime.now(panel_mod._dt.UTC)
                     - panel_mod._dt.timedelta(minutes=3)).isoformat()
    stored["zones"]["read_at"] = three_min_ago     # first area of a 2.5-minute read
    reads_before = panel.async_read_sections.await_count

    msg = await _call(client, "snapshot", session_id=session)

    assert msg["success"], msg
    assert panel.async_read_sections.await_count == reads_before


async def test_status_shows_what_the_integration_receives(hass, hass_ws_client, panel):
    from types import SimpleNamespace

    panel.panel_datetime = panel_mod._dt.datetime(2026, 12, 12, 20, 0)
    panel.partitions = {1: SimpleNamespace(
        label="Home", is_armed=False, arming_mode=0, is_ready=True, is_in_alarm=False,
        is_alarm_in_memory=True, is_trouble=True, is_door_chime_enabled=True,
        is_bypassed=False, last_user_id=2)}
    panel.zones = {3: SimpleNamespace(is_alarm=True, is_tamper=False, is_trouble=False,
                                      is_low_battery=True)}
    panel.trouble = SimpleNamespace(groups={2: 0x01, 4: 0})
    client = await hass_ws_client(hass)

    res = (await _call(client, "status"))["result"]

    assert res["panel_time"] == "2026-12-12T20:00:00"
    assert res["partitions"][0] | {} == {
        "partition": 1, "label": "Home", "armed": False, "arming_mode": 0, "ready": True,
        "alarm": False, "alarm_memory": True, "trouble": True, "door_chime": True,
        "bypassed": False, "last_user": 2}
    assert res["zones_in_alarm"] == [3]
    assert res["zones_trouble"] == [3]
    assert res["trouble_groups"] == [{"group": 2, "name": "Battery Trouble", "bits": 1}]


async def test_probe_saves_rows_and_sends_only_allowed_requests(
    hass, hass_ws_client, panel, tmp_path, monkeypatch,
):
    from custom_components.dsc_neo_itv2 import probe

    monkeypatch.setattr(hass.config, "config_dir", str(tmp_path))
    seen: list = []

    async def fake_probe(code, master, steps):
        seen.extend(steps)
        assert all(probe.is_allowed(s.request) for s in steps)
        return [1 if i % 2 else None for i, _s in enumerate(steps)]

    panel.async_probe = AsyncMock(side_effect=fake_probe)
    client = await hass_ws_client(hass)
    session = await _session(client)

    res = await _call(client, "probe", session_id=session, code="9999", master_code="2468")

    assert res["success"], res
    rows = res["result"]["rows"]
    assert len(rows) == len(seen) == len(probe.probe_steps())
    assert {r["result"] for r in rows} == {"no answer", "refused (code 1)"}
    saved = tmp_path / "dsc_neo_itv2" / "probes" / res["result"]["name"]
    assert json.loads(saved.read_text())["rows"] == rows


async def test_probe_needs_both_codes(hass, hass_ws_client, panel):
    client = await hass_ws_client(hass)
    session = await _session(client)
    res = await _call(client, "probe", session_id=session, code="9999", master_code=" ")
    assert res["error"]["code"] == "master_code_needed"



SCHEDULE_REPLY = bytes([1, 1]) + bytes([7, 30]) + bytes([0x63, 0x63]) * 6


async def test_auto_arm_and_late_to_open_read_with_the_master_code(hass, hass_ws_client, panel):
    from custom_components.dsc_neo_itv2.dsc_itv2 import messages as m
    from custom_components.dsc_neo_itv2.dsc_itv2.enums import ProgrammingMode

    async def read_config(code, requests, **kwargs):
        assert code == "2468"
        assert kwargs["mode"] == ProgrammingMode.UserFunctionProgramming
        out = []
        for req, reply in requests:
            if isinstance(req, m.ConfigurationReadLateToOpen):
                out.append(reply(raw_body=b"\x00"))
            elif isinstance(req, m.ConfigurationReadAutoArmTime):
                assert req.raw_body == b"\x01\x01"     # partition 1, count 1
                out.append(reply(raw_body=SCHEDULE_REPLY))
            else:
                out.append(16)                         # late-to-open times refused
        return out

    panel.async_read_config = AsyncMock(side_effect=read_config)
    client = await hass_ws_client(hass)
    session = await _session(client)

    res = await _call(client, "read_users", session_id=session, master_code="2468",
                      area="user_schedules")

    assert res["success"], res
    values = res["result"]["items"]["1"]
    assert values["auto_arm_1"]["text"] == "07:30"          # Sunday
    assert values["auto_arm_2"]["text"] == "not used (99:99)"
    assert values["late_open_enabled"]["text"] == "none"
    assert values["late_open_1"]["value"] is None            # refused: no answer


async def test_a_refused_user_functions_menu_says_so(hass, hass_ws_client, panel):
    panel.async_read_config = AsyncMock(side_effect=lambda _c, reqs, **_k: [16] * len(reqs))
    client = await hass_ws_client(hass)
    session = await _session(client)
    res = await _call(client, "read_users", session_id=session, master_code="2468",
                      area="user_schedules")
    assert res["error"]["code"] == "user_functions_refused"


async def test_a_wrong_master_code_is_named_as_such(hass, hass_ws_client, panel):
    """Code 17 (InvalidAccessCode) on entering the menu: say the code was wrong."""
    async def read_config(_code, reqs, **_k):
        panel._last_session_codes = [17, 16]
        return [16] * len(reqs)

    panel.async_read_config = AsyncMock(side_effect=read_config)
    client = await hass_ws_client(hass)
    session = await _session(client)
    res = await _call(client, "read_users", session_id=session, master_code="2468",
                      area="user_schedules")
    assert res["error"]["code"] == "master_code_rejected"


async def test_status_details_ask_for_chime_and_alarm_memory(hass, hass_ws_client, panel):
    from custom_components.dsc_neo_itv2 import probe
    from custom_components.dsc_neo_itv2.dsc_itv2 import messages as m

    async def status_requests(requests):
        assert all(probe.is_allowed(r) for r, _t in requests)
        return [m.ModuleStatusDoorChimeStatus(raw_body=b"\x00"),
                m.ModuleStatusAlarmMemoryInformation(raw_body=b"\x01\x01" + b"\x04" + bytes(16))]

    panel.async_status_requests = AsyncMock(side_effect=status_requests)
    client = await hass_ws_client(hass)

    res = (await _call(client, "status_details"))["result"]

    assert res["door_chime_on"] is False
    assert res["alarm_memory"] == [{"partition": 1, "raw": "01 01 04" + " 00" * 16,
                                    "zones": [3], "refused": None}]


async def test_a_second_snapshot_while_one_runs_is_refused(hass, hass_ws_client, panel,
                                                          snap_dir):
    client = await hass_ws_client(hass)
    session = await _session(client)
    hass.data[panel_mod._DATA_SESSIONS][session]["snapshot_busy"] = True
    res = await _call(client, "snapshot", session_id=session)
    assert res["error"]["code"] == "snapshot_busy"


async def test_a_long_page_run_is_not_read_again(hass, hass_ws_client, panel, snap_dir):
    """Reads after the page's `since` are fresh, however long its run took."""
    client = await hass_ws_client(hass)
    session = await _session(client)
    since = panel_mod._dt.datetime.now(panel_mod._dt.UTC) - panel_mod._dt.timedelta(minutes=9)
    for area in PAGE_AREAS:
        await _call(client, "read", session_id=session, area=area)
    stored = hass.data[panel_mod._DATA_SESSIONS][session]["reads"]
    stored["zones"]["read_at"] = (since + panel_mod._dt.timedelta(minutes=1)).isoformat()
    before = panel.async_read_sections.await_count

    res = await _call(client, "snapshot", session_id=session, since=since.isoformat())

    assert res["success"], res
    assert panel.async_read_sections.await_count == before


@pytest.mark.parametrize("since", [None, "nonsense", "2026-01-01T00:00:00+00:00",
                                   "2099-01-01T00:00:00+00:00", "2026-12-12T10:00:00"])
def test_an_untrusted_since_falls_back_to_five_minutes(since):
    now = panel_mod._dt.datetime(2026, 12, 12, 20, 0, tzinfo=panel_mod._dt.UTC)
    msg = {"since": since} if since else {}
    assert panel_mod._fresh_since(msg, now) == now - panel_mod.SNAPSHOT_MAX_AGE


async def test_wireless_metadata_only_in_live_result(panel):
    meta = {"module": 5, "index": 4, "count": 1, "length": 2}

    async def read_sections(_code, reads, *, wireless_meta):
        wireless_meta[(804, 6, 1)] = meta
        return [ANSWERS.get(r) for r in reads]

    panel.async_read_sections.side_effect = read_sections
    session = {"code": "5555"}
    result = await panel_mod._read_area(panel, session, "wireless", None)
    assert result["items"]["6"]["wl_device_options"]["response"] == meta
    assert "response" not in result["items"]["1"]["wl_device_options"]
    saved = session["reads"]["wireless"]["items"]["6"]["wl_device_options"]
    assert "response" not in saved
    assert saved["raw"] == "09 24"


@pytest.mark.parametrize("area", ["zones", "wireless", "wireless_system"])
async def test_sidebar_reads_do_not_request_identity_or_export_traces(hass, hass_ws_client, panel, area):
    client = await hass_ws_client(hass)
    session = await _session(client)
    reply = await _call(client, "read", session_id=session, area=area)
    assert reply["success"]
    assert "trace" not in reply["result"]
    reads = panel.async_read_sections.await_args.args[1]
    assert all(address[:2] != (804, 0) for address, _ in reads)


async def test_cached_wireless_profiles_limit_reads_and_options(panel):
    panel.wireless_prefixes = {1: "104", 6: "140"}
    zones = panel_mod._items(panel, "zones")
    assert [z["device"]["family"] for z in zones] == ["Magnetic contact", "Camera PIR"]
    result = await panel_mod._read_area(panel, {"code": "4321"}, "wireless", None)
    assert panel.async_read_sections.await_args.args[1] == [
        ((804, 1, 1), 1), ((804, 6, 1), 1), ((804, 6, 3), 1), ((804, 6, 16), 1),
        ((804, 6, 4), 1), ((804, 6, 5), 1), ((804, 6, 11), 1),
    ]
    assert set(result["items"]["1"]) == {"wl_device_options"}
    assert result["items"]["1"]["wl_device_options"]["value"] == [4]
    assert result["items"]["6"]["wl_device_options"]["value"] == [1, 4]


async def test_empty_and_unmapped_slots_skip_wireless_settings(panel):
    panel.wireless_prefixes = {1: "000", 6: "987"}
    result = await panel_mod._read_area(panel, {"code": "4321"}, "wireless", None)
    assert result["items"] == {"1": {}, "6": {}}
    panel.async_read_sections.assert_not_awaited()


async def test_contact_and_panic_settings_are_distinct(panel):
    panel.wireless_prefixes = {1: "101", 6: "320"}
    result = await panel_mod._read_area(panel, {"code": "4321"}, "wireless", None)
    assert set(result["items"]["1"]) == {"wl_device_options", "wl_zone_eol"}
    assert result["items"]["6"]["wl_device_options"]["value"] == [4]
    assert panel_mod._items(panel, "zones")[1]["device"]["family"] == "Panic button"


@pytest.mark.parametrize("other_prefix", ["101", "123", "320"])
async def test_only_camera_profile_reads_camera_fields(panel, other_prefix):
    panel.wireless_prefixes = {1: other_prefix, 6: "140"}
    session = {"code": "4321"}
    result = await panel_mod._read_area(panel, session, "wireless", None)
    reads = panel.async_read_sections.await_args.args[1]
    camera = [(a, count) for a, count in reads if a[1] and a[2] in (4, 5, 11)]
    expected = [((804, 6, sub), 1) for sub in (4, 5, 11)]
    assert camera == expected
    assert set(result["items"]["6"]) == {
        "wl_device_options", "wl_disarm_activity", "wl_event_counter",
        "wl_image_brightness", "wl_image_contrast", "wl_camera_toggles",
    }
    assert session["reads"]["wireless"]["items"] == result["items"]


@pytest.mark.parametrize(("payload", "expected"), [
    (b"\x03\x00", [1, 2]), (b"\x0c\x01", [3, 4, 9]), (b"\x03", None), (None, None),
])
async def test_camera_flags_and_incomplete_replies(panel, monkeypatch, payload, expected):
    panel.wireless_prefixes = {6: "140"}
    monkeypatch.setitem(ANSWERS, ((804, 6, 11), 1), payload)
    result = await panel_mod._read_area(panel, {"code": "4321"}, "wireless", None)
    assert result["items"]["6"]["wl_camera_toggles"]["value"] == expected
    assert "wl_camera_toggles" not in result["items"]["1"]
    assert ((804, 1, 11), 1) not in panel.async_read_sections.await_args.args[1]


@pytest.fixture
def bypass_target(hass, panel, mock_config_entry, monkeypatch):
    from custom_components.dsc_neo_itv2 import bypass_card

    monkeypatch.setattr(bypass_card, "_debug_logging_on", lambda: False)
    panel.zone_partition_assignment = {1: [6]}
    panel.async_bypass_zone = AsyncMock()
    entity = er.async_get(hass).async_get_or_create(
        "binary_sensor", "dsc_neo_itv2", f"{mock_config_entry.entry_id}_zone_6",
        config_entry=mock_config_entry, suggested_object_id="renamed_zone",
    )
    return {
        "type": "dsc_neo_itv2/zone_bypass", "entity_id": entity.entity_id,
        "partition": 1, "bypass": True,
    }


async def test_card_preflight_and_request(hass, hass_ws_client, panel, bypass_target):
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(dict(bypass_target))
    assert (await client.receive_json())["result"] == {"zone": 6}
    panel.async_bypass_zone.assert_not_awaited()
    await client.send_json_auto_id({**bypass_target, "code": "0123"})
    reply = await client.receive_json()
    assert reply["result"] == {"bypassed": True}
    assert "0123" not in json.dumps(reply)
    panel.async_bypass_zone.assert_awaited_once_with(1, 6, True, user_code="0123")


@pytest.mark.parametrize("override", [
    {"partition": 2}, {"code": ""}, {"entity_id": "binary_sensor.other"},
])
async def test_card_refuses_invalid_request(hass, hass_ws_client, panel, bypass_target, override):
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({**bypass_target, "code": "0123", **override})
    assert not (await client.receive_json())["success"]
    panel.async_bypass_zone.assert_not_awaited()


async def test_card_requires_admin(
    hass, hass_ws_client, panel, bypass_target, hass_read_only_access_token,
):
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id(dict(bypass_target))
    assert (await client.receive_json())["error"]["code"] == "unauthorized"
    panel.async_bypass_zone.assert_not_awaited()


async def test_card_debug_logging_blocks_prompt(
    hass, hass_ws_client, panel, bypass_target, monkeypatch,
):
    from custom_components.dsc_neo_itv2 import bypass_card

    monkeypatch.setattr(bypass_card, "_debug_logging_on", lambda: True)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(dict(bypass_target))
    assert (await client.receive_json())["error"]["code"] == "debug_logging"
    panel.async_bypass_zone.assert_not_awaited()


@pytest.fixture
def second_panel(hass, panel, mock_config_entry):
    """Same labels and zone numbers, independent listener and runtime."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    other = MockConfigEntry(
        domain=mock_config_entry.domain, title=mock_config_entry.title,
        unique_id="987654321098", data={**mock_config_entry.data, "port": 3073},
    )
    other.add_to_hass(hass)
    coord = MagicMock()
    coord.connection_state = "connected"
    coord.partitions = {1: _Partition()}
    coord.zone_definitions = dict(panel.zone_definitions)
    coord.zone_attributes_functional = {}
    coord.zone_labels = dict(panel.zone_labels)
    coord.partition_enabled = dict(panel.partition_enabled)
    coord.async_read_sections = AsyncMock(return_value=[])
    other.runtime_data = coord
    return other


async def test_multiple_panels_require_explicit_selection(hass, hass_ws_client, panel, second_panel):
    client = await hass_ws_client(hass)
    choices = (await _call(client, "info"))["result"]
    assert set(choices) == {"panels"}
    assert len({p["entry_id"] for p in choices["panels"]}) == 2
    assert {p["title"] for p in choices["panels"]} == {second_panel.title}
    selected = await _call(client, "info", entry_id=second_panel.entry_id)
    assert selected["result"]["entry_id"] == second_panel.entry_id
    for target in ({}, {"entry_id": ""}, {"entry_id": "missing"}):
        assert not (await _call(client, "start", code="4321", **target))["success"]
        assert not (await _call(client, "status", **target))["success"]
    panel.async_read_sections.assert_not_awaited()
    second_panel.runtime_data.async_read_sections.assert_not_awaited()


async def test_unloaded_session_never_falls_back(hass, hass_ws_client, panel, second_panel):
    client = await hass_ws_client(hass)
    coord = second_panel.runtime_data
    result = await _call(client, "start", entry_id=second_panel.entry_id, code="4321")
    session = result["result"]["session_id"]
    coord.async_read_sections.assert_awaited_once_with("4321", [])
    second_panel.runtime_data = None
    read = await _call(client, "read", session_id=session, area="zones")
    assert not read["success"]
    assert not (await _call(client, "info", entry_id=second_panel.entry_id))["success"]
    panel.async_read_sections.assert_not_awaited()


async def test_snapshots_scoped_to_entry(
    hass, hass_ws_client, panel, mock_config_entry, second_panel, snap_dir,
):
    client = await hass_ws_client(hass)
    name = "snapshot-20261212-150000.json"
    first = mock_config_entry.entry_id
    second = second_panel.entry_id
    for folder, text in ((snap_dir, "1"), (snap_dir.parent / second, "2")):
        folder.mkdir(parents=True)
        (folder / name).write_text(text, encoding="utf-8")
    (snap_dir.parent / name).write_text("legacy", encoding="utf-8")
    for entry_id, expected in ((first, "1"), (second, "2")):
        got = await _call(client, "snapshot_get", name=name, entry_id=entry_id)
        assert got["result"]["content"] == expected
    assert not (await _call(client, "snapshot_delete", name=name))["success"]
    deleted = await _call(client, "snapshot_delete", entry_id=second, name=name)
    assert deleted["result"]["snapshots"] == []
    assert (snap_dir / name).is_file()
    assert (snap_dir.parent / name).is_file()


async def test_bypass_card_resolves_own_panel_with_duplicate_zone(
    hass, hass_ws_client, panel, second_panel, bypass_target,
):
    client = await hass_ws_client(hass)
    other = second_panel.runtime_data
    other.zone_partition_assignment = {1: [6]}
    other.async_bypass_zone = AsyncMock()
    entity = er.async_get(hass).async_get_or_create(
        "binary_sensor", "dsc_neo_itv2", f"{second_panel.entry_id}_zone_6",
        config_entry=second_panel, suggested_object_id="renamed_zone",
    )
    assert entity.entity_id != bypass_target["entity_id"]
    await client.send_json_auto_id({**bypass_target, "entity_id": entity.entity_id, "code": "0123"})
    assert (await client.receive_json())["success"]
    other.async_bypass_zone.assert_awaited_once_with(1, 6, True, user_code="0123")
    panel.async_bypass_zone.assert_not_awaited()


async def test_card_rechecks_bypass_attribute(hass, hass_ws_client, panel, bypass_target):
    client = await hass_ws_client(hass)
    panel.zone_attributes_functional[6] = 8
    await client.send_json_auto_id(dict(bypass_target))
    assert (await client.receive_json())["success"]
    panel.zone_attributes_functional[6] = 0
    for extra in ({}, {"code": "0123"}):
        await client.send_json_auto_id({**bypass_target, **extra})
        assert (await client.receive_json())["error"]["code"] == "invalid_zone"
    panel.async_bypass_zone.assert_not_awaited()
