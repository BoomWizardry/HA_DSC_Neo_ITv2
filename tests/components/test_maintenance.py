"""Panel maintenance (E7 phase 1): read-only reads and the options form."""

from __future__ import annotations

import asyncio
import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator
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
    MaintenanceSnapshot,
    ProbeResult,
    function_key_label,
    function_key_options,
    zone_title,
    zone_type_label,
    zone_type_options,
)

# What the fake panel answers, by section address.
PANEL = {
    (1, 1): b"\x01", (1, 6): b"\x03", (1, 9): b"\x02",
    (861, 1): b"\x03", (861, 2): b"\x04", (861, 3): b"\x06",
    (861, 4): b"\x16", (861, 5): b"\x10",
    (5, 1): bytes([30, 45, 120, 10]),
}


# --------------------------------------------------------------------------
# Labels and options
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


def test_options_keep_an_unknown_current_value():
    assert {"value": "200", "label": "200 Unknown type"} in zone_type_options(200)
    assert {"value": "50", "label": "50 (not in the keypad sheet)"} in function_key_options(50)
    assert all(o["value"] != "200" for o in zone_type_options(5))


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

    snap = await coord.async_read_maintenance("5555", timeout=0.2)

    sent = _sent(connection)
    assert isinstance(sent[0], ConfigurationEnter)
    assert sent[0].programming_mode == int(ProgrammingMode.InstallersProgramming)
    assert sent[0].read_write == 0
    assert sent[0].access_code == "5555"
    assert isinstance(sent[-1], ConfigurationExit)
    assert not any(isinstance(m, SectionWrite) for m in sent)
    assert snap.zone_types == {1: 1, 6: 3, 9: 2}
    assert snap.function_keys == {1: 3, 2: 4, 3: 6, 4: 22, 5: 16}
    assert snap.time_values == {
        "entry_delay_1": 30, "entry_delay_2": 45, "exit_delay": 120, "settle_delay": 10,
    }
    assert snap.raw["[861][004]"] == "16"
    assert snap.raw["[005][001]"] == "1e"
    assert snap.raw["[005][001] x4"] == "1e 2d 78 0a"


async def test_a_panel_without_multi_item_reads_keeps_the_single_byte(coordinator):
    coord, connection = coordinator
    connection.count_supported = False

    snap = await coord.async_read_maintenance("5555", timeout=0.05)

    assert snap.time_values == {"entry_delay_1": 30}
    assert snap.raw["[005][001] x4"] == "no answer"


async def test_a_one_byte_answer_to_the_multi_item_read_is_ignored(coordinator):
    coord, connection = coordinator
    connection.answers[(5, 1)] = b"\x0f"

    snap = await coord.async_read_maintenance("5555", timeout=0.2)

    assert snap.time_values == {"entry_delay_1": 15}


async def test_only_enabled_zones_are_read(coordinator):
    coord, connection = coordinator

    await coord.async_read_maintenance("5555", timeout=0.2)

    zone_reads = [m.section_address for m in _sent(connection)
                  if isinstance(m, SectionRead) and m.section_address[0] == 1]
    assert zone_reads == [(1, 1), (1, 6), (1, 9)]


async def test_a_missing_answer_is_reported_per_section(coordinator):
    coord, connection = coordinator
    del connection.answers[(861, 3)]
    del connection.answers[(5, 1)]

    snap = await coord.async_read_maintenance("5555", timeout=0.05)

    assert snap.function_keys[3] is None
    assert snap.raw["[861][003]"] == "no answer"
    assert snap.times is None
    assert snap.time_values == {}


async def test_no_answer_to_the_first_read_stops_and_exits(coordinator):
    coord, connection = coordinator
    connection.answers.clear()

    with pytest.raises(RuntimeError, match="no_answer"):
        await coord.async_read_maintenance("0000", timeout=0.05)

    sent = _sent(connection)
    assert sum(isinstance(m, SectionRead) for m in sent) == 1
    assert isinstance(sent[-1], ConfigurationExit)


async def test_refused_while_armed(coordinator):
    coord, connection = coordinator
    coord._touch_partition(1).is_armed = True

    with pytest.raises(RuntimeError, match="armed"):
        await coord.async_read_maintenance("5555")

    connection.send_message.assert_not_awaited()


async def test_refused_while_not_connected(coordinator):
    coord, connection = coordinator
    connection.is_open = False

    with pytest.raises(RuntimeError, match="not_connected"):
        await coord.async_read_maintenance("5555")


async def test_a_keypad_change_refreshes_the_cached_zone_types(coordinator):
    coord, connection = coordinator
    coord.has_panel_config = True
    connection.answers[(1, 6)] = b"\x05"

    with patch.object(coord, "_save_cache_now", AsyncMock()) as save:
        await coord.async_read_maintenance("5555", timeout=0.2)

    assert coord.zone_definitions[6] == 5
    save.assert_awaited_once()


async def test_an_unchanged_panel_does_not_rewrite_the_cache(coordinator):
    coord, _connection = coordinator
    coord.has_panel_config = True

    with patch.object(coord, "_save_cache_now", AsyncMock()) as save:
        await coord.async_read_maintenance("5555", timeout=0.2)

    save.assert_not_awaited()


# --------------------------------------------------------------------------
# Options flow
# --------------------------------------------------------------------------


def _snapshot() -> MaintenanceSnapshot:
    return MaintenanceSnapshot(
        read_at=dt.datetime(2026, 12, 12, 11, 0, tzinfo=dt.UTC),
        zone_types={1: 1, 6: 3, 7: None},
        function_keys={1: 3, 2: 4, 3: None},
        times=bytes([30, 45, 120, 10]),
        raw={"[001][001]": "01", "[001][006]": "03", "[861][001]": "03"},
    )


@pytest.fixture
def panel(hass: HomeAssistant, mock_config_entry):
    coordinator = MagicMock()
    coordinator.zone_labels = {1: "Zone 1 Agter Deur", 6: "Bedroom PIR"}
    coordinator.async_read_maintenance = AsyncMock(return_value=_snapshot())
    with patch("custom_components.dsc_neo_itv2.async_setup_entry", return_value=True):
        mock_config_entry.add_to_hass(hass)
        mock_config_entry.runtime_data = coordinator
        yield coordinator


async def _open_view(hass, entry, code="5555"):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "maintenance"},
    )
    assert result["step_id"] == "maintenance"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"installer_code": code},
    )
    if result.get("step_id") != "maintenance_menu":
        return result  # an error stays on the code form
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "maintenance_view"},
    )


def _defaults(result) -> dict:
    return {str(k): k.default() for k in result["data_schema"].schema
            if callable(getattr(k, "default", None))}


async def test_the_menu_offers_settings_and_maintenance(hass, mock_config_entry, panel):
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)

    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["settings", "maintenance"]


async def test_the_view_shows_the_panel_values(hass, mock_config_entry, panel):
    result = await _open_view(hass, mock_config_entry)

    assert result["step_id"] == "maintenance_view"
    panel.async_read_maintenance.assert_awaited_once_with("5555")
    defaults = _defaults(result)
    assert defaults["zone_1"] == "1"
    assert defaults["zone_6"] == "3"
    assert defaults["label_6"] == "Bedroom PIR"
    assert defaults["fkey_1"] == "3"
    assert defaults["exit_delay"] == 120
    assert "zone_7" not in defaults and "fkey_3" not in defaults
    table = result["description_placeholders"]["table"]
    assert "| Zone 6 Bedroom PIR | 003 Instant | 03 |" in table
    assert "| Zone 1 Agter Deur | 001 Delay 1 | 01 |" in table
    assert "no answer" in table


async def test_review_lists_the_changes_and_save_writes_nothing(
    hass, mock_config_entry, panel
):
    result = await _open_view(hass, mock_config_entry)
    values = _defaults(result)
    # The frontend sends number fields as floats.
    values.update({"zone_6": "5", "fkey_1": "2", "exit_delay": 60.0, "action": "review"})
    values.update({"entry_delay_1": 30.0, "entry_delay_2": 45.0, "settle_delay": 10.0})

    result = await hass.config_entries.options.async_configure(result["flow_id"], values)

    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "maintenance_review"
    changes = result["description_placeholders"]["changes"]
    assert "Zone 6 type: 003 Instant → 005 Interior Stay/Away" in changes
    assert "Keypad 1 function key 1: 03 Stay Arm → 02 Instant Stay Arm" in changes
    assert "Exit delay: 120 s → 60 s" in changes
    assert result["description_placeholders"]["count"] == "3", changes

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "maintenance_save"},
    )
    assert result["step_id"] == "maintenance_save"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["step_id"] == "maintenance_review"
    # The coordinator offers no write at all in phase 1.
    assert [c[0] for c in panel.method_calls] == ["async_read_maintenance"]


async def test_back_keeps_the_edits(hass, mock_config_entry, panel):
    result = await _open_view(hass, mock_config_entry)
    values = {**_defaults(result), "zone_6": "5", "action": "review"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], values)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "maintenance_menu"},
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "maintenance_view"},
    )

    assert _defaults(result)["zone_6"] == "5"


async def test_read_again_reads_with_the_same_code(hass, mock_config_entry, panel):
    result = await _open_view(hass, mock_config_entry)
    values = {**_defaults(result), "zone_6": "5", "action": "read_again"}

    result = await hass.config_entries.options.async_configure(result["flow_id"], values)

    assert result["step_id"] == "maintenance_view"
    assert panel.async_read_maintenance.await_count == 2
    assert panel.async_read_maintenance.await_args.args == ("5555",)
    assert _defaults(result)["zone_6"] == "3"


async def test_close_writes_nothing(hass, mock_config_entry, panel):
    result = await _open_view(hass, mock_config_entry)
    values = {**_defaults(result), "action": "close"}

    result = await hass.config_entries.options.async_configure(result["flow_id"], values)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "maintenance_closed"


async def test_the_installer_code_is_never_stored(hass, mock_config_entry, panel):
    before = dict(mock_config_entry.data)

    result = await _open_view(hass, mock_config_entry, code="1234")
    await hass.config_entries.options.async_configure(
        result["flow_id"], {**_defaults(result), "action": "close"},
    )

    assert dict(mock_config_entry.data) == before


async def test_an_empty_code_falls_back_to_the_stored_one(hass, mock_config_entry, panel):
    hass.config_entries.async_update_entry(
        mock_config_entry, data={**mock_config_entry.data, "installer_code": "4321"},
    )
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "maintenance"},
    )

    result = await hass.config_entries.options.async_configure(result["flow_id"], {})

    assert result["step_id"] == "maintenance_menu"
    panel.async_read_maintenance.assert_awaited_once_with("4321")


async def test_no_code_at_all_is_an_error(hass, mock_config_entry, panel):
    hass.config_entries.async_update_entry(
        mock_config_entry, data={**mock_config_entry.data, "installer_code": ""},
    )
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "maintenance"},
    )

    result = await hass.config_entries.options.async_configure(result["flow_id"], {})

    assert result["errors"] == {"installer_code": "installer_code_needed"}
    panel.async_read_maintenance.assert_not_awaited()


@pytest.mark.parametrize("error", ["armed", "no_answer", "not_connected", "other"])
async def test_read_errors_are_shown(hass, mock_config_entry, panel, error):
    panel.async_read_maintenance.side_effect = RuntimeError(error)

    result = await _open_view(hass, mock_config_entry)

    assert result["step_id"] == "maintenance"
    assert result["errors"] == {"base": error if error != "other" else "no_answer"}


async def test_not_set_up_means_not_connected(hass, mock_config_entry, panel):
    mock_config_entry.runtime_data = None

    result = await _open_view(hass, mock_config_entry)

    assert result["errors"] == {"base": "not_connected"}


# --------------------------------------------------------------------------
# Probe (wireless and communicator, read-only)
# --------------------------------------------------------------------------


async def test_probe_reads_the_fixed_list_read_only(coordinator):
    coord, connection = coordinator
    connection.answers[(804, 6, 3)] = b"\x01"
    connection.answers[(851, 455)] = bytes([10, 0, 0, 5])

    probe = await coord.async_probe_sections("5555", timeout=0.05)

    sent = _sent(connection)
    assert sent[0].read_write == 0
    assert isinstance(sent[-1], ConfigurationExit)
    assert not any(isinstance(m, SectionWrite) for m in sent)
    reads = [m.section_address for m in sent if isinstance(m, SectionRead)]
    assert reads[0] == (1, 6)
    assert (851, 450) not in reads and (851, 451) not in reads
    rows = {key: raw for _label, key, raw in probe.rows}
    assert rows["[001][006]"] == "03"
    assert rows["[804][006][003]"] == "01"
    assert rows["[804][006][016]"] == "no answer"
    assert rows["[851][455]"] == "c0 a8 58 0b"


async def test_probe_records_answers_with_other_addresses_and_rejections(coordinator):
    coord, connection = coordinator
    original = connection.send_message.side_effect

    async def send_message(message):
        await original(message)
        if isinstance(message, SectionRead) and message.section_address == (804, 6, 3):
            loop = asyncio.get_running_loop()
            loop.call_soon(coord._handle_section_read_response, SectionReadResponse(
                section_address=(804, 6, 0), section_data=b"\x07",
            ))
            loop.call_soon(coord._on_message_for_test, CommandResponse(
                command_sequence=1, response_code=23,
            ))

    connection.send_message.side_effect = send_message
    coord._on_message_for_test = lambda msg: coord._response_capture.append(
        msg.response_code,
    )

    probe = await coord.async_probe_sections("5555", timeout=0.05)

    assert ("[804][006][000]", "07") in probe.unmatched
    assert probe.response_codes == [23]
    assert coord._section_capture is None and coord._response_capture is None


async def test_probe_refused_while_armed(coordinator):
    coord, connection = coordinator
    coord._touch_partition(1).is_armed = True

    with pytest.raises(RuntimeError, match="armed"):
        await coord.async_probe_sections("5555")

    connection.send_message.assert_not_awaited()


async def test_the_probe_step_shows_the_table(hass, mock_config_entry, panel):
    panel.async_probe_sections = AsyncMock(return_value=ProbeResult(
        read_at=dt.datetime(2026, 12, 12, 12, 0, tzinfo=dt.UTC),
        rows=[("Control", "[001][006]", "03"), ("Wireless", "[804][006][003]", "no answer")],
        unmatched=[("[804][006]", "07")], response_codes=[23],
    ))
    result = await _open_view(hass, mock_config_entry)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**_defaults(result), "action": "probe"},
    )

    assert result["step_id"] == "maintenance_probe"
    panel.async_probe_sections.assert_awaited_once_with("5555")
    placeholders = result["description_placeholders"]
    assert "| Wireless | [804][006][003] | no answer |" in placeholders["table"]
    assert placeholders["extra"] == "[804][006]: 07"
    assert placeholders["codes"] == "23"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["step_id"] == "maintenance_menu"


async def test_a_probe_error_closes_without_writing(hass, mock_config_entry, panel):
    panel.async_probe_sections = AsyncMock(side_effect=RuntimeError("no_answer"))
    result = await _open_view(hass, mock_config_entry)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**_defaults(result), "action": "probe"},
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "maintenance_no_answer"


async def test_read_sections_puts_a_control_read_first(coordinator):
    coord, connection = coordinator

    data = await coord.async_read_sections(
        "5555", [((804, 6, 3), 1), ((5, 1), 4)], timeout=0.05,
    )

    reads = [m.section_address for m in _sent(connection) if isinstance(m, SectionRead)]
    assert reads == [(1, 1), (804, 6, 3), (5, 1)]
    assert data == [None, bytes([30, 45, 120, 10])]
