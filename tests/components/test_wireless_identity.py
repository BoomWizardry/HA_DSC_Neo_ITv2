"""Synthetic enrollment records. Do not copy real device serials into tests."""

import pytest

from custom_components.dsc_neo_itv2.wireless_profiles import (
    decode_wireless_prefix,
    profile_from_dls_prefix,
)


@pytest.mark.parametrize("record", [
    None, b"", bytes(7), bytes(9), bytes(7) + b"\x01", b"\xff" * 8,
    b"\xe8\x03" + bytes(6), b"\x01\x40" + bytes(6),
])
def test_bad_identity_is_unknown(record):
    assert decode_wireless_prefix(record) is None


def test_empty_identity():
    assert decode_wireless_prefix(bytes(8)) == "000"


@pytest.mark.parametrize("prefix", ["001", "101", "104", "123", "126", "140", "150", "320", "999"])
def test_identity_selects_profile_without_serial(prefix):
    header = int(prefix).to_bytes(2, "little")
    for tail in (bytes(6), b"\xff" * 6):
        result = decode_wireless_prefix(header + tail)
        assert result == prefix
        assert profile_from_dls_prefix(result).enrollment == "enrolled"
    assert bool(profile_from_dls_prefix(prefix).settings) == (prefix not in {"001", "999"})
