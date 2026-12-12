"""Panel maintenance (E7): names for installer setting values.

Used by the settings catalog (``maintenance_catalog.py``) and the DSC Panel
sidebar page. Nothing here talks to the panel.
"""
from __future__ import annotations

import re

from .zone_definitions import ZoneDefinition

# HS2LCD installation sheet, "Keypad Function Keys" (00-68; the sheet
# lists the common ones and refers to the installation manual for all).
FUNCTION_KEY_NAMES: dict[int, str] = {
    0: "Null",
    2: "Instant Stay Arm",
    3: "Stay Arm",
    4: "Away Arm",
    5: "[*][9] No-Entry Arm",
    6: "[*][4] Chime ON/OFF",
    7: "[*][6][----][4] System Test",
    9: "Night Arm",
    12: "Global Stay Arm",
    13: "Global Away Arm",
    14: "Global Disarming",
    16: "[*][0] Quick Exit",
    17: "Arm Interior",
    21: "[*][7][1] Command Output 1",
    22: "[*][7][2] Command Output 2",
    23: "[*][7][3] Command Output 3",
    24: "[*][7][4] Command Output 4",
    29: "Bypass Group Recall",
    31: "Local PGM Activate",
    32: "Bypass Mode",
    33: "Bypass Recall",
    34: "User Programming",
    35: "User Functions",
    37: "Time & Date Program",
    39: "Trouble Display",
    40: "Alarm Memory",
    **{60 + p: f"Partition Select {p}" for p in range(1, 9)},
}


def zone_type_label(value: int) -> str:
    """"005 Interior Stay/Away" style label for a zone-definition byte."""
    try:
        name = ZoneDefinition(value).name
    except ValueError:
        return f"{value:03d} Unknown type"
    name = name.replace("StayAway", "Stay/Away")
    name = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Z])", " ", name)
    return f"{value:03d} {name}"


def zone_title(zone: int, label: str) -> str:
    """"Zone 1 Agter Deur": no doubled "Zone 1" when the label has it."""
    label = (label or "").strip()
    if re.match(rf"zone\s*0*{zone}\b", label, re.IGNORECASE):
        return label
    return f"Zone {zone} {label}".rstrip()


def function_key_label(value: int) -> str:
    name = FUNCTION_KEY_NAMES.get(value)
    return f"{value:02d} {name}" if name else f"{value:02d} (not in the keypad sheet)"
