"""Panel maintenance: the settings catalog."""

from __future__ import annotations

import pytest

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


def test_hidden_settings_point_at_real_settings_and_kinds():
    from custom_components.dsc_neo_itv2.maintenance_catalog import (
        DEVICE_KINDS,
        HIDDEN_SETTINGS,
    )

    keys = {s.key for s in CATALOG}
    for hidden in HIDDEN_SETTINGS:
        assert hidden.key in keys
        assert hidden.applies_to in DEVICE_KINDS
        assert hidden.reason and hidden.evidence and hidden.since


@pytest.mark.parametrize("options,hidden", [
    ([1, 2, 4], ["wl_event_counter"]),   # door contact (Reed Switch)
    ([1, 4], ["wl_zone_eol"]),           # motion sensor: no external input
    (None, []),                          # no answer
])
def test_hidden_keys_follow_the_device_kind(options, hidden):
    from custom_components.dsc_neo_itv2.maintenance_catalog import hidden_keys

    values = {"wl_device_options": {"value": options}}
    assert hidden_keys("wireless", values) == hidden
    assert hidden_keys("zones", values) == []


def test_every_setting_is_safe_for_every_item():
    """No setting, for any item its area can have, reaches a never-read section."""
    from custom_components.dsc_neo_itv2.maintenance_catalog import AREA_BY_KEY

    # Largest item number per item kind (HS2128 limits; sirens 16, keys 32).
    most = {"zones": 128, "partitions": 8, "keypads": 16, "pgm": 164, "receivers": 4,
            "single": 1, "users": 1000, "schedules": 4, "holidays": 4, "modules": 524}
    most_none = {"wireless_sirens": 16, "wireless_keys": 32}

    keys = [s.key for s in CATALOG]
    assert len(keys) == len(set(keys)), "setting keys must be unique"
    for setting in CATALOG:
        assert setting.area in AREA_BY_KEY, setting.key
        assert setting.kind in ("choice", "number", "bits", "ip", "hhmm", "text", "label", "hex",
                                "dates", "version"), setting.key
        meta = AREA_BY_KEY[setting.area]
        last = most_none[meta.key] if meta.items == "none" else most[meta.items]
        for item in range(1, last + 1):
            address = setting.section(item)
            assert not any(
                address[: len(f)] == f for f in FORBIDDEN_SECTIONS
            ), (setting.key, item, address)


@pytest.mark.parametrize("raw,text", [
    (bytes([0x09, 0x1E]), "09:30"),     # binary hour, minute
    (bytes([0x63, 0x63]), "not used (99:99)"),   # as read from [377][004]
    (bytes([0x17, 0x2D]), "23:45"),
    (bytes([0x09]), "no answer"),
])
def test_hhmm_kind(raw, text):
    setting = next(s for s in CATALOG if s.kind == "hhmm")
    assert setting.describe(setting.decode(raw)) == text


def test_pgm_attribute_names_follow_the_pgm_type():
    attrs = next(s for s in CATALOG if s.key == "pgm_attributes")
    value = attrs.decode(bytes([0x03, 0x00]))  # options 1 and 2
    assert value == [1, 2]
    assert attrs.describe_in(value, {"pgm_type": 121}) == "True Output, Timed Output"
    assert attrs.describe_in(value, {"pgm_type": 999}) == attrs.describe(value)


def test_not_read_settings_exist_and_are_left_out():
    from custom_components.dsc_neo_itv2.maintenance_catalog import (
        ALL_SETTINGS,
        NOT_READ_SETTINGS,
    )

    all_keys = {s.key for s in ALL_SETTINGS}
    catalog_keys = {s.key for s in CATALOG}
    for entry in NOT_READ_SETTINGS:
        assert entry.key in all_keys, entry.key
        assert entry.key not in catalog_keys
        assert entry.reason and entry.evidence and entry.since


def test_pgm_011_is_three_two_byte_values():
    by_key = {s.key: s for s in CATALOG}
    raw = bytes([0x00, 0x01, 0x00, 0x02, 0x00, 0x03])
    assert [by_key[k].decode(raw) for k in
            ("pgm_follow_zone", "pgm_prox_user", "pgm_schedule")] == [1, 2, 3]


def test_code_sections_are_all_never_read():
    from custom_components.dsc_neo_itv2.maintenance_catalog import CODE_SECTIONS

    assert len({c.key for c in CODE_SECTIONS}) == len(CODE_SECTIONS)
    for c in CODE_SECTIONS:
        assert any(c.address[: len(f)] == f for f in FORBIDDEN_SECTIONS), c.key
        assert c.kind in ("hex", "digits", "phone")


@pytest.mark.parametrize(("typed", "raw", "digits", "ok"), [
    ("2468", bytes([0x24, 0x68, 0xAA, 0xAA]), 4, True),
    ("2468", bytes([0x24, 0x68, 0x55, 0x55]), 4, True),    # any filler
    ("2468", bytes([0x24, 0x68, 0x13, 0x57]), 4, True),
    ("24681357", bytes([0x24, 0x68, 0x13, 0x57]), 8, True),
    ("246813", bytes([0x24, 0x68, 0x13, 0xAA]), 6, True),
    ("2469", bytes([0x24, 0x68, 0xAA, 0xAA]), 4, False),
    ("24681357", bytes([0x24, 0x68, 0x13, 0x57]), 4, False),  # too long
    ("2468", bytes([0x24, 0x68, 0x13, 0x57]), 8, False),      # too short
    ("24a8", bytes([0x24, 0xA8, 0xAA, 0xAA]), 4, False),
    ("2468", None, 4, False),
    ("2468", bytes([0x24, 0x68]), None, False),
    ("2468", bytes([0x24]), 4, False),
])
def test_access_code_matches(typed, raw, digits, ok):
    from custom_components.dsc_neo_itv2.maintenance_catalog import access_code_matches

    assert access_code_matches(typed, raw, digits) is ok


def test_user_settings_never_reach_the_panel_as_sections():
    from custom_components.dsc_neo_itv2.maintenance_catalog import settings_for

    users = settings_for("users")
    assert {s.key for s in users} == {
        "user_label", "user_code_type", "user_partitions", "user_attributes"}
    for setting in users:
        for user in (1, 95, 1000):
            address = setting.read(user)[0]
            assert address[0] < 0          # pseudo address, never a SectionRead


def test_phone_numbers_show_not_programmed():
    from custom_components.dsc_neo_itv2.maintenance_catalog import CODE_SECTIONS, code_text

    phone = next(c for c in CODE_SECTIONS if c.key == "phone_1")
    account = next(c for c in CODE_SECTIONS if c.key == "account_system")
    assert code_text(phone, bytes([0xDF] + [0xFF] * 15)) == "not programmed"
    assert code_text(phone, bytes([0x0D, 0xFF])) == "not programmed"
    assert code_text(phone, bytes([0x01, 0x23, 0x45, 0xFF])) == "012345"
    assert code_text(account, bytes([0x12, 0x34])) == "1234"


@pytest.mark.parametrize("section", [989, 990, 991, 993, 996, 998, 999])
def test_factory_reset_and_lockout_sections_are_forbidden(section):
    assert (section,) in FORBIDDEN_SECTIONS



def test_default_labels_section_is_forbidden():
    assert (0, 999) in FORBIDDEN_SECTIONS


@pytest.mark.parametrize(("raw", "text"), [
    ("004b00690074006300680065006e00200020", "Kitchen"),   # UTF-16BE (NeoHub)
    ("4b69746368656e2020202020202020", "Kitchen"),           # one byte per character
    ("", ""),
])
def test_labels_decode_utf16_or_plain(raw, text):
    from custom_components.dsc_neo_itv2.catalog_types import label_text

    assert label_text(bytes.fromhex(raw)) == text


def test_holiday_dates_skip_unused_entries():
    from custom_components.dsc_neo_itv2.catalog_types import holiday_dates

    assert holiday_dates(bytes.fromhex("122526" "000000" "ffffff" "010127")) == (
        "2026-12-25, 2027-01-01")


def test_hex_strings_keep_every_digit():
    from custom_components.dsc_neo_itv2.catalog_types import hex_digits

    assert hex_digits(bytes.fromhex("db70ef")) == "DB70EF"
