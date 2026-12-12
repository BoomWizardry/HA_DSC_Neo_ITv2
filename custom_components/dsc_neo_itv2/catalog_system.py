"""System-wide settings: system area times, lockout, options [013]-[025], authentication, battery.

Read-only: nothing here writes. Every entry is ``verified=False`` until it
is checked against the keypad on the reference system. Extracted from the
Neo Reference Manual V1.35 ("RM") and the installation guide worksheets.
"""
from __future__ import annotations

from .catalog_types import PARTITION_BITS, Setting

# [013]-[025] System Options 1-13, option N = bit N-1 (RM V1.35 names; IG differs, see notes).
SYSTEM_OPTION_BITS: dict[int, dict[int, str]] = {
    13: {1: "NC Loop/EOL", 2: "DEOL/SEOL", 3: "Show All Troubles When Armed",
         4: "Tamper/Faults Not Shown Open", 5: "Auto-Arm Schedule in [*][6]",
         6: "Audible Exit Fault", 7: "Event Buffer Follows Swinger",
         8: "Temporal Three Fire Signal"},
    14: {1: "Bell Squawk", 2: "Squawk on Auto-Arm", 3: "Squawk on Exit",
         4: "Squawk on Entry", 5: "Squawk on Trouble", 6: "Not Used",
         7: "Exit Delay Termination", 8: "Fire Bell Continues"},
    15: {1: "[F] Key Enabled", 2: "[P] Key Annunciation", 3: "Quick Exit",
         4: "Quick Arming/Function Key", 5: "Not Used",
         6: "Master Code Not User Changeable", 7: "TLM Enable", 8: "TLM Audible When Armed"},
    16: {1: "AC Trouble Display", 2: "AC Trouble Light Flashes", 3: "Keypad Blanking",
         4: "Blanking Requires Code", 5: "Keypad Backlighting", 6: "Power Save Mode",
         7: "Bypass Display When Armed", 8: "Keypad Tampers Enabled"},
    17: {1: "Chime on Opening", 2: "Chime on Closing", 3: "RF Jam Trouble Beeps",
         4: "Multi-Hit", 5: "Late to Close", 6: "Daylight Savings Time",
         7: "Silence Chime in Quick Exit", 8: "Squawk on Away Arm/Disarm Only"},
    18: {1: "Test Transmission Exception", 2: "Real-Time Bypass Reporting",
         3: "Armed PGM at End of Exit Delay", 4: "Not Used", 5: "Keypad Buzzer Follows Bell",
         6: "Not Used", 7: "Exit Delay Restart", 8: "AC Fail Trouble Beeps"},
    19: {1: "Audible Wireless Zone Fault", 2: "Latching Troubles", 3: "Not Used",
         4: "R-Button", 5: "Audible Bus Fault", 6: "Duress Codes",
         7: "Temperature in Celsius", 8: "Reset After Zone Activation"},
    20: {1: "Tag Only During Entry Delay", 2: "EU Entry Procedure",
         3: "[*][8] Access While Armed", 4: "Remote Reset", 5: "Engineer's Reset",
         6: "Keyswitch Disarm Only in Entry", 7: "Installer Access Needs User",
         8: "Troubles Inhibit Arming"},
    21: {1: "Trouble Display", 2: "Blanking While Armed", 3: "Auto-Arming Bypass",
         4: "Ready Display", 5: "PGM Blanking", 6: "Armed Display",
         7: "Open Zones Cancel Arming", 8: "Audible Exit for Stay Arm"},
    22: {1: "[F] Key Option", 2: "Not Used", 3: "Not Used", 4: "Test Counter in Hours",
         5: "Away to Stay Toggle", 6: "2-Way Audio Full Duration",
         7: "Trouble Beeps Silent", 8: "Keyswitch Arms in Away"},
    23: {1: "Ready LED Flash for Force Arm", 2: "Not Used", 3: "Tamper/Fault Detection",
         4: "Code Required for [*][1]", 5: "Code Required for [*][2]",
         6: "Code Required for [*][3]", 7: "Code Required for [*][4]",
         8: "[*][6] for All User Codes"},
    24: {1: "50 Hz AC (off = 60 Hz)", 2: "Crystal Timebase", 3: "AC/DC Inhibits Arming",
         4: "Tampers Inhibit Arming", 5: "Real-Time Clock Request", 6: "Not Used",
         7: "Brownout Detection", 8: "DLS Disconnect"},
    25: {1: "European Dial", 2: "Force Dial", 3: "Test Counter in Minutes", 4: "Not Used",
         5: "ID Tone", 6: "ID Tone 2100 Hz", 7: "1-Hour DLS Window", 8: "FTC Audible Bell"},
}

SYSTEM_OPTION_HELP: dict[int, str] = {
    13: "Zone wiring mode and trouble/tamper display.",
    14: "Siren squawks for arming, exit, entry and trouble; fire bell behaviour.",
    15: "Keypad emergency keys, quick exit/arm, master code and phone line monitor.",
    16: "AC trouble display and keypad blanking, backlight and tamper.",
    17: "Door chime, RF jam beeps, multi-hit, late to close and daylight saving.",
    18: "Test transmissions, bypass reporting, status PGMs and keypad buzzer.",
    19: "Wireless/bus fault sirens, latching troubles, duress, temperature unit.",
    20: "Entry procedure, installer access and reset/arming restrictions.",
    21: "What the keypad still shows while blanked; auto-arm bypass, open zones.",
    22: "[F] key, test counter unit, away/stay toggle, 2-way audio, trouble beeps.",
    23: "Ready LED for force arm, tamper/fault verification, codes for [*] menus.",
    24: "Mains frequency, timebase, arming inhibits, clock request, DLS disconnect.",
    25: "Phone dialler options, test counter in minutes, DLS window, FTC bell.",
}

USER_AUTH_CHOICES: dict[int, str] = {
    1: "User Code or Proximity Tag",
    2: "User Code and Proximity Tag",
}

ACCESS_CODE_DIGIT_CHOICES: dict[int, str] = {
    0: "4-Digit Access Codes",
    1: "6-Digit Access Codes",
    2: "8-Digit Access Codes",
}

BURGLARY_VERIFICATION_CHOICES: dict[int, str] = {
    1: "Police Code (timer in minutes)",
    2: "Cross Zoning (timer in seconds)",
    3: "Sequential Detection (timer in minutes)",
}


SYSTEM_SETTINGS: tuple[Setting, ...] = (
    # --- System times, system area (item 1): one block read of 6 bytes ---
    *(
        Setting(name, title, "system_times", lambda _i: (5, 0), "number",
                read_count=6, offset=i, minimum=lo, maximum=255, unit=unit,
                source="RM [005][000]", help=help_text)
        for i, (name, title, lo, unit, help_text) in enumerate((
            ("bell_cutoff", "Bell cutoff", 1, "min",
             "How long sirens sound after an alarm."),
            ("bell_delay", "Bell delay", 0, "min",
             "Siren start is held back after a zone alarm; 0 = off."),
            ("burglary_verification_timer", "Burglary verification timer", 0, None,
             "Window for a second zone to verify a burglary (unit set by [042])."),
            ("holdup_verification_timer", "Hold-up verification timer", 0, "h",
             "Window for more hold-up alarms to make a verified hold-up; 0 = off."),
            ("zone_loop_response", "Zone loop response", 5, "x10 ms",
             "Normal response time of hardwired zone loops."),
            ("clock_adjust", "Automatic clock adjust", 0, "s",
             "Length of the day's last minute; 60 = no correction."),
        ))
    ),
    Setting("bell_delay_partitions", "Bell delay partitions", "system_times",
            lambda _i: (5, 900), "bits", bits=PARTITION_BITS,
            source="RM [005][900]", help="Partitions on which the bell delay applies."),
    # --- System (item 1): lockout, options, authentication, battery ---------
    *(
        Setting(name, title, "system", lambda _i: (12,), "number",
                read_count=4, offset=i, minimum=lo, maximum=255, unit=unit,
                source="RM [012]", help=help_text)
        for i, (name, title, lo, unit, help_text) in enumerate((
            ("keypad_lockout_attempts", "Keypad lockout attempts", 0, None,
             "Wrong codes at a keypad before it locks; 0 = off."),
            ("keypad_lockout_duration", "Keypad lockout duration", 0, "min",
             "How long a keypad stays locked."),
            ("remote_lockout_attempts", "Remote lockout attempts", 3, None,
             "Wrong codes via DLS/SMS before remote access locks."),
            ("remote_lockout_duration", "Remote lockout duration", 0, "min",
             "How long remote access stays locked; 0 = off."),
        ))
    ),
    *(
        Setting(f"system_option_{s - 12}", f"System option {s - 12} [{s:03d}]", "system",
                (lambda _i, s=s: (s,)), "bits", bits=SYSTEM_OPTION_BITS[s],
                source=f"RM [{s:03d}]", help=SYSTEM_OPTION_HELP[s])
        for s in range(13, 26)
    ),
    Setting("user_authentication", "User authentication", "system",
            lambda _i: (40,), "choice", choices=USER_AUTH_CHOICES,
            source="RM [040]", help="Whether users need a code, a tag, or both."),
    Setting("access_code_digits", "Access code digits", "system",
            lambda _i: (41,), "choice", choices=ACCESS_CODE_DIGIT_CHOICES,
            source="RM [041]", help="Length of all access codes on the panel."),
    Setting("burglary_verified_counter", "Burglary verified counter", "system",
            lambda _i: (42,), "number", read_count=3, offset=0,
            source="RM [042]", help="Zone trips needed to verify a burglary."),
    Setting("holdup_verified_counter", "Hold-up verified counter", "system",
            lambda _i: (42,), "number", read_count=3, offset=1,
            source="RM [042]", help="Hold-up alarms needed within the hold-up window."),
    Setting("burglary_verification_mode", "Burglary verification mode", "system",
            lambda _i: (42,), "choice", read_count=3, offset=2,
            choices=BURGLARY_VERIFICATION_CHOICES, digits=3,
            source="RM [042]", help="How burglary verification works and its timer unit."),
    Setting("battery_panel", "Panel battery charge", "system",
            lambda _i: (982, 0), "bits", bits={1: "High Charge Current (700 mA)"},
            source="RM [982][000]", help="Panel charges its battery at 700 mA instead of 400."),
    Setting("battery_hsm2204", "HSM2204 battery charge", "system",
            lambda _i: (982, 10), "bits",
            bits={n: f"HSM2204 {n} High Charge" for n in range(1, 5)},
            source="RM [982][010]", help="High charge current per high-current output module."),
    Setting("battery_hsm2300", "HSM2300 battery charge", "system",
            lambda _i: (982, 20), "bits",
            bits={n: f"HSM2300 {n} High Charge" for n in range(1, 5)},
            source="RM [982][020]", help="High charge current per 1A power supply module."),
)
