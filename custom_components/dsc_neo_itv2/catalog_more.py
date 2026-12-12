"""Catalog part: labels, schedules, holidays, modules and the installer
sections found missing in the coverage check (design doc Section 13).

All read-only and unverified (⚠️) until checked on the panel.

Sources: Neo Reference Manual V1.35 ("RM"): [000] Label Programming,
[005][901]/[902] daylight saving, [304], [311]-[318], [560], [601]-[604],
[711]-[714], [900] System Information. NeoHub: [000][101+] labels are
UTF-16BE (``catalog_types.label_text`` also accepts one byte per char).
"""
from __future__ import annotations

from .catalog_comms import RECEIVER_BITS
from .catalog_types import Setting

# --- [000] labels ----------------------------------------------------------

_LABEL_HELP = "Label text as programmed in [000]."

_SYSTEM_LABELS: tuple[tuple[int, str, str], ...] = (
    (100, "system_label", "System label"),
    (51, "zone_tamper_label", "Zone tamper label"),
    (52, "zone_fault_label", "Zone fault label"),
    (64, "co_alarm_message", "CO alarm message"),
    (65, "fire_alarm_message", "Fire alarm message"),
    (66, "fail_to_arm_message", "Fail to arm event message"),
    (67, "alarm_when_armed_message", "Alarm when armed event message"),
)

LABEL_SETTINGS: tuple[Setting, ...] = (
    *(
        Setting(key, title, "system", (lambda _i, sub=sub: (0, sub)), "label",
                source=f"RM [000][{sub:03d}]", help=_LABEL_HELP)
        for sub, key, title in _SYSTEM_LABELS
    ),
    Setting("partition_label", "Partition label", "partitions",
            lambda p: (0, 100 + p), "label", source="RM [000][101]-[108]", help=_LABEL_HELP),
    *(
        Setting(f"command_output_{n}_label", f"Command output {n} label", "partitions",
                (lambda p, n=n: (0, 200 + p, n)), "label",
                source=f"RM [000][201]-[208][00{n}]",
                help="Name of the [*][7] command output on this partition.")
        for n in range(1, 5)
    ),
    Setting("keypad_label", "Keypad label", "keypads", lambda k: (0, 801, k), "label",
            source="RM [000][801]", help=_LABEL_HELP),
    Setting("hsm2host_label", "HSM2HOST label", "wireless_system", lambda _i: (0, 806),
            "label", source="RM [000][806]", help=_LABEL_HELP),
    Setting("alt_comm_label", "Alternate communicator label", "communicator",
            lambda _i: (0, 815), "label", source="RM [000][815]", help=_LABEL_HELP),
    Setting("siren_label", "Siren label", "wireless_sirens", lambda s: (0, 820, s), "label",
            source="RM [000][820]", help=_LABEL_HELP),
    Setting("schedule_label", "Schedule label", "schedules", lambda s: (0, 600 + s), "label",
            source="RM [000][601]-[604]", help=_LABEL_HELP),
)

# --- [005][901]/[902] daylight saving -------------------------------------

_DST_FIELDS: tuple[tuple[str, str, int, int, str | None, str], ...] = (
    ("month", "month", 1, 12, None, "1-12 (January to December)."),
    ("week", "week", 0, 5, None, "0 = a fixed date in Day; 1-5 = week of the month (5 = last)."),
    ("day", "day", 0, 31, None, "Date 1-31 when Week is 0, else weekday 0-6 (Sunday-Saturday)."),
    ("hour", "hour", 0, 23, "h", "Hour of the change."),
    ("increment", "change", 1, 2, "h", "Hours the clock moves."),
)

DST_SETTINGS: tuple[Setting, ...] = tuple(
    Setting(f"dst_{edge}_{name}", f"Daylight saving {edge} {title}", "system_times",
            # One read returned only the month (2026-12-12): the five fields
            # come with count 5, as [005][001] needed count 4.
            (lambda _i, sub=sub: (5, sub)), "number", size=1, read_count=5, offset=i,
            minimum=lo, maximum=hi, unit=unit, source=f"RM [005][{sub}]", help=help_text)
    for sub, edge in ((901, "begin"), (902, "end"))
    for i, (name, title, lo, hi, unit, help_text) in enumerate(_DST_FIELDS)
)

# --- Reporting: [311]-[318] partition call directions, [304], [560] ---------

_CALL_DIRECTIONS = ((1, "alarm", "Alarm/restore"), (2, "tamper", "Tamper/restore"),
                    (3, "open_close", "Opening/closing"))

COMMS_MORE_SETTINGS: tuple[Setting, ...] = (
    *(
        Setting(f"partition_call_dir_{name}", f"{title} call direction",
                "partition_reporting", (lambda p, sub=sub: (310 + p, sub)), "bits",
                bits=RECEIVER_BITS, source=f"RM [311]-[318][00{sub}]",
                help="Receivers that get this partition's events.")
        for sub, name, title in _CALL_DIRECTIONS
    ),
    Setting("call_waiting_cancel", "Call waiting cancel string", "communicator",
            lambda _i: (304,), "hex", size=3, source="RM [304]",
            help="Dialled before the number on the first attempt (if enabled)."),
    *(
        Setting(f"virtual_input_{n}", f"Virtual input {n} zone", "communicator",
                lambda _i: (560, 1), "number", read_count=32, offset=n - 1,
                maximum=255, source=f"RM [560][{n:03d}]",
                help="Zone the alternate communicator controls with this input; 0 = none.")
        for n in range(1, 33)
    ),
)

# --- [601]-[604] PGM schedules, [711]-[714] holidays -----------------------

_DAY_BITS: dict[int, str] = {1: "Sunday", 2: "Monday", 3: "Tuesday", 4: "Wednesday",
                             5: "Thursday", 6: "Friday", 7: "Saturday"}
_HOLIDAY_BITS: dict[int, str] = {n: f"Holiday group {n}" for n in range(1, 5)}

SCHEDULE_SETTINGS: tuple[Setting, ...] = tuple(
    setting
    for n in range(1, 5)
    for setting in (
        Setting(f"interval_{n}_start", f"Interval {n} start", "schedules",
                (lambda s, n=n: (600 + s, n * 100 + 1)), "hhmm", size=2,
                source=f"RM [601]-[604][{n}01]",
                help="Start time; 99:99 lets an interval run past midnight."),
        Setting(f"interval_{n}_end", f"Interval {n} end", "schedules",
                (lambda s, n=n: (600 + s, n * 100 + 2)), "hhmm", size=2,
                source=f"RM [601]-[604][{n}02]", help="End time."),
        Setting(f"interval_{n}_days", f"Interval {n} days", "schedules",
                (lambda s, n=n: (600 + s, n * 100 + 3)), "bits", bits=_DAY_BITS,
                source=f"RM [601]-[604][{n}03]", help="Days the interval runs."),
        Setting(f"interval_{n}_holidays", f"Interval {n} holidays", "schedules",
                (lambda s, n=n: (600 + s, n * 100 + 4)), "bits", bits=_HOLIDAY_BITS,
                source=f"RM [601]-[604][{n}04]",
                help="Holiday groups the interval follows."),
    )
)

# 99 dates per group, read in four blocks (3 bytes each, MMDDYY).
_HOLIDAY_BLOCKS = ((1, 25), (26, 25), (51, 25), (76, 24))

HOLIDAY_SETTINGS: tuple[Setting, ...] = tuple(
    Setting(f"holiday_dates_{start}", f"Dates {start}-{start + count - 1}", "holidays",
            (lambda g, start=start: (710 + g, start)), "dates", read_count=count,
            source=f"RM [711]-[714][{start:03d}]",
            help="Programmed holiday dates (unused entries left out).")
    for start, count in _HOLIDAY_BLOCKS
)

# --- [900] system information (enrolled modules) ---------------------------

# (item = [900] subsection, title). Subsections that answer are enrolled.
MODULE_SLOTS: tuple[tuple[int, str], ...] = (
    (0, "Control panel"),
    *((k, f"Keypad {k}") for k in range(1, 17)),
    *((100 + n, f"Zone expander {n}") for n in range(1, 16)),
    (201, "Output expander"),
    (460, "Alternate communicator"),
    (461, "HSM2HOST"),
    *((500 + n, f"Power supply {n}") for n in range(1, 5)),
    *((520 + n, f"High-current output {n}") for n in range(1, 5)),
)

MODULE_SETTINGS: tuple[Setting, ...] = (
    Setting("module_info", "Model, software version, hardware revision", "modules",
            lambda m: (900, m), "version", source="RM [900]",
            help="Raw until the layout is confirmed; no answer = not enrolled."),
)

MORE_SETTINGS: tuple[Setting, ...] = (
    *LABEL_SETTINGS, *DST_SETTINGS, *COMMS_MORE_SETTINGS, *SCHEDULE_SETTINGS,
    *HOLIDAY_SETTINGS,
)
# MODULE_SETTINGS is not in the catalog while [900] cannot be read
# (maintenance_catalog: the Modules area is left out).
