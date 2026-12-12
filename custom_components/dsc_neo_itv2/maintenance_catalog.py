"""Panel maintenance catalog (E7 phase 1b): installer settings per area.

Each :class:`Setting` describes one installer setting: where it lives
(section address per item), how to decode it and how to show it. The
options flow is generic over this catalog; adding an area means adding
entries here, not new flow code.

Read-only: nothing in this module writes. Access codes and keys are
never part of the catalog (see ``FORBIDDEN_SECTIONS``; a test checks it).

Sources (LocalHomeServer ``Infrastructure/Hardware/manuals/``):
  * Neo Reference Manual V1.35, 29009812R005 ("RM"): [001], [002], [005].
  * HSM2HOST V1.1 worksheet ("HSM2HOST"): [804] wireless zone options.
  * PG9914/8914/4914 installation guide ("PG"): PIR option meanings.
  * HS2LCD installation sheet ("HS2LCD"): [861] function keys.

``verified=True`` means the decoding was confirmed against the keypad
on the reference system (README, "Tested hardware and firmware").
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import hmac
from typing import Any

from .catalog_comms import COMMS_SETTINGS
from .catalog_devices import DEVICE_SETTINGS
from .catalog_more import MORE_SETTINGS
from .catalog_partitions import PARTITION_SETTINGS
from .catalog_pgm import PGM_SETTINGS
from .catalog_system import SYSTEM_SETTINGS
from .catalog_types import Area, Setting
from .maintenance import FUNCTION_KEY_NAMES, zone_type_label
from .user_menus import SCHEDULE_SETTINGS
from .users import USER_SETTINGS
from .zone_definitions import ZoneDefinition

__all__ = ["Area", "Setting"]

_COMMS_NOTE = ("Shown only, never writable from HA: these decide how alarms reach the "
               "monitoring station. Phone numbers and account codes are never read.")

AREA_LIST: tuple[Area, ...] = (
    Area("zones", "Zones", "mdi:door", "zones"),
    Area("wireless", "Wireless devices", "mdi:wifi", "zones", merged_into="zones"),
    Area("partitions", "Partitions", "mdi:home-group", "partitions"),
    Area("times", "Partition times", "mdi:timer-outline", "partitions",
         merged_into="partitions"),
    Area("partition_reporting", "Partition call directions", "mdi:phone-outgoing-outline",
         "partitions", locked=True, merged_into="partitions",
         lock_note="Call directions are shown only, never writable from HA: they decide "
                   "how alarms reach the monitoring station."),
    Area("users", "Users", "mdi:account-multiple", "users"),
    # [*][6] auto-arm and late-to-open times: user functions menu, master code.
    Area("user_schedules", "Auto-arm and late to open", "mdi:calendar-clock-outline",
         "partitions"),
    Area("system", "System", "mdi:cog-outline", "single", item_title="System"),
    Area("system_times", "System times", "mdi:timer-cog-outline", "single",
         item_title="System", merged_into="system"),
    Area("pgm_system", "Main bell", "mdi:bullhorn-outline", "single",
         item_title="System", merged_into="system"),
    Area("pgm", "PGM outputs", "mdi:electric-switch", "pgm"),
    Area("schedules", "PGM schedules", "mdi:calendar-clock", "schedules"),
    Area("holidays", "Holidays", "mdi:calendar-star", "holidays"),
    # [900] system information (Modules) is not in the read: the panel
    # rejected every [900] read (Command_Error, invalid length, 2026-12-12)
    # and each cost a 2 s timeout. catalog_more.MODULE_SLOTS stays for a
    # later request shape that works.
    Area("keypads", "Keypads", "mdi:dialpad", "keypads"),
    Area("wireless_system", "Wireless system", "mdi:radio-tower", "single",
         item_title="PowerG receiver"),
    # No wireless sirens or keys are enrolled on the reference system: these
    # areas have no items (and no tab) until enrolment detection is added.
    Area("wireless_sirens", "Wireless sirens", "mdi:bullhorn", "none"),
    Area("wireless_keys", "Wireless keys", "mdi:remote", "none"),
    Area("communicator", "Communicator", "mdi:access-point-network", "single",
         item_title="TL280", locked=True,
         lock_note="Shown only, never writable from HA: a wrong value here cuts HA off "
                   "from the panel. Access codes are never read."),
    Area("event_reporting", "Reporting", "mdi:phone-outgoing-outline", "single",
         item_title="System", locked=True, lock_note=_COMMS_NOTE),
    Area("comm_options", "Communicator options", "mdi:tune-variant", "single",
         item_title="System", locked=True, merged_into="event_reporting",
         lock_note=_COMMS_NOTE),
    Area("dls", "DLS / SA", "mdi:laptop", "single", item_title="System", locked=True,
         merged_into="event_reporting", lock_note=_COMMS_NOTE),
    Area("receivers", "Receivers", "mdi:server-network-outline", "receivers",
         locked=True, lock_note=_COMMS_NOTE),
    Area("zone_reporting", "Zone reporting", "mdi:format-list-checks", "zones",
         locked=True, lock_note=_COMMS_NOTE),
)
AREA_BY_KEY: dict[str, Area] = {a.key: a for a in AREA_LIST}
# Read order of the sidebar page (and of snapshots).
PAGE_AREAS: tuple[str, ...] = tuple(a.key for a in AREA_LIST)
AREAS: tuple[str, ...] = tuple(a.key for a in AREA_LIST if not a.locked)
LOCKED_AREAS: frozenset[str] = frozenset(a.key for a in AREA_LIST if a.locked)
AREA_TITLES: dict[str, str] = {a.key: a.title for a in AREA_LIST}

# Never read, never shown (a prefix match: (851, 450) also covers deeper
# addresses). Codes, keys, identifiers and phone numbers:
FORBIDDEN_SECTIONS: tuple[tuple[int, ...], ...] = (
    (6,),                                   # installer / master / maintenance codes
    (301,), (402,),                         # monitoring and DLS phone numbers
    (310,),                                 # account codes
    (403,), (404,), (407,),                 # DLS access code, DLS/SA panel ID, SA access code
    (851, 422),                             # TL280 integration identification number
    (851, 423),                             # integration access code (Type 1 key), group 1
    (851, 450), (851, 451),                 # integration access codes, group 2
    (851, 477), (851, 478), (851, 504), (851, 505),
    (851, 531), (851, 532),                 # integration access codes, groups 3 and 4
    (851, 700), (851, 701),                 # Type 2 integration keys
    # Factory resets and lockout (user, 2026-12-12): not codes, but sections
    # that must never be touched in any phase, read or write.
    (0, 999),                               # default labels (resets every label)
    (989,),                                 # default master code
    (990,),                                 # installer lockout enable/disable
    (991,), (992,), (993,), (994,), (995,),
    (996,), (997,), (998,), (999,),         # defaults (keypads, communicator, receiver, system)
)


@dataclass(frozen=True)
class CodeSection:
    """A never-read section that the page can reveal on demand (masked).

    ``digits``: decimal digits padded with F (account codes): trailing F's
    are cut. ``phone``: the same, and fewer than 3 digits left means the
    slot is empty (seen 2026-12-12: every unused number left 1-2 digits). ``hex``: shown as all hex digits. Never part of a
    session, a snapshot or a log; read only by ``panel/reveal_codes``.
    """

    key: str
    title: str
    address: tuple[int, ...]
    kind: str
    source: str


CODE_SECTIONS: tuple[CodeSection, ...] = (
    CodeSection("installer_code", "Installer code", (6, 1), "hex", "[006][001]"),
    CodeSection("master_code", "Master code", (6, 2), "hex", "[006][002]"),
    CodeSection("maintenance_code", "Maintenance code", (6, 3), "hex", "[006][003]"),
    *(CodeSection(f"phone_{n}", f"Phone number {n}", (301, n), "phone", f"[301][00{n}]")
      for n in range(1, 5)),
    CodeSection("account_system", "System account code", (310, 0), "digits", "[310][000]"),
    CodeSection("account_partition_1", "Partition 1 account code", (310, 1), "digits",
                "[310][001]"),
    CodeSection("dls_phone", "PSTN DLS phone number", (402,), "phone", "[402]"),
    CodeSection("dls_access_code", "DLS access code", (403,), "hex", "[403]"),
    CodeSection("dls_panel_id", "DLS/SA panel ID", (404,), "hex", "[404]"),
    CodeSection("sa_access_code", "SA access code", (407,), "hex", "[407]"),
    CodeSection("tl280_integration_id", "TL280 integration ID", (851, 422), "hex",
                "TL280 [851][422]"),
    CodeSection("tl280_group1_code", "TL280 integration access code 1", (851, 423), "hex",
                "TL280 [851][423]"),
    CodeSection("tl280_group2_code", "TL280 integration access code 2", (851, 450), "hex",
                "TL280 [851][450]"),
    CodeSection("tl280_type2_key_1", "TL280 Type 2 key 1", (851, 700), "hex",
                "TL280 [851][700]"),
    CodeSection("tl280_type2_key_2", "TL280 Type 2 key 2", (851, 701), "hex",
                "TL280 [851][701]"),
)


# [041] Access Code Digits: 00 = 4, 01 = 6, 02 = 8 digits.
ACCESS_CODE_LENGTH = {0: 4, 1: 6, 2: 8}


def access_code_matches(typed: str, raw: bytes | None, digits: int | None) -> bool:
    """True when ``typed`` is the access code stored in ``raw`` ([006][00x]).

    The panel keeps 8 digit places, one per nibble; with 4- or 6-digit codes
    ([041], ``digits``) only the first places are the code and the rest is
    filler (seen 2026-12-12: a 4-digit master code followed by 4 repeated
    digits that are not A or F). The typed code must have exactly that many
    digits. Compared in constant time; the stored value is never returned.
    """
    if not raw or digits not in (4, 6, 8) or not typed.isdigit() or len(typed) != digits:
        return False
    stored = raw.hex().upper()
    if len(stored) < digits:
        return False
    return hmac.compare_digest(stored[:digits], typed)


def code_text(section: CodeSection, raw: bytes | None) -> str | None:
    """Digits of a code section as the keypad shows them (None = no answer)."""
    if not raw:
        return None
    text = raw.hex().upper()
    if section.kind == "phone":
        digits = text.rstrip("F")
        return digits if len(digits) >= 3 else "not programmed"
    return text.rstrip("F") if section.kind == "digits" else text

ZONE_TYPE_CHOICES: dict[int, str] = {
    int(v): zone_type_label(int(v))[4:] for v in ZoneDefinition
}

ZONE_ATTRIBUTE_BITS: dict[int, str] = {
    1: "Bell Audible",
    2: "Bell Steady",
    3: "Chime Function",
    4: "Bypass Enabled",
    5: "Force Arm",
    6: "Swinger Shutdown",
    7: "Transmission Delay",
    8: "Burglary Verification",
    9: "Normally Closed",
    10: "Single EOL",
    11: "Double EOL",
    12: "Fast Loop Response",
    13: "2-Way Audio Activation",
    14: "Hold Up Verification",
    15: "Option 15",
    16: "Option 16",
}

# Only options 1-8 (first byte) are decoded. On a PG4914 the second byte
# read 0x24, which as options 9-16 would mean "24hr/Night" + "Fire
# Alarm": not plausible for a PIR, so its layout is unknown and it is
# shown raw only (2026-12-12).
WIRELESS_OPTION_BITS: dict[int, str] = {
    1: "Alarm LED",
    2: "Reed Switch",
    3: "External Input On",
    4: "Supervision",
}

# PG guide: 11 settings. The HSM2HOST worksheet lists only 10 (with
# "15s" twice), so the numbering from 07 on is not certain.
DISARM_ACTIVITY_CHOICES: dict[int, str] = {
    1: "Not Active (default)",
    2: "Yes - No Delay",
    3: "Yes - 5s Delay",
    4: "Yes - 15s Delay",
    5: "Yes - 30s Delay",
    6: "Yes - 1m Delay",
    7: "Yes - 2m Delay ⚠️",
    8: "Yes - 5m Delay ⚠️",
    9: "Yes - 10m Delay ⚠️",
    10: "Yes - 20m Delay ⚠️",
    11: "Yes - 60m Delay ⚠️",
}

EVENT_COUNTER_CHOICES: dict[int, str] = {
    1: "001 High sensitivity (one motion event)",
    2: "002 Low sensitivity (default, continued motion)",
}


_OPTION_BITS: dict[int, str] = {n: f"Option {n}" for n in range(1, 9)}


_BASE_CATALOG: tuple[Setting, ...] = (
    # --- Zones -----------------------------------------------------------
    Setting("zone_type", "Zone type", "zones", lambda z: (1, z), "choice",
            choices=ZONE_TYPE_CHOICES, digits=3, verified=True, source="RM [001]"),
    Setting("zone_attributes", "Zone attributes", "zones", lambda z: (2, z), "bits",
            size=2, bits=ZONE_ATTRIBUTE_BITS, verified=True, source="RM [002]"),
    # --- Wireless devices (per zone, via the PowerG receiver) -------------
    Setting("wl_device_options", "Device options (1-8; byte 2 shown raw) ⚠️", "wireless",
            lambda z: (804, z, 1), "bits", size=2, bits=WIRELESS_OPTION_BITS,
            source="HSM2HOST [804][zone][001]"),
    Setting("wl_disarm_activity", "Active while disarmed", "wireless",
            lambda z: (804, z, 3), "choice", choices=DISARM_ACTIVITY_CHOICES,
            verified=True, source="HSM2HOST [804][zone][003], PG guide"),
    Setting("wl_event_counter", "Event counter", "wireless",
            lambda z: (804, z, 16), "choice", choices=EVENT_COUNTER_CHOICES,
            digits=0, verified=True, source="HSM2HOST [804][zone][016], PG guide"),
    # --- Keypads (item = keypad number 1-16) -----------------------------
    *(
        Setting(f"fkey_{k}", f"Function key {k}", "keypads",
                (lambda n, k=k: (860 + n, k)), "choice", choices=FUNCTION_KEY_NAMES,
                verified=True, source="HS2LCD [861]-[876]")
        for k in range(1, 6)
    ),
    # --- System times (item = partition 1-8): one block read of 4 bytes ---
    *(
        Setting(name, title, "times", lambda p: (5, p), "number",
                read_count=4, offset=i, minimum=0, maximum=255, unit="s",
                verified=True, source="RM [005][001]-[008]", help=help_text)
        for i, (name, title, help_text) in enumerate((
            ("entry_delay_1", "Entry delay 1", "Time to disarm after a Delay 1 zone opens."),
            ("entry_delay_2", "Entry delay 2", "Time to disarm after a Delay 2 zone opens."),
            ("exit_delay", "Exit delay", "Time to leave after arming."),
            ("settle_delay", "Settle delay", "Zones settle after arming before they can trigger."),
        ))
    ),
    # --- Communicator (TL280, item 1): shown only, never writable ---------
    Setting("comm_options", "Integration options", "communicator",
            lambda _i: (851, 452), "bits", bits=_OPTION_BITS,
            source="TL280 [851][452]"),
    Setting("comm_notifications", "Integration notifications", "communicator",
            lambda _i: (851, 453), "bits", bits=_OPTION_BITS,
            source="TL280 [851][453]"),
    Setting("comm_server", "Integration server (HA)", "communicator",
            lambda _i: (851, 455), "ip", size=4, read_count=4, verified=True,
            source="TL280 [851][455]"),
    Setting("comm_port", "Integration port", "communicator",
            lambda _i: (851, 456), "number", size=2, read_count=2, maximum=65535,
            verified=True, source="TL280 [851][456]"),
)

@dataclass(frozen=True)
class NotRead:
    """A setting from the manuals that is not read on this panel at all."""

    key: str
    reason: str
    evidence: str
    since: str


_NO_V0503 = ("Not on TL280 firmware V05.03 (the manual describes V5.5).",
             "2026-12-12 full read: no answer.")
_NO_CAMERA = ("Only for PowerG cameras and shock sensors; none on this system.",
              "2026-12-12 full read: every door contact and PIR answered 01.")

# Settings left out of the catalog for this panel. Delete an entry to read
# the setting again (design doc Section 10).
NOT_READ_SETTINGS: tuple[NotRead, ...] = (
    *(NotRead(key, *_NO_V0503, "2026-12-12") for key in (
        "comm_dls_out_port", "comm_receiver_group_1", "comm_receiver_group_2",
        "comm_eth_rx1_options", "comm_eth_rx1_supervision", "comm_eth_rx2_options",
        "comm_eth_rx2_supervision", "comm_s1_notify_control", "comm_s2_notify_control",
        "comm_retry_timeout", "comm_log_sync_timeout", "comm_inactivity_timeout",
        "comm_lifestyle_reset", "comm_debug_port",
    )),
    *(NotRead(key, *_NO_CAMERA, "2026-12-12") for key in (
        "wl_image_brightness", "wl_image_contrast", "wl_detection_range",
        "wl_detection_sensitivity", "wl_camera_toggles", "wl_shock_sensitivity",
    )),
)
_NOT_READ_KEYS = {n.key for n in NOT_READ_SETTINGS}

ALL_SETTINGS: tuple[Setting, ...] = (
    *_BASE_CATALOG, *PARTITION_SETTINGS, *SYSTEM_SETTINGS, *PGM_SETTINGS, *DEVICE_SETTINGS,
    *COMMS_SETTINGS, *USER_SETTINGS, *SCHEDULE_SETTINGS, *MORE_SETTINGS,
)
CATALOG: tuple[Setting, ...] = tuple(s for s in ALL_SETTINGS if s.key not in _NOT_READ_KEYS)


def settings_for(area: str) -> list[Setting]:
    return [s for s in CATALOG if s.area == area]


# --------------------------------------------------------------------------
# Hidden settings: read from the panel, but not shown on the DSC Panel page
# and not stored in snapshots, for the device kinds named here. Each entry
# says why and on what evidence, so it can be revisited and put back by
# deleting the entry. Listed in docs/e7-panel-maintenance.md as well.
# --------------------------------------------------------------------------


def _is_wireless_door_contact(values: Mapping[str, Any]) -> bool:
    """Wireless device options [804][zone][001] option 2 (Reed Switch) on."""
    options = (values.get("wl_device_options") or {}).get("value") or []
    return 2 in options


def _is_wireless_motion_sensor(values: Mapping[str, Any]) -> bool:
    """A wireless device (options answered) without Reed Switch: the PG PIRs here."""
    options = (values.get("wl_device_options") or {}).get("value")
    return options is not None and 2 not in options


DEVICE_KINDS: dict[str, tuple[str, Callable[[Mapping[str, Any]], bool]]] = {
    "wireless_door_contact": (
        "Wireless door/window contact (Reed Switch on)", _is_wireless_door_contact,
    ),
    "wireless_motion_sensor": (
        "Wireless motion sensor (no Reed Switch)", _is_wireless_motion_sensor,
    ),
}


@dataclass(frozen=True)
class HiddenSetting:
    """A catalog setting hidden for one device kind."""

    key: str          # Setting.key
    applies_to: str   # DEVICE_KINDS key
    reason: str
    evidence: str
    since: str        # date decided (YYYY-MM-DD)


HIDDEN_SETTINGS: tuple[HiddenSetting, ...] = (
    HiddenSetting(
        key="wl_event_counter",
        applies_to="wireless_door_contact",
        reason="Event counter is a motion-sensor (PIR) setting; on a door contact "
               "[016] has no known meaning.",
        evidence="2026-12-12: zone 2 (door) stayed 02 through 5 opens/closes; "
                 "zone 3 (door) read 03, once 0c, then 03 again with no keypad change.",
        since="2026-12-12",
    ),
    HiddenSetting(
        key="wl_zone_eol",
        applies_to="wireless_motion_sensor",
        reason="External input wiring is for contacts with an external terminal; a PIR "
               "has none.",
        evidence="2026-12-12 full read: every PIR answered 01 (Single EOL).",
        since="2026-12-12",
    ),
)


def hidden_keys(area: str, values: Mapping[str, Any]) -> list[str]:
    """Keys of ``area`` hidden for this item, given its decoded values."""
    keys = {s.key for s in settings_for(area)}
    return [
        h.key for h in HIDDEN_SETTINGS
        if h.key in keys and DEVICE_KINDS[h.applies_to][1](values)
    ]


def reads_for(area: str, item: int) -> list[tuple[tuple[int, ...], int]]:
    """Unique (address, count) reads needed for one item of an area."""
    seen: list[tuple[tuple[int, ...], int]] = []
    for setting in settings_for(area):
        read = setting.read(item)
        if read not in seen:
            seen.append(read)
    return seen
