"""Zone attribute bitfield decoding."""

from __future__ import annotations

import pytest
from zone_attributes import (
    ZoneEventReporting,
    ZoneFunctionalAttribute,
    ZonePhysicalAttribute,
    decode_event_reporting,
    decode_functional_attributes,
    decode_physical_attributes,
)

# Keep the expected bit positions independent of the production enums.
FUNCTIONAL = {
    "Audible": 0x01,
    "PulsedOrSteady": 0x02,
    "DoorChime": 0x04,
    "Bypassable": 0x08,
    "ForceArmable": 0x10,
    "SwingerShutdown": 0x20,
    "TransmissionDelay": 0x40,
    "BurglaryVerified": 0x80,
}
PHYSICAL = {
    "NormallyClosedLoop": 0x01,
    "SingleEOLResistor": 0x02,
    "DoubleEOLResistor": 0x04,
    "FastLoopResponse": 0x08,
    "TwoWayAudio": 0x10,
    "HoldupVerified": 0x20,
}
REPORTING = {
    "Alarm": 0x01,
    "AlarmRestore": 0x02,
    "Tamper": 0x04,
    "TamperRestore": 0x08,
    "Fault": 0x10,
    "FaultRestore": 0x20,
}


@pytest.mark.parametrize(
    ("flag_cls", "expected"),
    [
        (ZoneFunctionalAttribute, FUNCTIONAL),
        (ZonePhysicalAttribute, PHYSICAL),
        (ZoneEventReporting, REPORTING),
    ],
)
def test_declared_flags_match_expected_bits(flag_cls, expected):
    # IntFlag iteration omits aliases and composite members.
    assert {name: member.value for name, member in flag_cls.__members__.items()} == expected


@pytest.mark.parametrize(
    ("decode", "flags"),
    [
        (decode_functional_attributes, FUNCTIONAL),
        (decode_physical_attributes, PHYSICAL),
        (decode_event_reporting, REPORTING),
    ],
)
def test_every_byte_decodes_only_defined_flags_in_bit_order(decode, flags):
    # Includes zero, individual flags, and unknown bits alone or mixed with known ones.
    for byte in range(256):
        expected = [name for name, bit in flags.items() if byte & bit]
        assert decode(byte) == expected, f"input 0x{byte:02X}"
