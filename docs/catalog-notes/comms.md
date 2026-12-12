> Extraction notes for the catalog (E7 phase 1d, 2026-12-12), kept for the one-by-one review: defaults, manual line numbers (`rm135.txt` = text of the Neo Reference Manual V1.35), uncertainties and excluded sections. The Python blocks are now in `custom_components/dsc_neo_itv2/catalog_*.py`; nothing here is verified at the keypad yet.

# Catalog group: COMMUNICATIONS + DLS (read-only proposal)

Sources: `rm135.txt` (RM V1.35, descriptions lines 7056-8240, worksheets 10985-11830),
`ig.txt` (installation guide worksheets with defaults, lines 8292-8700), older RM
`manuals2/HS2016-2032-2064-2128_RM_EN_V1-1_R002.txt` (worksheet 8087, template table 10743).
"R" in the IG worksheet = factory ON, "o" = OFF.

Every section here holds monitoring / communication behaviour. None of it is needed by the
integration, and a wrong change can stop the panel reporting to a monitoring station or open a
DLS path. So **all five areas are LOCKED** (shown only, never offered for change in phase 2).

## 1. Area proposal

| Area key | Sidebar title | MDI icon | One item is | Items listed | Locked |
|---|---|---|---|---|---|
| `receivers` | Receivers | `mdi:transit-connection-variant` | one central-station receiver | fixed 1-4 | LOCKED |
| `event_reporting` | Event reporting | `mdi:bullhorn-outline` | the whole system | fixed: item 1 only | LOCKED |
| `zone_reporting` | Zone reporting | `mdi:message-alert-outline` | one zone | same list as the `zones` area (assigned zones) | LOCKED |
| `comm_options` | Communicator | `mdi:phone-settings-outline` | the whole system | fixed: item 1 only | LOCKED |
| `dls` | DLS / SA | `mdi:download-network-outline` | the whole system | fixed: item 1 only | LOCKED |

Notes on the split:
- `receivers` holds the two per-receiver sections ([300][r] path, [350][r] format):
  address = `(300, r)` / `(350, r)`, r = 1-4.
- Per-receiver *masks* that live in one system byte ([309], [384], [385]) stay in system
  areas (`event_reporting` / `comm_options`) as bit settings with options "Receiver 1..4";
  splitting a byte across receiver items would need a new kind for no gain.
- `zone_reporting` is per zone ([307][zone], zone 1-128, address `(307, z)`). It could be a
  setting in the existing `zones` area instead, but `zones` is not locked; a separate locked
  area keeps the lock rule per area. Alternative: add `zone_reporting` to `zones` and add a
  per-setting lock later. Caller decides.
- If five areas is too many for the sidebar: merge `event_reporting` + `comm_options` into one
  `reporting` area (item 1), and `receivers` into it as 8 system settings with a generator over
  r (keys `rcv{r}_path`, `rcv{r}_format`). The Python block below uses the five-area layout.
- Add all five keys to `PAGE_AREAS` and to `LOCKED_AREAS`; do not add them to `AREAS` if `AREAS`
  means "offered for change".

## 2. Python block

New kind needed: **`hhmm`** (marked in the block, used for [377][004], [410][003], [410][007]).
See Section 4, U3. Everything else uses existing kinds.

```python
# --- Communications (RM [300]-[385]) and DLS (RM [401]-[410]) -------------
COMM_PATH_CHOICES: dict[int, str] = {
    1: "Phone Line (PSTN)",
    2: "Alt Comm Auto Routing",
    3: "Alt Comm Receiver 1 (IP 1)",
    4: "Alt Comm Receiver 2 (IP 2)",
    5: "Alt Comm Receiver 3 (Cellular 1)",
    6: "Alt Comm Receiver 4 (Cellular 2)",
}

COMM_FORMAT_CHOICES: dict[int, str] = {
    3: "DTMF Contact ID",
    4: "SIA FSK",
}

RECEIVER_BITS: dict[int, str] = {n: f"Receiver {n}" for n in range(1, 5)}

ZONE_REPORTING_BITS: dict[int, str] = {
    1: "Alarm",
    2: "Alarm Restore",
    3: "Tamper",
    4: "Tamper Restore",
    5: "Fault",
    6: "Fault Restore",
}

# [308] Event reporting: subsection -> (key suffix, title, {option: name}).
# Options not listed are "not used" in RM V1.35.
EVENT_REPORTING: tuple[tuple[int, str, str, dict[int, str]], ...] = (
    (1, "misc_alarm_1", "Misc alarms 1", {
        1: "Duress Alarm", 2: "Opening After Alarm", 3: "Recent Closing",
        4: "Zone Exp. Superv. Alarm", 5: "Zone Exp. Superv. Restore",
        6: "Burglary Verified", 7: "Burglary Not Verified", 8: "Alarm Cancel",
    }),
    (2, "misc_alarm_2", "Misc alarms 2", {1: "Holdup Verified"}),
    (11, "priority_alarms", "Priority alarms", {
        1: "[F] Fire Alarm", 2: "[F] Fire Restore", 3: "[M] Medical Alarm",
        4: "[M] Medical Restore", 5: "[P] Panic Alarm", 6: "[P] Panic Restore",
        7: "Aux Input Alarm", 8: "Aux Input Restore",
    }),
    (21, "fire_alarms", "Fire alarms", {3: "PGM2 2-Wire Alarm", 4: "PGM2 2-Wire Restore"}),
    (101, "tamper_events", "Tamper events", {
        3: "Module Tamper", 4: "Module Tamper Restore", 5: "Keypad Lockout",
        7: "Remote Lockout",
    }),
    (201, "open_close_1", "Open/close 1", {
        1: "User Closing", 2: "User Opening", 5: "Special Closing", 6: "Special Opening",
        7: "Keyswitch Opening", 8: "Keyswitch Closing",
    }),
    (202, "open_close_2", "Open/close 2", {
        1: "Automatic Closing", 2: "Automatic Disarm", 3: "Auto Arm Cancel/Postpone",
    }),
    (211, "misc_open_close", "Misc open/close", {
        1: "Late to Close", 2: "Late to Open", 5: "Exit Fault",
    }),
    (221, "bypass_events", "Bypass events", {
        1: "Auto Zone Bypass", 2: "Auto Zone Unbypass", 3: "Partial Closing",
    }),
    (301, "panel_events_1", "Panel events 1", {
        1: "AC Fail Trouble", 2: "AC Fail Restore", 3: "Low Battery Trouble",
        4: "Low Battery Restore", 5: "Battery Absent", 6: "Battery Absent Restore",
    }),
    (302, "panel_events_2", "Panel events 2", {
        1: "Bell Circuit Trouble", 2: "Bell Circuit Restore", 3: "Phone Line Trouble",
        4: "Phone Line Restore", 5: "Aux Trouble", 6: "Aux Restore",
    }),
    (305, "panel_events_5", "Panel events 5", {
        3: "PGM2 2-Wire Trouble", 4: "PGM2 2-Wire Restore",
    }),
    (311, "maint_events_1", "Maintenance 1", {
        1: "RF Jam Trouble", 2: "RF Jam Restore", 3: "Fire Trouble", 4: "Fire Restore",
        5: "Cold Start", 6: "Delinquency", 7: "Self Test Trouble", 8: "Self Test Restore",
    }),
    (312, "maint_events_2", "Maintenance 2", {
        1: "Installer Lead In", 2: "Installer Lead Out", 3: "DLS Lead In",
        4: "DLS Lead Out", 5: "SA Lead In", 6: "SA Lead Out", 7: "Event Buffer 75% Full",
    }),
    (313, "maint_events_3", "Maintenance 3", {
        1: "FW Update Begin", 2: "FW Update Successful", 3: "FW Update Fail",
    }),
    (314, "maint_events_4", "Maintenance 4", {
        1: "Gas Trouble", 2: "Gas Restore", 3: "Heat Trouble", 4: "Heat Restore",
        5: "Freeze Trouble", 6: "Freeze Restore", 7: "Probe Disconnected",
        8: "Probe Restore",
    }),
    (321, "receiver_events", "Receiver events", {
        2: "Receiver 1 FTC Restore", 4: "Receiver 2 FTC Restore",
        6: "Receiver 3 FTC Restore", 8: "Receiver 4 FTC Restore",
    }),
    (331, "module_events_1", "Module events 1", {
        1: "AC Trouble", 2: "AC Restore", 3: "Battery Trouble", 4: "Battery Restore",
        5: "Battery Absent", 6: "Battery Absent Restore",
    }),
    (332, "module_events_2", "Module events 2", {
        1: "Low Voltage Trouble", 2: "Low Voltage Restore", 3: "Supervisory Trouble",
        4: "Supervisory Restore", 5: "Aux Trouble", 6: "Aux Restore",
    }),
    (335, "module_events_5", "Module events 5", {1: "Output 1 Fault", 2: "Output 1 Restore"}),
    (351, "alt_comm_1", "Alt comm 1", {
        1: "Comm Fault", 2: "Comm Fault Restore", 7: "Radio/SIM Failure",
        8: "Radio/SIM Restore",
    }),
    (352, "alt_comm_2", "Alt comm 2", {
        1: "Network Fault", 2: "Network Restore", 5: "Ethernet Trouble",
        6: "Ethernet Restore",
    }),
    (354, "alt_comm_4", "Alt comm receivers", {
        1: "Rcv 1 Trouble", 2: "Rcv 1 Restore", 3: "Rcv 2 Trouble", 4: "Rcv 2 Restore",
        5: "Rcv 3 Trouble", 6: "Rcv 3 Restore", 7: "Rcv 4 Trouble", 8: "Rcv 4 Restore",
    }),
    (355, "alt_comm_5", "Alt comm supervision", {
        1: "Rcv 1 Superv. Fail", 2: "Rcv 1 Superv. Restore",
        3: "Rcv 2 Superv. Fail", 4: "Rcv 2 Superv. Restore",
        5: "Rcv 3 Superv. Fail", 6: "Rcv 3 Superv. Restore",
        7: "Rcv 4 Superv. Fail", 8: "Rcv 4 Superv. Restore",
    }),
    (361, "wireless_events", "Wireless devices", {
        1: "Device AC Fail", 2: "Device AC Restore", 3: "Device Low Battery",
        4: "Device Battery Restore", 5: "Device Fault", 6: "Device Fault Restore",
    }),
    (401, "test_events", "System test events", {
        1: "Walk Test Start", 2: "Walk Test End", 3: "Periodic Test",
        4: "Periodic Test w/ Trouble", 5: "System Test",
    }),
)

COMM_OPTION_1_BITS: dict[int, str] = {
    1: "Communications Enabled",
    2: "Restore on Bell Timeout",
    3: "Pulse Dialing",
    4: "Pulse Dial after 5th Attempt",
    5: "Parallel Communications",
    6: "Alternate Dial",
    7: "Reduced Dialing Attempts",
    8: "Activity Delinquency",
}

COMM_OPTION_2_BITS: dict[int, str] = {
    1: "Keypad Ringback",
    2: "Bell Ringback",
    4: "Closing Confirmation",
    8: "Communications Priority",
}

COMM_OPTION_3_BITS: dict[int, str] = {
    2: "Walk Test Communication",
    4: "Call Waiting Cancel",
    5: "Alternate Communicator",
    6: "AC Fail Delay in Hours",
    8: "Tamper Limit",
}

COMM_OPTION_4_BITS: dict[int, str] = {
    1: "Phone Number Account Code",
    2: "6-Digit Account Code",
    5: "Communicate FTC Events",
}

COMM_BACKUP_BITS: dict[int, str] = {
    2: "Receiver 2 backs up 1",
    3: "Receiver 3 backs up 2",
    4: "Receiver 4 backs up 3",
}

DLS_OPTION_BITS: dict[int, str] = {
    1: "Double Call",
    2: "User Enables DLS",
    3: "DLS Callback",
    4: "User Call-Up",
    6: "Panel Call-Up 300 Baud",
    7: "Alt Comm DLS",
}

AUTO_DLS_BITS: dict[int, str] = {
    1: "Periodic DLS",
    3: "DLS on Buffer 75% Full",
    8: "DLS on Programming Change",
}


# Entries for CATALOG (keypad order) -------------------------------------
    # --- Receivers (item = receiver 1-4): shown only, never writable -----
    Setting("rcv_path", "Communication path", "receivers", lambda r: (300, r), "choice",
            choices=COMM_PATH_CHOICES, source="RM [300]",
            help="Which route the panel uses to reach this receiver."),
    Setting("rcv_format", "Reporting format", "receivers", lambda r: (350, r), "choice",
            choices=COMM_FORMAT_CHOICES, source="RM [350]",
            help="Signal format the panel sends to this receiver."),
    # --- Zone reporting (item = zone 1-128): shown only -------------------
    Setting("zone_reporting", "Reported events", "zone_reporting", lambda z: (307, z),
            "bits", bits=ZONE_REPORTING_BITS, source="RM [307]",
            help="Which events of this zone are sent to the monitoring station."),
    # --- Event reporting (item 1 = system): one toggle byte per subsection --
    *(
        Setting(f"evt_{name}", title, "event_reporting", (lambda _i, s=sub: (308, s)),
                "bits", bits=bits, source=f"RM [308][{sub:03d}]",
                help="Which of these system events are reported.")
        for sub, name, title, bits in EVENT_REPORTING
    ),
    Setting("call_dir_maintenance", "Maintenance call direction", "event_reporting",
            lambda _i: (309, 1), "bits", bits=RECEIVER_BITS, source="RM [309][001]",
            help="Receivers that get trouble and restore events."),
    Setting("call_dir_test", "Test call direction", "event_reporting",
            lambda _i: (309, 2), "bits", bits=RECEIVER_BITS, source="RM [309][002]",
            help="Receivers that get test transmissions."),
    # --- Communicator options (item 1 = system) -----------------------------
    # [377][001] swinger shutdown: one block read of 3 values.
    *(
        Setting(name, title, "comm_options", lambda _i: (377, 1), "number",
                read_count=3, offset=i, maximum=14, unit="attempts",
                source="RM [377][001]", help=help_text)
        for i, (name, title, help_text) in enumerate((
            ("swinger_alarms", "Swinger limit alarms",
             "Alarm/restore reports per zone before that zone stops reporting."),
            ("swinger_tampers", "Swinger limit tampers",
             "Repeats of one tamper event before it stops reporting."),
            ("swinger_maintenance", "Swinger limit troubles",
             "Repeats of one trouble event before it stops reporting."),
        ))
    ),
    # [377][002] communication delays: one block read of 6 values.
    *(
        Setting(name, title, "comm_options", lambda _i: (377, 2), "number",
                read_count=6, offset=i, unit=unit, source="RM [377][002]", help=help_text)
        for i, (name, title, unit, help_text) in enumerate((
            ("comm_tx_delay", "Transmission delay", "s",
             "Wait before an alarm on a delayed zone is sent."),
            ("comm_ac_fail_delay", "AC fail report delay", "min/h",
             "Wait before a mains failure is sent; hours if [382] option 6 is on."),
            ("comm_tlm_delay", "Phone line trouble delay", "checks",
             "Failed 3-second line checks before a phone line trouble."),
            ("comm_wl_low_batt_delay", "Wireless low battery delay", "days",
             "Wait before a wireless low battery is sent."),
            ("comm_delinquency_delay", "Delinquency delay", "days/h",
             "Time without arming (days) or activity (hours) before a report."),
            ("comm_cancel_window", "Cancel window", "min",
             "Time after an alarm report in which a code entry sends a cancel."),
        ))
    ),
    Setting("test_cycle", "Test transmission cycle", "comm_options",
            lambda _i: (377, 3), "number", unit="d/h/min", source="RM [377][003]",
            help="Interval between periodic test reports; unit set by [022]/[025]."),
    Setting("test_time", "Test transmission time", "comm_options",
            lambda _i: (377, 4), "hhmm", size=2, read_count=2,  # NEW KIND, see notes
            source="RM [377][004]",
            help="Time of day of the periodic test; 99:99 means not used."),
    *(
        Setting(name, title, "comm_options", (lambda _i, s=sub: (377, s)), "number",
                minimum=lo, unit=unit, source=f"RM [377][{sub:03d}]", help=help_text)
        for sub, name, title, lo, unit, help_text in (
            (11, "max_dial_attempts", "Max dialing attempts", 2, "attempts",
             "Dialing attempts per phone number."),
            (12, "pstn_retry_delay", "Delay between PSTN tries", 0, "s",
             "Pause before the next phone call attempt."),
            (13, "force_dial_delay", "Delay before force dial", 1, "s",
             "Wait between the first attempt and the forced dial."),
            (14, "handshake_wait", "Wait for handshake", 1, "s",
             "Time to wait for the receiver to answer after dialing."),
            (15, "ip_ack_wait", "IP/cellular ack wait", 1, "s",
             "Time to wait for a receiver acknowledge over IP or cellular."),
            (16, "ip_fault_checks", "IP/cellular fault checks", 3, "checks",
             "Missed 3-second polls before a communicator trouble."),
        )
    ),
    Setting("comm_option_1", "Communicator options 1", "comm_options",
            lambda _i: (380,), "bits", bits=COMM_OPTION_1_BITS, source="RM [380]",
            help="Master enable and dialing behaviour."),
    Setting("comm_option_2", "Communicator options 2", "comm_options",
            lambda _i: (381,), "bits", bits=COMM_OPTION_2_BITS, source="RM [381]",
            help="Confirmation beeps/squawks and event priority."),
    Setting("comm_option_3", "Communicator options 3", "comm_options",
            lambda _i: (382,), "bits", bits=COMM_OPTION_3_BITS, source="RM [382]",
            help="Walk test reports, alternate communicator and tamper handling."),
    Setting("comm_option_4", "Communicator options 4", "comm_options",
            lambda _i: (383,), "bits", bits=COMM_OPTION_4_BITS, source="RM [383]",
            help="Account code handling and failure-to-communicate reports."),
    Setting("comm_backup", "Receiver backup", "comm_options",
            lambda _i: (384,), "bits", bits=COMM_BACKUP_BITS, source="RM [384]",
            help="Receivers used only when the one before fails."),
    Setting("audio_mask", "2-way audio receivers", "comm_options",
            lambda _i: (385,), "bits", bits=RECEIVER_BITS, source="RM [385]",
            help="Receivers allowed to open a talk/listen session."),
    # --- DLS / SA (item 1 = system): shown only ----------------------------
    Setting("dls_options", "DLS/SA options", "dls",
            lambda _i: (401,), "bits", bits=DLS_OPTION_BITS, source="RM [401]",
            help="How remote programming sessions may start."),
    Setting("dls_double_call_timer", "Double call timer", "dls",
            lambda _i: (405,), "number", unit="s", source="RM [405]",
            help="Max gap between the two calls of a double call."),
    Setting("dls_rings", "Rings to answer", "dls",
            lambda _i: (406,), "number", maximum=20, unit="rings", source="RM [406]",
            help="Rings before the panel answers a DLS call; 0 = off."),
    Setting("auto_dls_options", "Automatic DLS", "dls",
            lambda _i: (410, 1), "bits", bits=AUTO_DLS_BITS, source="RM [410][001]",
            help="Events that make the panel call the DLS computer itself."),
    Setting("periodic_dls_days", "Periodic DLS interval", "dls",
            lambda _i: (410, 2), "number", unit="days", source="RM [410][002]",
            help="Days between automatic DLS calls."),
    Setting("periodic_dls_time", "Periodic DLS time", "dls",
            lambda _i: (410, 3), "hhmm", size=2, read_count=2,  # NEW KIND
            source="RM [410][003]", help="Time of day of the automatic DLS call."),
    *(
        Setting(name, title, "dls", lambda _i: (410, 7), "hhmm", size=2,  # NEW KIND
                read_count=4, offset=off, source="RM [410][007]", help=help_text)
        for off, name, title, help_text in (
            (0, "dls_window_start", "Call window start", "Start of the user call-up window."),
            (2, "dls_window_end", "Call window end", "End of the user call-up window."),
        )
    ),
```

All entries leave `verified` at its default `False`. In the `*(... for ...)` generators the
lambdas that capture a loop variable bind it as a default argument (`s=sub`), as in the keypad
entries; the `(377, 1)`, `(377, 2)` and `(410, 7)` lambdas capture nothing, so no binding.

## 3. Per-setting table

Line numbers: RM = `rm135.txt`, IG = `ig.txt`, RM11 = older RM.

| Key | Section | Offset/size (read_count) | Kind | Default | Lines |
|---|---|---|---|---|---|
| rcv_path | [300][001]-[004] | 0/1 (1) | choice | 01 Phone Line, all 4 | RM 7056-7097, RM11 8087 |
| rcv_format | [350][001]-[004] | 0/1 (1) | choice | **conflict**: RM135 worksheet 03 CID; IG + RM11 "04 SIA (Default)" | RM 7653-7664, 11689-11694; IG 8562 |
| zone_reporting | [307][001]-[128] | 0/1 (1) | bits 1-6 | options 1-6 ON, 7-8 unused (`RRRRRRoo`) | RM 7137-7142, 11039; IG 8230-8290 |
| evt_misc_alarm_1 | [308][001] | 0/1 | bits | 1-8 ON | RM 7149-7190; IG 8292 |
| evt_misc_alarm_2 | [308][002] | 0/1 | bits | 1 ON | RM 7192-7198; IG 8292 |
| evt_priority_alarms | [308][011] | 0/1 | bits | 1-8 ON | RM 7200-7213 |
| evt_fire_alarms | [308][021] | 0/1 | bits | 3,4 ON | RM 7215-7219 |
| evt_tamper_events | [308][101] | 0/1 | bits | 3,4,5,7 ON | RM 7221-7232 |
| evt_open_close_1 | [308][201] | 0/1 | bits | 1,2,5,6 ON; 7,8 not in IG worksheet (unknown) | RM 7234-7245, 11303 |
| evt_open_close_2 | [308][202] | 0/1 | bits | 1,3 ON; 2 not in IG worksheet (unknown) | RM 7249-7261 |
| evt_misc_open_close | [308][211] | 0/1 | bits | 1,2,5 ON | RM 7263-7277 |
| evt_bypass_events | [308][221] | 0/1 | bits | 1,2,3 ON | RM 7279-7294 |
| evt_panel_events_1 | [308][301] | 0/1 | bits | 1-6 ON | RM 7297-7314 |
| evt_panel_events_2 | [308][302] | 0/1 | bits | 1-6 ON | RM 7317-7333 |
| evt_panel_events_5 | [308][305] | 0/1 | bits | 3,4 ON | RM 7335-7340 |
| evt_maint_events_1 | [308][311] | 0/1 | bits | 1-6 ON; 7,8 not in IG worksheet | RM 7342-7372 |
| evt_maint_events_2 | [308][312] | 0/1 | bits | NA: 1-7 ON; EN: 1-7 OFF | RM 7374-7405; IG 8385-8406 |
| evt_maint_events_3 | [308][313] | 0/1 | bits | 1-3 ON | RM 7407-7413 |
| evt_maint_events_4 | [308][314] | 0/1 | bits | 1-8 ON | RM 7415-7430 |
| evt_receiver_events | [308][321] | 0/1 | bits | 2,4,6,8 ON | RM 7432-7435 |
| evt_module_events_1 | [308][331] | 0/1 | bits | 1-6 ON | RM 7437-7450 |
| evt_module_events_2 | [308][332] | 0/1 | bits | 1-6 ON | RM 7452-7462 |
| evt_module_events_5 | [308][335] | 0/1 | bits | 1,2 ON | RM 7464-7469 |
| evt_alt_comm_1 | [308][351] | 0/1 | bits | 1,2,7,8 ON (3-6 not used) | RM 7471-7484 |
| evt_alt_comm_2 | [308][352] | 0/1 | bits | 1,2,5,6 ON | RM 7486-7493 |
| evt_alt_comm_4 | [308][354] | 0/1 | bits | 1-8 ON | RM 7495-7502 |
| evt_alt_comm_5 | [308][355] | 0/1 | bits | 1-8 ON | RM 7504-7512 |
| evt_wireless_events | [308][361] | 0/1 | bits | 1-6 ON | RM 7514-7526 |
| evt_test_events | [308][401] | 0/1 | bits | 1-5 ON | RM 7528-7567 |
| call_dir_maintenance | [309][001] | 0/1 | bits 1-4 | Receiver 1 ON | RM 7569-7585; IG 8480-8484 |
| call_dir_test | [309][002] | 0/1 | bits 1-4 | Receiver 1 ON | RM 7587-7592; IG 8480-8486 |
| swinger_alarms | [377][001] | 0/1 (3) | number 0-14 | 003 (CP-01 002) | RM 7666-7690, 11697-11705 |
| swinger_tampers | [377][001] | 1/1 (3) | number 0-14 | 003 assumed (worksheet gives one default) | RM 7692-7694 |
| swinger_maintenance | [377][001] | 2/1 (3) | number | 003 assumed | RM 7696-7699 |
| comm_tx_delay | [377][002] | 0/1 (6) | number s | 000 (CP-01 030) | RM 7701-7716 |
| comm_ac_fail_delay | [377][002] | 1/1 (6) | number min/h | 030 | RM 7718-7727 |
| comm_tlm_delay | [377][002] | 2/1 (6) | number checks | NA 010, EN 002 | RM 7729-7732; IG 8577 |
| comm_wl_low_batt_delay | [377][002] | 3/1 (6) | number days | 007 | RM 7734-7738 |
| comm_delinquency_delay | [377][002] | 4/1 (6) | number days/h | 030 (RM135 shows "030000": 030, other region 000?) | RM 7740-7745, 11722 |
| comm_cancel_window | [377][002] | 5/1 (6) | number min | 000 (CP-01 005) | RM 7747-7754 |
| test_cycle | [377][003] | 0/1 (1) | number | 030 (UL 007) | RM 7756-7762; RM 6825-6829 |
| test_time | [377][004] | 0/2 (2) | **hhmm (new)** | 99:99 = off (UL 04:45) | RM 7764-7776 |
| max_dial_attempts | [377][011] | 0/1 | number 2-5 | 005 | RM 7778-7782 |
| pstn_retry_delay | [377][012] | 0/1 | number s | 003 | RM 7784-7788 |
| force_dial_delay | [377][013] | 0/1 | number s | 020 | RM 7790-7794 |
| handshake_wait | [377][014] | 0/1 | number s | 040 (UL 45) | RM 7796-7802 |
| ip_ack_wait | [377][015] | 0/1 | number s | 060 | RM 7804-7807 |
| ip_fault_checks | [377][016] | 0/1 | number checks 3-255 | 010 | RM 7809-7814 |
| comm_option_1 | [380] | 0/1 | bits | 1 ON; 2-5, 7, 8 OFF; 6 NA OFF / EN ON | RM 7821-7917; IG 8597-8617 |
| comm_option_2 | [381] | 0/1 | bits | 1, 2, 4, 8 OFF | RM 7919-7964; IG 8619-8622 |
| comm_option_3 | [382] | 0/1 | bits | 2, 4, 5, 6, 8 OFF (5 must be ON on this panel for the TL280) | RM 7966-7998; IG 8622-8626 |
| comm_option_4 | [383] | 0/1 | bits | 1, 2, 5 OFF | RM 8000-8028; IG 8628-8630 |
| comm_backup | [384] | 0/1 | bits | 2 ON; 3, 4 OFF | RM 8030-8045; IG 8632-8634 |
| audio_mask | [385] | 0/1 | bits 1-4 | all OFF | RM 8047-8072; IG 8638-8642 |
| dls_options | [401] | 0/1 | bits | 2, 7 ON; 1, 3, 4, 6 OFF (RM135 worksheet "oR" at option 1) | RM 8103-8162; IG 8646-8660; RM 11807 |
| dls_double_call_timer | [405] | 0/1 | number s | 060 | RM 8190-8193; IG 8675 |
| dls_rings | [406] | 0/1 | number 0-20 | 000 | RM 8195-8202; IG 8679 |
| auto_dls_options | [410][001] | 0/1 | bits | 1, 3, 8 OFF | RM 8219-8250; IG 8689-8697 |
| periodic_dls_days | [410][002] | 0/1 | number days | 000 | RM 8252-8254; IG 8699 |
| periodic_dls_time | [410][003] | 0/2 (2) | **hhmm (new)** | 00:00 | RM 8256-8258; IG 8701 |
| dls_window_start | [410][007] | 0/2 (4) | **hhmm (new)** | 00:00 | RM 8262-8270; IG 8703-8706 |
| dls_window_end | [410][007] | 2/2 (4) | **hhmm (new)** | 00:00 | RM 8262-8270; IG 8703-8706 |

Total: 62 settings (2 receivers, 1 zone_reporting, 28 event_reporting, 23 comm_options,
8 dls).

## 4. Uncertainties

- **U1 Top-level addresses.** [380]-[385], [401], [405], [406] are top-level sections with no
  subsection, assumed to be `(380,)` etc. Same unproven rule as `(13,)` in the brief. Test one
  (e.g. `(380,)`, bit 1 should be ON on a monitored or TL280 panel) before trusting the rest.
- **U2 [377] block counts.** [377][001] = 3 values and [377][002] = 6 values in keypad order is
  read from the description order; not proven. If a count-3/count-6 read fails, try count 1
  per value (then the keypad shows them as separate prompts and the address may be
  `(377, 2, n)`).
- **U3 New kind `hhmm`.** [377][004], [410][003] and the two [410][007] times are 4-digit
  HH:MM entries (9999 allowed for "off" in [377][004]). Since 3-digit decimals arrive as plain
  binary, the guess is **2 bytes: HH, MM, each binary** (9999 -> `0x63 0x63`). The other
  possibility is BCD nibbles (9999 -> `0x99 0x99`, 13:30 -> `0x13 0x30`). The kind should show
  `HH:MM`, show "off" for 99:99, and show the raw hex next to it until verified. Until the kind
  exists, the existing decoder would treat `hhmm` like a 2-byte number (wrong value, no crash).
  [410][007] is assumed to be one read of 4 bytes (start, end); it could also be two
  subsections `(410, 7, 1)` / `(410, 7, 2)` as the IG worksheet labels "1 - start, 2 - end".
- **U4 [350] default conflict**: RM V1.35 worksheet says 03 (Contact ID) for all four
  receivers; the IG and the older RM say "04 SIA (Default)". The panel value decides.
- **U5 [401] option 1 default**: IG says OFF, RM V1.35 worksheet prints "oR" (looks like ON
  was added). Unclear.
- **U6 [308] option lists vary between manuals.** RM V1.35 adds [201] 7/8 (Keyswitch
  Opening/Closing, in that order, i.e. opening before closing, unlike options 1/2), [202] 2
  (Automatic Disarm) and [311] 7/8 (Self Test Trouble/Restore), which the IG worksheet does not
  list. Kept, since the panel is on a current firmware; defaults for these are unknown.
- **U7 [308] not-used options.** Bits not in a dict are not decoded. If the panel returns
  set bits there, they are hidden by the decoder (same behaviour as existing `bits` settings).
- **U8 Units that depend on other options.** Static `unit` strings are compromises:
  AC fail delay = minutes or hours ([382] option 6); delinquency = days or hours ([380]
  option 8); test cycle = days, hours ([022] option 4) or minutes ([025] option 3, RM 6825).
  A later version could compute the unit from the other values; for now the help text says it.
- **U9 [377][001] tamper/maintenance defaults**: the worksheet prints one default (003) for
  the section; whether it applies to all three values is assumed.
- **U10 [377][002] delinquency default** printed as "030000" in RM V1.35 (two regional
  defaults run together, probably 030 / 000); IG says 030.
- **U11 Region**: the panel is an HS2064 E (EN/international). Where NA and EN defaults differ
  ([308][312], [377][002] TLM delay, [380] option 6) the EN value is the likely factory value.
- **U12 Swinger maximum.** RM allows 000-014 for alarms and tampers but gives no limit for
  maintenance; `maximum=14` is set on all three (display only, no effect while locked).

## 5. Excluded

| Section | Reason |
|---|---|
| [301] Phone numbers 1-4 | secret/identifier (phone numbers), hard rule 1 |
| [304] Call waiting cancel string | excluded by task (dial string) |
| [310] Account codes (system + partitions) | identifier (account code), hard rule 1 |
| [311]-[318] Partition call directions | not in this group's list; harmless (receiver masks per partition, 3 subsections each, IG 8500-8560 defaults: alarm + tamper -> Rcv 1, open/close none). Could be added later as area "partition call directions", items = partitions 1-8, address `(310 + p, sub)` |
| [402] PSTN DLS phone number | phone number, hard rule 1 |
| [403] DLS access code | access code, hard rule 1 |
| [404] DLS/SA panel ID | identifier, hard rule 1 |
| [407] SA access code | access code, hard rule 1 |
| [560] Virtual inputs | not in this group |
| [012] lockout attempts (referenced by [403]/[407]) | not in this group |

No actions in this group: none of the listed sections triggers anything when entered
([*][6] user functions that start DLS/test calls are keypad commands, not installer sections).
