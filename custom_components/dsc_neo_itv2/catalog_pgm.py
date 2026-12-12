"""PGM outputs and the main bell: partitions, timers, types, attributes, [011] options.

Read-only: nothing here writes. Every entry is ``verified=False`` until it
is checked against the keypad on the reference system. Extracted from the
Neo Reference Manual V1.35 ("RM") and the installation guide worksheets.
"""
from __future__ import annotations

from .catalog_types import PARTITION_BITS, Setting

PGM_TYPE_CHOICES: dict[int, str] = {
    100: "Null PGM",
    101: "Burglary and Fire Bell Follower",
    102: "Delayed Fire and Burglary",
    103: "Sensor Reset [*][7][2]",
    104: "2-Wire Smoke (PGM 2)",
    109: "Courtesy Pulse",
    111: "Keypad Buzzer Follow",
    114: "Ready to Arm",
    115: "System Armed Status",
    116: "Away Armed Status",
    117: "Stay Armed Status",
    120: "Away Armed, No Bypass",
    121: "Command Output 1",
    122: "Command Output 2",
    123: "Command Output 3",
    124: "Command Output 4",
    129: "Partition Status Alarm Memory",
    132: "Holdup Output",
    133: "Burglary Verified ⚠️",
    134: "24-Hour Silent Input (PGM 2)",
    135: "24-Hour Audible Input (PGM 2)",
    146: "TLM and Alarm",
    147: "Kissoff",
    148: "Ground Start",
    149: "Alternate Communicator",
    155: "System Trouble",
    156: "Latched System Event (Strobe)",
    157: "System Tamper",
    161: "DC Trouble",
    165: "Prox Tag Used",
    166: "Partition Prox Used",
    175: "Bell Status / Programming Access",
    176: "Remote Operation",
    184: "Open After Alarm",
    200: "Zone Follower - Single Zone",
    **{200 + g: f"Zone Follower Zones {8 * g - 7}-{8 * g}" for g in range(1, 17)},
}

MAIN_BELL_MASK_BITS: dict[int, str] = {
    1: "Fire Alarm",
    2: "CO Alarm",
    3: "Burglary Alarm",
    4: "24-Hour Flood Alarm",
    5: "Bell Squawks",
}

PGM_TIMER_BASE_BITS: dict[int, str] = {1: "Timer in minutes ⚠️"}

# Generic names for the existing "bits" kind: options 1-3 mean the same for
# every type that has them; 4-16 depend on the PGM type (see the dict below).
PGM_ATTRIBUTE_BITS: dict[int, str] = {
    1: "True Output (off = inverted)",
    2: "Timed Output (off = latched)",
    3: "Code Required",
    **{n: f"Option {n} (by type)" for n in range(4, 17)},
}

_TRUE = {1: "True Output"}
_TRUE_TIMED = {1: "True Output", 2: "Timed Output"}
_CMD = {1: "True Output", 2: "Timed Output", 3: "Code Required"}
_ZONE_FOLLOW_GROUP = {**_TRUE_TIMED, **{8 + t: f"Zone Terminal {t}" for t in range(1, 9)}}

# For a future type-aware describe. Types not listed (100, 104, 134, 135)
# have no attributes.
PGM_ATTRIBUTE_BITS_BY_TYPE: dict[int, dict[int, str]] = {
    101: _TRUE, 102: _TRUE, 109: _TRUE, 114: _TRUE, 115: _TRUE, 116: _TRUE,
    117: _TRUE, 120: _TRUE, 129: _TRUE, 146: _TRUE, 147: _TRUE, 148: _TRUE,
    165: _TRUE, 166: _TRUE, 175: _TRUE,
    103: {1: "True Output", 3: "Code Required"},
    111: {**_TRUE_TIMED, 9: "Entry Delay", 10: "Exit Delay", 11: "Door Chime",
          12: "Keypad Buzzer Zone", 13: "Audible Exit Fault", 14: "Auto-Arm Pre-Alert"},
    **dict.fromkeys(range(121, 125), _CMD),
    132: _TRUE_TIMED, 133: _TRUE, 176: _TRUE_TIMED, 184: _TRUE_TIMED,
    149: {**_TRUE_TIMED, 4: "Fire Alarm", 5: "Panic Alarm", 6: "Burglary Alarm",
          7: "Open/Close", 8: "Zone Auto-Bypass", 9: "Medical Alarm",
          10: "Burglary Verified", 11: "Open After Alarm", 12: "Emergency Alarm",
          13: "Duress Alarm", 14: "Holdup Verified"},
    155: {**_TRUE_TIMED, 4: "Service Required", 5: "Loss of Clock", 6: "DC Trouble",
          7: "Bus Voltage", 8: "AC Trouble", 9: "Device Fault", 10: "Device Low Battery",
          11: "Device Tamper", 12: "RF Delinquency", 13: "Module Supervisory",
          14: "Module Tamper", 15: "Communications", 16: "Not Networked"},
    156: {**_TRUE_TIMED, 4: "Fire Alarm", 5: "Panic Alarm", 6: "Burglary Alarm",
          7: "Medical Alarm", 8: "Supervisory", 9: "Priority Event", 10: "Holdup",
          11: "Duress Alarm", 12: "Emergency Alarm", 13: "Fire Supervisory",
          14: "Fire Trouble", 15: "CO Alarm"},
    157: {**_TRUE_TIMED, 9: "System/Module Tampers", 10: "Zone Tampers"},
    161: {1: "True Output", 2: "Latched (off = timed) ⚠️", 9: "Battery Low",
          10: "Battery Absent"},
    200: {**_TRUE_TIMED, 4: "Latching", 5: "Follow Alarm"},
    **dict.fromkeys(range(201, 217), _ZONE_FOLLOW_GROUP),
}


PGM_SETTINGS: tuple[Setting, ...] = (
    # --- Main bell & PGM timer base (item 1 = whole system) --------------
    Setting("bell_partitions", "Main bell partitions", "pgm_system",
            lambda _i: (7, 0), "bits", bits=PARTITION_BITS, source="RM [007][000]",
            help="Partitions whose alarms sound the panel's main bell."),
    Setting("pgm_timer_minutes", "PGM timer base ⚠️", "pgm_system",
            lambda _i: (8, 0), "bits", bits=PGM_TIMER_BASE_BITS, source="RM [008][000]",
            help="Whether the PGM timers count in minutes or in seconds."),
    Setting("bell_mask", "Main bell mask", "pgm_system",
            lambda _i: (10, 0), "bits", bits=MAIN_BELL_MASK_BITS, source="RM [010][000]",
            help="Alarm kinds that are allowed to sound the main bell."),
    # --- PGM outputs (item = PGM 1-164; 1-4 on the board) ---------------
    Setting("pgm_partitions", "Partitions", "pgm", lambda p: (7, p), "bits",
            bits=PARTITION_BITS, source="RM [007][001]-[164]",
            help="Partitions this output follows (only for partition-aware types)."),
    Setting("pgm_timer", "PGM timer (s or min, see timer base)", "pgm",
            lambda p: (8, p), "number", minimum=1, maximum=255,
            source="RM [008][001]-[164]",
            help="How long a timed output stays on."),
    Setting("pgm_type", "PGM type", "pgm", lambda p: (9, p), "choice",
            choices=PGM_TYPE_CHOICES, digits=3, source="RM [009][001]-[164]",
            help="What event or state switches this output."),
    Setting("pgm_attributes", "PGM attributes (names by type)", "pgm",
            lambda p: (10, p), "bits", size=2, bits=PGM_ATTRIBUTE_BITS,
            bits_by=("pgm_type", PGM_ATTRIBUTE_BITS_BY_TYPE),
            source="RM [010][001]-[164]",
            help="Behaviour toggles; options 4-16 mean different things per type."),
    # [011]: three 2-byte values per PGM, one read with count 3 (seen on the panel
    # 2026-12-12: PGM 1 answered 00 01 00 01 00 01).
    *(
        Setting(name, title, "pgm", lambda p: (11, p), "number",
                size=2, read_count=3, offset=2 * i, minimum=0, maximum=maximum,
                source="RM [011][001]-[164]", help=help_text)
        for i, (name, title, maximum, help_text) in enumerate((
            ("pgm_follow_zone", "Follow zone (type 200) ⚠️", 128,
             "Zone that a single-zone follower output copies."),
            ("pgm_prox_user", "Prox tag user (type 165) ⚠️", 255,
             "User whose tag triggers the output; 0 means any tag."),
            ("pgm_schedule", "Schedule (types 121-124, 166) ⚠️", 4,
             "Schedule 1-4 the output follows; 0 means none/prox."),
        ))
    ),
)
