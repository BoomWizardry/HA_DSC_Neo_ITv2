"""Zone-label inference must only ever name real device classes.

Lives in the HA test tree, not ``tests/protocol``: the protocol job runs
without Home Assistant installed, so it cannot import the enum.
"""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
import pytest

from custom_components.dsc_neo_itv2.zone_labels import (
    _PHRASES,
    _WORDS,
    infer_device_class,
)


@pytest.mark.parametrize(("key", "value"), sorted(_WORDS.items()))
def test_every_word_maps_to_a_real_device_class(key, value):
    """A typo would silently downgrade the zone to "opening"."""
    assert BinarySensorDeviceClass(value)


@pytest.mark.parametrize(("key", "value"), _PHRASES)
def test_every_phrase_maps_to_a_real_device_class(key, value):
    assert BinarySensorDeviceClass(value)


def test_the_default_is_a_real_device_class():
    assert BinarySensorDeviceClass(infer_device_class(None)) is BinarySensorDeviceClass.OPENING


@pytest.mark.parametrize(
    ("definition", "label", "expected"),
    [
        (5, "Sitkamer", BinarySensorDeviceClass.MOTION),      # interior stay/away
        (4, "Gang", BinarySensorDeviceClass.MOTION),          # interior
        (10, "Study", BinarySensorDeviceClass.MOTION),        # interior delay
        (5, "Patio Door", BinarySensorDeviceClass.DOOR),      # label wins
        (3, "Sitkamer", BinarySensorDeviceClass.OPENING),     # instant: unknown
        (1, "Agter Deur", BinarySensorDeviceClass.OPENING),   # delay 1: unknown
        (8, "Sitkamer", BinarySensorDeviceClass.SMOKE),       # fire beats all
    ],
)
def test_interior_zones_default_to_motion(definition, label, expected):
    from custom_components.dsc_neo_itv2.binary_sensor import _resolve_device_class

    assert _resolve_device_class(definition, label) is expected
