"""Synthetic cases for the observed DLS zone profiles."""

import pytest

from custom_components.dsc_neo_itv2.wireless_profiles import profile_from_dls_prefix


@pytest.mark.parametrize("prefix", [None, "", "10", "0b 24", "101-1234", "\uff11\uff12\uff13", "abc"])
def test_invalid_prefix(prefix):
    assert profile_from_dls_prefix(prefix).enrollment == "unknown"


def test_empty_slot_has_no_enrollment():
    profile = profile_from_dls_prefix("000")
    assert profile.enrollment == "none"
    assert not profile.settings


def test_unmapped_prefix_has_no_assumed_options():
    profile = profile_from_dls_prefix("987")
    assert profile.enrollment == "enrolled"
    assert not profile.settings
    assert not profile.option_bits


@pytest.mark.parametrize("prefix", ["104", "320"])
def test_supervision_only(prefix):
    profile = profile_from_dls_prefix(prefix)
    assert profile.settings == {"wl_device_options"}
    assert profile.option_bits == {4}


@pytest.mark.parametrize("prefix", ["123", "126", "150"])
def test_motion_options(prefix):
    profile = profile_from_dls_prefix(prefix)
    assert profile.settings == {"wl_device_options", "wl_disarm_activity", "wl_event_counter"}
    assert profile.option_bits == {1, 4}


def test_contact_options():
    profile = profile_from_dls_prefix("101")
    assert profile.settings == {"wl_device_options", "wl_zone_eol"}
    assert profile.option_bits == {1, 2, 3, 4}


def test_camera_options():
    camera = profile_from_dls_prefix("140")
    motion = profile_from_dls_prefix("123")
    assert camera.settings == motion.settings | {
        "wl_image_brightness", "wl_image_contrast", "wl_camera_toggles",
    }
    assert camera.option_bits == motion.option_bits
