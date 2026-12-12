"""Partition settings: partition mask, auto-arm timers and holidays, zone assignment [201]-[208].

Read-only: nothing here writes. Every entry is ``verified=False`` until it
is checked against the keypad on the reference system. Extracted from the
Neo Reference Manual V1.35 ("RM") and the installation guide worksheets.
"""
from __future__ import annotations

from .catalog_types import PARTITION_BITS, Setting

HOLIDAY_BITS: dict[int, str] = {n: f"Holiday {n}" for n in range(1, 5)}

# HS2064 E: 64 zones = zone groups 001-008. Groups 009-016 (zones 65-128) exist
# only on the HS2128; raise this for a 128-zone panel.
PARTITION_ZONE_GROUPS = 8


PARTITION_SETTINGS: tuple[Setting, ...] = (
    # --- Partition mask (system-wide, item 1) ------------------------------
    Setting("partition_mask", "Enabled partitions", "system",
            lambda _i: (200, 1), "bits", bits=PARTITION_BITS,
            source="RM [200][001]",
            help="Which partitions exist; partition 1 is always on."),
    # --- Partitions (item = enabled partition 1-8) -----------------------
    Setting("autoarm_holidays", "Auto-disarm holidays", "partitions",
            lambda p: (150 + p, 3), "bits", bits=HOLIDAY_BITS,
            source="RM [151]-[158][003]",
            help="Holiday groups on which this partition skips auto-disarm."),
    *(
        Setting(name, title, "partitions", (lambda p, s=s: (150 + p, s)), "number",
                minimum=low, maximum=255, unit="min",
                source=f"RM [151]-[158][{s:03d}]", help=help_text)
        for s, name, title, low, help_text in (
            (4, "autoarm_prealert", "Auto-arm pre-alert", 1,
             "Warning time before an auto-arm; it arms when this runs out."),
            (5, "autoarm_postpone", "Auto-arm postpone", 0,
             "How long a code entered during the pre-alert delays auto-arm (0 = off)."),
            (6, "noactivity_arm", "No-activity arming", 0,
             "Arms Away after this long without zone activity (0 = off)."),
            (7, "noactivity_prealert", "No-activity pre-alert", 0,
             "Warning time before a no-activity arm (0 = off)."),
        )
    ),
    *(
        Setting(f"zones_group_{g}", f"Zones {g * 8 - 7}-{g * 8}", "partitions",
                (lambda p, g=g: (200 + p, g)), "bits",
                bits={n: f"Zone {(g - 1) * 8 + n}" for n in range(1, 9)},
                source="RM [201]-[208]",
                help="Zones in this group that belong to the partition.")
        for g in range(1, PARTITION_ZONE_GROUPS + 1)
    ),
)
