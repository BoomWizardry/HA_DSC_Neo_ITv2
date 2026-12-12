"""Communication settings (shown only): receivers, zone and event reporting, communicator options, DLS.

Read-only: nothing here writes. Every entry is ``verified=False`` until it
is checked against the keypad on the reference system. Extracted from the
Neo Reference Manual V1.35 ("RM") and the installation guide worksheets.
"""
from __future__ import annotations

from .catalog_types import Setting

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


COMMS_SETTINGS: tuple[Setting, ...] = (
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
)
