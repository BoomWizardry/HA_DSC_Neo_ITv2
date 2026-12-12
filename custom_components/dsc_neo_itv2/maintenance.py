"""Panel maintenance (E7): catalog of installer settings and their names.

Phase 1 is read-only: the options flow reads these settings from the
panel with the installer code (ConfigurationEnter in read-only mode +
SectionRead) and shows them with named dropdowns. Nothing is written;
the Save step explains that writing comes in phase 2.

Only a fixed list of sections is offered, never free section numbers.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import datetime as _dt
import re

from .zone_definitions import ZoneDefinition

# Keypad 1 programming is [861]; function keys 1-5 are [861][001]-[005].
KEYPAD_SECTION = 861
FUNCTION_KEYS = (1, 2, 3, 4, 5)
# [005][001] = partition 1 system times (one byte per value, seconds).
# Field order per the PowerSeries Neo reference manual (not in the repo):
# entry delay 1, entry delay 2, exit delay, settle delay. Unverified.
TIMES_SECTION = (5, 1)
TIME_FIELDS = ("entry_delay_1", "entry_delay_2", "exit_delay", "settle_delay")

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
FUNCTION_KEY_DEFAULTS = {1: 3, 2: 4, 3: 6, 4: 22, 5: 16}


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


def zone_type_options(current: int | None) -> list[dict[str, str]]:
    values = [int(v) for v in ZoneDefinition]
    if current is not None and current not in values:
        values.append(current)
    return [{"value": str(v), "label": zone_type_label(v)} for v in sorted(values)]


def function_key_options(current: int | None) -> list[dict[str, str]]:
    values = list(FUNCTION_KEY_NAMES)
    if current is not None and current not in values:
        values.append(current)
    return [{"value": str(v), "label": function_key_label(v)} for v in sorted(values)]


def section_key(address: tuple[int, ...]) -> str:
    """(804, 6, 3) -> "[804][006][003]"."""
    return "[" + "][".join(f"{a:03d}" for a in address) + "]"


# Read-only probe (E7 design input): are wireless-device ([804], via the
# HSM2HOST receiver) and communicator ([851], stored in the TL280)
# sections readable over ITv2? The first read is a known-good control.
# [851][450]/[451] hold access codes and are deliberately not read.
PROBE_READS: list[tuple[str, tuple[int, ...], int]] = [
    ("Control: zone 6 type", (1, 6), 1),
    ("Wireless zone 6 option [003] (active while disarmed)", (804, 6, 3), 1),
    ("Wireless zone 6 option [016] (event counter)", (804, 6, 16), 1),
    ("Wireless zone 8 option [003]", (804, 8, 3), 1),
    ("Wireless zone 8 option [016]", (804, 8, 16), 1),
    ("Wireless zone 6, whole device [804][006]", (804, 6), 1),
    ("Communicator [851][452] integration options 1", (851, 452), 1),
    ("Communicator [851][453] integration options 2", (851, 453), 1),
    ("Communicator [851][455] integration server IP (4 bytes)", (851, 455), 4),
    ("Communicator [851][456] integration port (2 bytes)", (851, 456), 2),
]


@dataclass
class ProbeResult:
    """Outcome of :data:`PROBE_READS`: (label, section, raw hex or "no answer")."""

    read_at: _dt.datetime
    rows: list[tuple[str, str, str]] = field(default_factory=list)
    unmatched: list[tuple[str, str]] = field(default_factory=list)
    response_codes: list[int] = field(default_factory=list)


@dataclass
class MaintenanceSnapshot:
    """What one read-only maintenance read got from the panel.

    ``None`` means the panel did not answer that section.
    """

    read_at: _dt.datetime
    zone_types: dict[int, int | None] = field(default_factory=dict)
    function_keys: dict[int, int | None] = field(default_factory=dict)
    times: bytes | None = None
    raw: dict[str, str] = field(default_factory=dict)

    @property
    def time_values(self) -> dict[str, int]:
        if not self.times:
            return {}
        return dict(zip(TIME_FIELDS, self.times, strict=False))
