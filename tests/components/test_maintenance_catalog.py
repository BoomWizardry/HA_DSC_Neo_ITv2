"""Panel maintenance phase 1b: the catalog and the keypad-like menu."""

from __future__ import annotations

import datetime as dt
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.dsc_neo_itv2.maintenance import MaintenanceSnapshot
from custom_components.dsc_neo_itv2.maintenance_catalog import (
    AREAS,
    CATALOG,
    FORBIDDEN_SECTIONS,
    reads_for,
    settings_for,
)


def _setting(key):
    return next(s for s in CATALOG if s.key == key)


# --------------------------------------------------------------------------
# Catalog
# --------------------------------------------------------------------------


def test_every_area_has_settings_and_keys_are_unique():
    assert all(settings_for(area) for area in AREAS)
    keys = [s.key for s in CATALOG]
    assert len(keys) == len(set(keys))


@pytest.mark.parametrize("item", [1, 6, 8, 64, 128])
def test_no_setting_ever_addresses_a_code_section(item):
    for setting in CATALOG:
        address = setting.section(item)
        for forbidden in FORBIDDEN_SECTIONS:
            assert address[: len(forbidden)] != forbidden, (setting.key, address)


def test_zone_type_decodes_and_describes():
    zone_type = _setting("zone_type")
    assert zone_type.section(6) == (1, 6)
    assert zone_type.decode(b"\x05") == 5
    assert zone_type.describe(5) == "005 Interior Stay/Away"
    assert zone_type.describe(200) == "200 (unknown)"


def test_disarm_activity_matches_the_probe():
    activity = _setting("wl_disarm_activity")
    assert activity.section(6) == (804, 6, 3)
    assert activity.describe(activity.decode(b"\x03")) == "03 Yes - 5s Delay"


def test_event_counter_shows_the_name_only():
    counter = _setting("wl_event_counter")
    assert counter.describe(1) == "001 High sensitivity (one motion event)"


def test_zone_6_attributes_match_the_keypad():
    # Keypad [002][006] on 2026-12-12: 1, 3, 4, 6, 8 = Y, 9-16 = N; raw ad 00.
    attributes = _setting("zone_attributes")
    assert attributes.verified
    assert attributes.decode(bytes([0xAD, 0x00])) == [1, 3, 4, 6, 8]
    assert attributes.describe([1, 3, 4, 6, 8]) == (
        "Bell Audible, Chime Function, Bypass Enabled, Swinger Shutdown, "
        "Burglary Verification"
    )


def test_wireless_options_decode_only_the_first_byte():
    options = _setting("wl_device_options")
    assert options.decode(bytes([0x09, 0x24])) == [1, 4]


def test_bits_are_lsb_first_one_byte_per_eight_options():
    attributes = _setting("zone_attributes")
    # byte 0 = options 1-8 (0x0d = 1, 3, 4), byte 1 = options 9-16 (0x02 = 10)
    assert attributes.decode(bytes([0x0D, 0x02])) == [1, 3, 4, 10]
    assert attributes.describe([1, 3, 4, 10]) == (
        "Bell Audible, Chime Function, Bypass Enabled, Single EOL"
    )
    assert attributes.decode(bytes([0x01])) == [1]
    assert attributes.describe([]) == "none"


def test_times_are_one_block_read():
    times = settings_for("times")
    assert {s.read(1) for s in times} == {((5, 1), 4)}
    assert reads_for("times", 1) == [((5, 1), 4)]
    block = bytes([15, 20, 20, 10])
    assert [s.decode(block) for s in times] == [15, 20, 20, 10]
    assert _setting("exit_delay").describe(20) == "20 s"


def test_keypad_function_keys_follow_the_keypad_number():
    key4 = _setting("fkey_4")
    assert key4.section(1) == (861, 4)
    assert key4.section(2) == (862, 4)
    assert key4.describe(key4.decode(b"\x16")) == "22 [*][7][2] Command Output 2"


def test_missing_data_decodes_to_none():
    assert _setting("zone_type").decode(None) is None
    assert _setting("settle_delay").decode(bytes([15])) is None
    assert _setting("zone_type").describe(None) == "no answer"


# --------------------------------------------------------------------------
# Options flow: menu -> area -> item
# --------------------------------------------------------------------------

ANSWERS = {
    ((1, 6), 1): b"\x03", ((2, 6), 1): bytes([0x0D, 0x00]),
    ((804, 6, 1), 1): bytes([0x09, 0x00]), ((804, 6, 3), 1): b"\x03",
    ((804, 6, 16), 1): b"\x01",
    ((1, 1), 1): b"\x01", ((2, 1), 1): bytes([0x0F, 0x00]),
    ((861, 1), 1): b"\x03", ((861, 2), 1): b"\x04", ((861, 3), 1): b"\x06",
    ((861, 4), 1): b"\x16", ((861, 5), 1): b"\x10",
    ((5, 1), 4): bytes([15, 20, 20, 10]),
}


@pytest.fixture
def panel(hass: HomeAssistant, mock_config_entry):
    coordinator = MagicMock()
    coordinator.zone_labels = {1: "Zone 1 Agter Deur", 6: "Alice Slaapkamer 6"}
    coordinator.partition_enabled = {1: True, 2: False}
    coordinator.async_read_maintenance = AsyncMock(return_value=MaintenanceSnapshot(
        read_at=dt.datetime(2026, 12, 12, 11, 0, tzinfo=dt.UTC),
        zone_types={1: 1, 6: 3, 20: 0},
        function_keys={1: 3}, times=bytes([15, 20, 20, 10]),
    ))

    async def read_sections(_code, reads, **_kwargs):
        return [ANSWERS.get(r) for r in reads]

    coordinator.async_read_sections = AsyncMock(side_effect=read_sections)
    with patch("custom_components.dsc_neo_itv2.async_setup_entry", return_value=True):
        mock_config_entry.add_to_hass(hass)
        mock_config_entry.runtime_data = coordinator
        yield coordinator


async def _menu(hass, entry):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "maintenance"},
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"installer_code": "5555"},
    )
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "maintenance_menu"
    return result


async def _go(hass, result, step):
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": step},
    )


def _defaults(result) -> dict:
    return {str(k): k.default() for k in result["data_schema"].schema
            if callable(getattr(k, "default", None))}


async def test_the_menu_lists_the_areas(hass, mock_config_entry, panel):
    result = await _menu(hass, mock_config_entry)

    assert result["menu_options"] == [
        "maintenance_view", "maint_zones", "maint_wireless", "maint_keypads",
        "maint_times", "maintenance_probe", "maintenance_review", "maintenance_close",
    ]


async def test_zones_offer_only_enabled_zones(hass, mock_config_entry, panel):
    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_zones")

    assert result["step_id"] == "maint_pick"
    options = result["data_schema"].schema["item"].config["options"]
    assert options == [
        {"value": "1", "label": "Zone 1 Agter Deur"},
        {"value": "6", "label": "Zone 6 Alice Slaapkamer 6"},
    ]


async def test_a_wireless_zone_shows_its_pir_options(hass, mock_config_entry, panel):
    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_wireless")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"item": "6"},
    )

    assert result["step_id"] == "maint_item"
    reads = panel.async_read_sections.await_args.args[1]
    assert reads == [((804, 6, 1), 1), ((804, 6, 3), 1), ((804, 6, 16), 1)]
    defaults = _defaults(result)
    assert defaults["wl_disarm_activity"] == "3"
    assert defaults["wl_event_counter"] == "1"
    assert defaults["wl_device_options"] == ["1", "4"]
    placeholders = result["description_placeholders"]
    assert placeholders["title"] == "Zone 6 Alice Slaapkamer 6"
    assert "| Active while disarmed | 03 Yes - 5s Delay | [804][006][003] | 03 |" in (
        placeholders["table"]
    )
    assert placeholders["note"] == ""


async def test_a_wired_zone_has_no_wireless_options(hass, mock_config_entry, panel):
    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_wireless")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"item": "1"},
    )

    assert set(_defaults(result)) == {"action"}
    assert "did not answer" in result["description_placeholders"]["note"]


async def test_single_item_areas_open_directly(hass, mock_config_entry, panel):
    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_times")

    assert result["step_id"] == "maint_item"
    assert result["description_placeholders"]["title"] == "Partition 1"
    assert _defaults(result)["exit_delay"] == 20
    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_keypads")
    assert result["description_placeholders"]["title"] == "Keypad 1"
    assert _defaults(result)["fkey_4"] == "22"


async def test_item_edits_appear_in_the_review(hass, mock_config_entry, panel):
    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_wireless")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"item": "6"},
    )
    values = {**_defaults(result), "wl_disarm_activity": "2",
              "wl_device_options": ["4"], "action": "review"}

    result = await hass.config_entries.options.async_configure(result["flow_id"], values)

    assert result["step_id"] == "maintenance_review"
    changes = result["description_placeholders"]["changes"]
    assert (
        "Zone 6 Alice Slaapkamer 6, Active while disarmed: 03 Yes - 5s Delay → "
        "02 Yes - No Delay" in changes
    )
    assert "Device options (1-8; byte 2 shown raw) ⚠️: Alarm LED, Supervision → Supervision" in (
        changes
    )
    assert result["description_placeholders"]["count"] == "2"


async def test_number_edits_compare_as_integers(hass, mock_config_entry, panel):
    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_times")
    values = {**_defaults(result), "entry_delay_1": 15.0, "exit_delay": 30.0,
              "action": "review"}

    result = await hass.config_entries.options.async_configure(result["flow_id"], values)

    assert result["description_placeholders"]["changes"] == (
        "* Partition 1, Exit delay: 20 s → 30 s"
    )


async def test_read_again_rereads_and_discards_the_item_edits(
    hass, mock_config_entry, panel
):
    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_times")
    values = {**_defaults(result), "exit_delay": 30.0, "action": "read_again"}

    result = await hass.config_entries.options.async_configure(result["flow_id"], values)

    assert result["step_id"] == "maint_item"
    assert panel.async_read_sections.await_count == 2
    assert _defaults(result)["exit_delay"] == 20


async def test_going_back_keeps_the_read_and_the_edits(hass, mock_config_entry, panel):
    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_times")
    values = {**_defaults(result), "exit_delay": 30.0, "action": "menu"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], values)
    assert result["step_id"] == "maintenance_menu"

    result = await _go(hass, result, "maint_times")

    assert panel.async_read_sections.await_count == 1
    assert _defaults(result)["exit_delay"] == 30.0


async def test_another_returns_to_the_pick_list(hass, mock_config_entry, panel):
    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_zones")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"item": "6"},
    )
    values = {**_defaults(result), "action": "another"}

    result = await hass.config_entries.options.async_configure(result["flow_id"], values)

    assert result["step_id"] == "maint_pick"
    assert _defaults(result)["item"] == "6"


async def test_a_read_error_closes_without_writing(hass, mock_config_entry, panel):
    panel.async_read_sections.side_effect = RuntimeError("armed")

    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_times")

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "maintenance_armed"


async def test_close_from_an_item_writes_nothing(hass, mock_config_entry, panel):
    result = await _go(hass, await _menu(hass, mock_config_entry), "maint_times")

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**_defaults(result), "action": "close"},
    )

    assert result["reason"] == "maintenance_closed"
    called = {c[0] for c in panel.method_calls}
    assert called <= {"async_read_maintenance", "async_read_sections"}
