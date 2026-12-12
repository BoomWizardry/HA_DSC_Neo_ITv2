"""Keypad, wireless and TL280 settings beyond the first catalog entries.

Read-only: nothing here writes. Every entry is ``verified=False`` until it
is checked against the keypad on the reference system. Sources: Neo
Reference Manual V1.35 ("RM"), HS2LCD sheet, HSM2HOST worksheet, PG guide,
TL280 installation manual V5.5 (the panel's TL280 runs V05.03: some
sections may not answer).
"""
from __future__ import annotations

from .catalog_types import Setting

_OPTION_BITS: dict[int, str] = {n: f"Option {n}" for n in range(1, 9)}

# --- Keypads [861]-[876] (HS2LCD sheet, RM keypad worksheet) -------------
KEYPAD_PARTITION_CHOICES: dict[int, str] = {
    0: "Global", **{p: f"Partition {p}" for p in range(1, 9)},
}

KEYPAD_OPTIONS_1_BITS: dict[int, str] = {
    1: "[F] Fire Key",
    2: "[M] Medical Key",
    3: "[P] Panic Key",
    4: "Show Codes While Programming",
}

KEYPAD_OPTIONS_2_BITS: dict[int, str] = {
    1: "Local Clock",
    2: "24-Hour Clock",
    3: "Auto Alarm Memory Scroll",
    4: "Option 4 (future use)",
    5: "Power LED",
    6: "Power LED Shows AC",
    7: "Alarms Shown While Armed",
    8: "Auto-Scroll Open Zones",
}

KEYPAD_OPTIONS_3_BITS: dict[int, str] = {
    1: "Armed LED Power Save",
    2: "Status Shows Stay Only",
    3: "5th Terminal Is PGM Output",
    4: "Prox Tag Arms/Disarms",
    7: "Local Temperature Display",
    8: "Low Temperature Warning",
}

DOOR_CHIME_CHOICES: dict[int, str] = {
    0: "Disabled",
    1: "6 Beeps",
    2: "Bing Bong",
    3: "Ding Dong",
    4: "Alarm Tone",
    5: "Zone Name",
}

# --- Wireless zones [804][zone][sub]: device-type specific ---------------
WL_ZONE_EOL_CHOICES: dict[int, str] = {
    0: "Disabled",
    1: "Single EOL",
    2: "Normally Open",
    3: "Normally Closed",
    4: "Double EOL",
}

WL_IMAGE_LEVEL_CHOICES: dict[int, str] = {n: f"Level {n - 4:+d}" for n in range(1, 8)}

WL_SENSITIVITY_CHOICES: dict[int, str] = {1: "Low", 2: "Mid", 3: "High"}

WL_CAMERA_TOGGLE_BITS: dict[int, str] = {
    1: "Color",
    2: "High Resolution",
    3: "Low Quality",
    4: "Microphone",
    9: "AC Power",
}

# --- Wireless system [804][801]-[841] ------------------------------------
WL_RF_JAM_CHOICES: dict[int, str] = {
    0: "Disabled",
    1: "UL 20/20 (USA)",
    2: "EN 30/60 (Europe)",
    3: "Class 6 30/60 (UK)",
}

WL_SUPERVISION_CHOICES: dict[int, str] = {
    0: "Disabled",
    1: "After 1 hour",
    2: "After 2 hours",
    3: "After 4 hours",
    4: "After 8 hours",
    5: "After 12 hours",
    6: "After 24 hours",
}

WL_SYSTEM_OPTION_BITS: dict[int, str] = {
    1: "RF Delinquency Blocks Arming",
    2: "Missing/Jam Alarm When Away",
    3: "Wireless Tamper Reported",
    4: "200s Fire Supervision",
}

WL_VISUAL_VERIFICATION_CHOICES: dict[int, str] = {1: "Disabled", 2: "Enabled"}

WL_VIEW_WINDOW_CHOICES: dict[int, str] = {
    1: "Alarm + 5 min",
    2: "Alarm + 15 min",
    3: "Alarm + 1 hour",
}

WL_VIEW_OTHER_ALARMS_BITS: dict[int, str] = {
    1: "Fire Key",
    2: "Duress",
    3: "Medical Key",
    4: "Panic Key",
}

# --- Wireless sirens [804][551]-[566] ------------------------------------
PARTITION_BITS: dict[int, str] = {p: f"Partition {p}" for p in range(1, 9)}

SIREN_TOGGLE_BITS: dict[int, str] = {
    1: "Fire Alarm",
    2: "Gas/CO Alarm",
    3: "Burglary Alarm",
    4: "Flood Alarm",
    6: "Auto Temperature Alarm",
    7: "Activity LED",
    9: "AC Power",
    10: "Buzzer Notification",
    11: "Door Chime",
    12: "Trouble Beep",
}

SIREN_STROBE_CHOICES: dict[int, str] = {
    1: "Disabled", 2: "Timer Limited", 3: "Until Disarmed",
}
SIREN_BEEP_CHOICES: dict[int, str] = {
    1: "Disabled", 2: "Enabled", 3: "Disabled in Stay",
}
SIREN_SQUAWK_CHOICES: dict[int, str] = {
    1: "Disabled", 2: "Sounder Only", 3: "Strobe Only", 4: "Sounder + Strobe",
}
SIREN_VOLUME_CHOICES: dict[int, str] = {1: "Low", 2: "Medium", 3: "High"}

# --- Wireless keys [804][601]-[632] --------------------------------------
WL_KEY_BUTTON_CHOICES: dict[int, str] = {
    0: "Null",
    1: "Disarm",
    2: "Instant Stay Arm",
    3: "Stay Arm",
    4: "Away Arm",
    5: "No-Entry Arm",
    6: "Chime On/Off",
    7: "System Test",
    9: "Night Arm",
    12: "Global Stay Arm",
    13: "Global Away Arm",
    14: "Global Disarm",
    16: "Quick Exit",
    17: "Arm Interior",
    21: "Command Output 1",
    22: "Command Output 2",
    23: "Command Output 3",
    24: "Command Output 4",
    29: "Bypass Group Recall",
    33: "Bypass Recall",
    51: "[M] Key Alarm",
    52: "[P] Key Alarm",
}

WL_KEY_TOGGLE_BITS: dict[int, str] = {1: "Supervision"}

# --- TL280 [851] ---------------------------------------------------------
TL280_SYSTEM_BITS: dict[int, str] = {
    3: "Commercial Supervision",
    4: "Cellular Is Primary Path",
    6: "Remote Firmware Upgrade",
    7: "Alternate Test Transmissions",
    8: "Cellular Low Signal Trouble",
}

TL280_SYSTEM_2_BITS: dict[int, str] = {
    1: "IPv4 + IPv6",
    5: "Radio Not In Use",
    7: "DLS Over Cellular",
    8: "Network Trouble Suppression",
}

TL280_SYSTEM_3_BITS: dict[int, str] = {
    1: "2-Way Audio Over Cellular",
    2: "Visual Verification",
    3: "Video On Demand",
    4: "Receiver Group",
}

TL280_LANGUAGE_CHOICES: dict[int, str] = dict(enumerate((
    "English", "Spanish", "Portuguese", "French", "Italian", "Dutch", "Polish", "Czech",
    "Finnish", "German", "Swedish", "Norwegian", "Danish", "Hebrew", "Greek", "Turkish",
    "Not Used", "Croatian", "Hungarian", "Romanian", "Russian", "Bulgarian", "Latvian",
    "Lithuanian", "Ukrainian", "Slovakian", "Serbian", "Estonian", "Slovenian",
), start=1))

TL280_RECEIVER_CHOICES: dict[int, str] = {
    0: "None",
    1: "Ethernet Receiver 1",
    2: "Ethernet Receiver 2",
    3: "Cellular Receiver 1",
    4: "Cellular Receiver 2",
    0xFF: "None",
}

# Code = 4 * (offset + 12) + 1 (01 = UTC-12 ... 0x39 = UTC+2 SAST ... 0x69 = UTC+14).
_TZ_HOURS: tuple[float, ...] = (
    -12, -11, -10, -9.5, -9, -8, -7, -6, -5, -4.5, -4, -3.5, -3, -2, -1, 0, 1, 2, 3, 3.5,
    4, 4.5, 5, 5.5, 5.75, 6, 6.5, 7, 8, 8.25, 8.75, 9, 9.5, 10, 10.5, 11, 11.5, 12, 12.75,
    13, 14,
)
TL280_TIME_ZONE_CHOICES: dict[int, str] = {
    0: "Not set (default)",
    **{int(4 * (h + 12)) + 1: f"UTC{h:+g}" for h in _TZ_HOURS},
}

TL280_FORMAT_CHOICES: dict[int, str] = {3: "Contact ID", 4: "SIA"}

TL280_EVENT_CHOICES: dict[int, str] = {0x00: "Disabled", 0xFF: "Enabled"}

TL280_RECEIVER_BITS: dict[int, str] = {1: "Enabled", 2: "Supervised"}

TL280_COMMAND_BITS: dict[int, str] = {
    1: "SMS Notification",
    2: "Serial Port",
    3: "SMS Command and Control",
    4: "Interactive",
    5: "SMS Unicode",
    6: "Split Long SMS",
}

# Integration toggle options 2 / 3 (session 1 [425]/[426], session 2 [452]/[453]).
# Suggest using these for the existing comm_options / comm_notifications too
# (today _OPTION_BITS): [452] read "--3-5---" = Over Ethernet + Integration Protocol.
TL280_INTEGRATION_BITS: dict[int, str] = {
    1: "Over Serial Port",
    2: "Over Cellular",
    3: "Over Ethernet",
    4: "Type 2 Encryption",
    5: "Integration Protocol",
    6: "Interactive Protocol SMA",
    8: "Interactive Encryption SMA",
}

TL280_POLLING_BITS: dict[int, str] = {
    1: "UDP Polling",
    2: "TCP Polling",
    3: "Real-time Notification",
    4: "Notification Follows Poll",
}

TL280_NOTIFY_CONTROL_BITS: dict[int, str] = {
    1: "Alarm/Restore",
    2: "Tamper/Restore",
    3: "Arming/Disarming",
    4: "System Maintenance",
    5: "Test Transmission",
}

# (session, base): base = the session's access-code section; the other
# sections follow at fixed offsets (TL280 "[450]-[476] repeats [423]-[449]").
_TL280_SESSIONS: tuple[tuple[int, int], ...] = ((1, 423), (2, 450))


DEVICE_SETTINGS: tuple[Setting, ...] = (
    # --- Zones: door chime sound, stored per keypad (keypad 1 only) --------
    Setting("chime_sound_kp1", "Door chime sound (keypad 1)", "zones",
            lambda z: (861, 100 + z), "choice", choices=DOOR_CHIME_CHOICES,
            source="HS2LCD [861][101]-[228]",
            help="Chime keypad 1 plays when this zone opens with chime on."),

    # --- Wireless zones: device-type specific subsections ----------------
    Setting("wl_zone_eol", "External input wiring", "wireless",
            lambda z: (804, z, 2), "choice", choices=WL_ZONE_EOL_CHOICES,
            source="HSM2HOST [804][zone][002]",
            help="Loop type of the device's wired input terminal, if it has one."),
    Setting("wl_image_brightness", "Image brightness", "wireless",
            lambda z: (804, z, 4), "choice", choices=WL_IMAGE_LEVEL_CHOICES, digits=0,
            source="HSM2HOST [804][zone][004]",
            help="Picture brightness of a camera PIR."),
    Setting("wl_image_contrast", "Image contrast", "wireless",
            lambda z: (804, z, 5), "choice", choices=WL_IMAGE_LEVEL_CHOICES, digits=0,
            source="HSM2HOST [804][zone][005]",
            help="Picture contrast of a camera PIR."),
    Setting("wl_detection_range", "Detection range", "wireless",
            lambda z: (804, z, 6), "choice", choices=WL_SENSITIVITY_CHOICES,
            source="HSM2HOST [804][zone][006]",
            help="How far the detector reacts; only on devices that offer it."),
    Setting("wl_detection_sensitivity", "Detection sensitivity", "wireless",
            lambda z: (804, z, 7), "choice", choices=WL_SENSITIVITY_CHOICES,
            source="HSM2HOST [804][zone][007]",
            help="How easily the detector triggers; only on devices that offer it."),
    Setting("wl_camera_toggles", "Camera options", "wireless",
            lambda z: (804, z, 11), "bits", size=2, bits=WL_CAMERA_TOGGLE_BITS,
            source="HSM2HOST [804][zone][011]",
            help="Picture and audio options of a camera PIR."),
    Setting("wl_shock_sensitivity", "Shock sensitivity", "wireless",
            lambda z: (804, z, 18), "number", minimum=1, maximum=19,
            source="HSM2HOST [804][zone][018]",
            help="Trigger level of a shock sensor; higher is more sensitive."),

    # --- Keypads (item = keypad 1-16) ------------------------------------
    Setting("kp_partition", "Partition", "keypads",
            lambda n: (860 + n, 0), "choice", choices=KEYPAD_PARTITION_CHOICES,
            source="HS2LCD [861]-[876][000]",
            help="Partition this keypad controls; Global covers all of them."),
    Setting("kp_io", "P/Z terminal zone/output", "keypads",
            lambda n: (860 + n, 11), "number", minimum=0, maximum=128,
            source="HS2LCD [861]-[876][011]",
            help="Zone or PGM number given to the keypad's P/Z terminal; 0 = unused."),
    *(
        Setting(name, title, "keypads", lambda n: (860 + n, 12), "number",
                read_count=2, offset=i, minimum=0, maximum=99, unit=unit,
                source="RM [861]-[876][012]", help=help_text)
        for i, (name, title, unit, help_text) in enumerate((
            ("kp_pgm_pulse_min", "Local PGM pulse (min)", "min",
             "Minutes part of the keypad PGM pulse time."),
            ("kp_pgm_pulse_sec", "Local PGM pulse (s)", "s",
             "Seconds part of the keypad PGM pulse time."),
        ))
    ),
    Setting("kp_options_1", "Keypad options 1", "keypads",
            lambda n: (860 + n, 21), "bits", bits=KEYPAD_OPTIONS_1_BITS,
            source="HS2LCD [861]-[876][021]",
            help="Emergency keys and how codes show while programming."),
    Setting("kp_options_2", "Keypad options 2", "keypads",
            lambda n: (860 + n, 22), "bits", bits=KEYPAD_OPTIONS_2_BITS,
            source="HS2LCD [861]-[876][022]",
            help="Clock, scrolling and power LED behaviour."),
    Setting("kp_options_3", "Keypad options 3", "keypads",
            lambda n: (860 + n, 23), "bits", bits=KEYPAD_OPTIONS_3_BITS,
            source="HS2LCD [861]-[876][023]",
            help="Armed LED, status, 5th terminal, prox tag and temperature."),
    Setting("kp_message_duration", "Downloaded message clears", "keypads",
            lambda n: (860 + n, 31), "number", minimum=0, maximum=255,
            source="HS2LCD [861]-[876][031]",
            help="Times the downloaded message must be cleared; 0 = keep it."),
    Setting("kp_temp_indoor_zone", "Indoor temperature zone", "keypads",
            lambda n: (860 + n, 41), "number", minimum=0, maximum=128,
            source="HS2LCD [861]-[876][041]",
            help="Zone whose temperature shows as indoor; 0 = none."),
    Setting("kp_temp_outdoor_zone", "Outdoor temperature zone", "keypads",
            lambda n: (860 + n, 42), "number", minimum=0, maximum=128,
            source="HS2LCD [861]-[876][042]",
            help="Zone whose temperature shows as outdoor; 0 = none."),

    # --- Wireless system (item 1) ----------------------------------------
    Setting("wls_rf_jam", "RF jam detection", "wireless_system",
            lambda _i: (804, 801), "choice", choices=WL_RF_JAM_CHOICES,
            source="HSM2HOST [804][801]",
            help="When constant radio interference counts as jamming."),
    Setting("wls_supervision", "Supervision window", "wireless_system",
            lambda _i: (804, 802), "choice", choices=WL_SUPERVISION_CHOICES,
            source="HSM2HOST [804][802]",
            help="How long a device may stay silent before a trouble."),
    Setting("wls_options", "Wireless options", "wireless_system",
            lambda _i: (804, 810), "bits", bits=WL_SYSTEM_OPTION_BITS,
            source="HSM2HOST [804][810]",
            help="Arming block, away alarm, tamper and fire supervision rules."),
    Setting("wls_visual_verification", "Visual verification", "wireless_system",
            lambda _i: (804, 841, 1), "choice", choices=WL_VISUAL_VERIFICATION_CHOICES,
            source="HSM2HOST [804][841][001]",
            help="Whether alarms take pictures on camera PIRs."),
    Setting("wls_view_window", "Picture view window", "wireless_system",
            lambda _i: (804, 841, 2), "choice", choices=WL_VIEW_WINDOW_CHOICES,
            source="HSM2HOST [804][841][002]",
            help="How long after an alarm the pictures can be viewed."),
    Setting("wls_view_other_alarms", "Pictures on other alarms", "wireless_system",
            lambda _i: (804, 841, 3), "bits", bits=WL_VIEW_OTHER_ALARMS_BITS,
            source="HSM2HOST [804][841][003]",
            help="Non-burglary alarms that also take pictures."),

    # --- Wireless sirens (item = siren 1-16) -----------------------------
    Setting("siren_partitions", "Partitions", "wireless_sirens",
            lambda n: (804, 550 + n, 0), "bits", bits=PARTITION_BITS,
            source="HSM2HOST [804][551]-[566][000]",
            help="Partitions whose alarms sound this siren."),
    Setting("siren_toggles", "Siren options", "wireless_sirens",
            lambda n: (804, 550 + n, 1), "bits", size=2, bits=SIREN_TOGGLE_BITS,
            source="HSM2HOST [804][551]-[566][001]",
            help="Alarm types and indications this siren follows."),
    Setting("siren_strobe", "Strobe on alarm", "wireless_sirens",
            lambda n: (804, 550 + n, 2), "choice", choices=SIREN_STROBE_CHOICES,
            source="HSM2HOST [804][551]-[566][002]",
            help="How long the strobe flashes after an alarm."),
    Setting("siren_entry_exit_beeps", "Entry/exit beeps", "wireless_sirens",
            lambda n: (804, 550 + n, 3), "choice", choices=SIREN_BEEP_CHOICES,
            source="HSM2HOST [804][551]-[566][003]",
            help="Whether the siren beeps during entry and exit delay."),
    Setting("siren_squawk", "Arm/disarm squawk", "wireless_sirens",
            lambda n: (804, 550 + n, 4), "choice", choices=SIREN_SQUAWK_CHOICES,
            source="HSM2HOST [804][551]-[566][004]",
            help="Sound and/or light the siren gives on arm and disarm."),
    Setting("siren_volume", "Sounder volume", "wireless_sirens",
            lambda n: (804, 550 + n, 5), "choice", choices=SIREN_VOLUME_CHOICES,
            source="HSM2HOST [804][551]-[566][005]",
            help="Loudness of the siren."),

    # --- Wireless keys (item = key 1-32) ---------------------------------
    Setting("wkey_partition", "Partition", "wireless_keys",
            lambda n: (804, 600 + n, 0), "choice", choices=KEYPAD_PARTITION_CHOICES,
            source="HSM2HOST [804][601]-[632][000]",
            help="Partition the keyfob arms and disarms."),
    *(
        Setting(f"wkey_button_{b}", f"Button {b}", "wireless_keys",
                (lambda n, b=b: (804, 600 + n, b)), "choice",
                choices=WL_KEY_BUTTON_CHOICES, source="HSM2HOST [804][601]-[632][001]-[005]",
                help=f"Action of keyfob button {b}.")
        for b in range(1, 6)
    ),
    Setting("wkey_toggles", "Key options", "wireless_keys",
            lambda n: (804, 600 + n, 11), "bits", bits=WL_KEY_TOGGLE_BITS,
            source="HSM2HOST [804][601]-[632][011]",
            help="Whether the keyfob is supervised."),
    Setting("wkey_user", "Assigned user", "wireless_keys",
            lambda n: (804, 600 + n, 20), "number", minimum=0, maximum=255,
            source="HSM2HOST [804][601]-[632][020]",
            help="User number the keyfob acts as in the event log; 0 = none."),

    # --- Communicator (TL280, item 1): shown only, never writable ---------
    Setting("comm_eth_ip", "Ethernet IP (0.0.0.0 = DHCP)", "communicator",
            lambda _i: (851, 1), "ip", size=4, read_count=4, source="TL280 [851][001]",
            help="Fixed IP of the communicator; all zeros means DHCP."),
    Setting("comm_eth_mask", "Ethernet subnet mask", "communicator",
            lambda _i: (851, 2), "ip", size=4, read_count=4, source="TL280 [851][002]",
            help="Subnet mask used with a fixed IP; ignored with DHCP."),
    Setting("comm_eth_gateway", "Ethernet gateway", "communicator",
            lambda _i: (851, 3), "ip", size=4, read_count=4, source="TL280 [851][003]",
            help="Router used with a fixed IP; ignored with DHCP."),
    Setting("comm_system_options", "System options", "communicator",
            lambda _i: (851, 5), "bits", bits=TL280_SYSTEM_BITS, source="TL280 [851][005]",
            help="Supervision type, primary path, remote update, test transmissions."),
    Setting("comm_system_options_2", "System options 2", "communicator",
            lambda _i: (851, 6), "bits", bits=TL280_SYSTEM_2_BITS, source="TL280 [851][006]",
            help="IPv6, radio use, DLS over cellular, trouble delay."),
    Setting("comm_language", "Label language", "communicator",
            lambda _i: (851, 9), "choice", choices=TL280_LANGUAGE_CHOICES,
            source="TL280 [851][009]",
            help="Language of the communicator's own labels."),
    Setting("comm_system_options_3", "System options 3", "communicator",
            lambda _i: (851, 10), "bits", bits=TL280_SYSTEM_3_BITS, source="TL280 [851][010]",
            help="Cellular audio, video features and receiver group."),
    Setting("comm_dls_in_port", "DLS incoming port", "communicator",
            lambda _i: (851, 12), "number", size=2, read_count=2, maximum=65535,
            source="TL280 [851][012]",
            help="TCP port DLS software connects to."),
    Setting("comm_dls_out_port", "DLS outgoing port", "communicator",
            lambda _i: (851, 13), "number", size=2, read_count=2, maximum=65535,
            source="TL280 [851][013]",
            help="Local port for DLS sessions the communicator starts."),
    *(
        Setting(f"comm_receiver_group_{i + 1}", f"Receiver group path {i + 1}",
                "communicator", lambda _i: (851, 18), "choice", read_count=2, offset=i,
                choices=TL280_RECEIVER_CHOICES, digits=0, source="TL280 [851][018]",
                help="Receiver that gets visual verification as part of the group.")
        for i in range(2)
    ),
    Setting("comm_time_zone", "Time zone", "communicator",
            lambda _i: (851, 20), "choice", choices=TL280_TIME_ZONE_CHOICES, digits=0,
            source="TL280 [851][020]",
            help="Communicator time zone; South Africa is 0x39 (UTC+2)."),
    Setting("comm_format", "Communications format", "communicator",
            lambda _i: (851, 22), "choice", choices=TL280_FORMAT_CHOICES,
            source="TL280 [851][022]",
            help="Event format for the communicator's own reports."),
    *(
        Setting(f"comm_event_{key}", title, "communicator",
                (lambda _i, sec=sec: (851, sec)), "choice", choices=TL280_EVENT_CHOICES,
                digits=0, source=f"TL280 [851][{sec:03d}]",
                help="Whether the communicator reports this event.")
        for sec, key, title in (
            (23, "panel_absent", "Report panel absent"),
            (24, "panel_absent_restore", "Report panel absent restore"),
            (25, "radio_activation_restore", "Report radio activation restore"),
            (26, "eth1_test", "Ethernet 1 test transmission"),
            (27, "eth2_test", "Ethernet 2 test transmission"),
            (28, "cell1_test", "Cellular 1 test transmission"),
            (29, "cell2_test", "Cellular 2 test transmission"),
            (30, "ftc_restore", "Report FTC restore"),
            (33, "fw_update_begin", "Report firmware update begin"),
            (34, "fw_update_success", "Report firmware update success"),
        )
    ),
    Setting("comm_sa_in_port", "SA incoming port", "communicator",
            lambda _i: (851, 95), "number", size=2, read_count=2, maximum=65535,
            source="TL280 [851][095]", help="Local listening port for SA sessions."),
    Setting("comm_sa_out_port", "SA outgoing port", "communicator",
            lambda _i: (851, 96), "number", size=2, read_count=2, maximum=65535,
            source="TL280 [851][096]", help="Local port for SA sessions it starts."),
    *(
        setting
        for r, base in ((1, 100), (2, 110))
        for setting in (
            Setting(f"comm_eth_rx{r}_options", f"Ethernet receiver {r}", "communicator",
                    (lambda _i, sec=base: (851, sec)), "bits", bits=TL280_RECEIVER_BITS,
                    source=f"TL280 [851][{base}]",
                    help="Whether this monitoring receiver is used and supervised."),
            Setting(f"comm_eth_rx{r}_remote_port", f"Ethernet receiver {r} remote port",
                    "communicator", (lambda _i, sec=base + 4: (851, sec)), "number",
                    size=2, read_count=2, maximum=65535, source=f"TL280 [851][{base + 4}]",
                    help="UDP port of the monitoring receiver."),
            Setting(f"comm_eth_rx{r}_local_port", f"Ethernet receiver {r} local port",
                    "communicator", (lambda _i, sec=base + 5: (851, sec)), "number",
                    size=2, read_count=2, maximum=65535, source=f"TL280 [851][{base + 5}]",
                    help="Local UDP port used towards that receiver."),
            Setting(f"comm_eth_rx{r}_supervision", f"Ethernet receiver {r} heartbeat",
                    "communicator", (lambda _i, sec=base + 7: (851, sec)), "number",
                    size=2, read_count=2, maximum=65535, unit="s",
                    source=f"TL280 [851][{base + 7}]",
                    help="Seconds between heartbeats; under 10 turns it off."),
        )
    ),
    Setting("comm_trouble_delay", "Network trouble delay", "communicator",
            lambda _i: (851, 226), "number", unit="min", source="TL280 [851][226]",
            help="Delay before network troubles are reported; 0 = never."),
    Setting("comm_command_options", "Command and control options", "communicator",
            lambda _i: (851, 301), "bits", bits=TL280_COMMAND_BITS,
            source="TL280 [851][301]",
            help="SMS, serial port and interactive service switches."),
    # Session 1 = ConnectAlarm on this system, session 2 = Home Assistant.
    Setting("comm_s1_options", "Session 1 integration options", "communicator",
            lambda _i: (851, 425), "bits", bits=TL280_INTEGRATION_BITS,
            source="TL280 [851][425]",
            help="Path and protocol of integration session 1."),
    Setting("comm_s1_notifications", "Session 1 polling/notifications", "communicator",
            lambda _i: (851, 426), "bits", bits=TL280_POLLING_BITS,
            source="TL280 [851][426]",
            help="Polling and notification mode of integration session 1."),
    *(
        Setting(f"comm_s{s}_poll_interval", f"Session {s} polling interval",
                "communicator", (lambda _i, sec=base + 4: (851, sec)), "number",
                size=2, read_count=2, maximum=65535, unit="s",
                source=f"TL280 [851][{base + 4}]",
                help="Seconds between polls of the integration server.")
        for s, base in _TL280_SESSIONS
    ),
    Setting("comm_s1_notify_port", "Session 1 notification port", "communicator",
            lambda _i: (851, 429), "number", size=2, read_count=2, maximum=65535,
            source="TL280 [851][429]",
            help="TCP port for real-time notifications of session 1."),
    *(
        Setting(f"comm_s{s}_{key}", f"Session {s} {title}", "communicator",
                (lambda _i, sec=base + off: (851, sec)), "number", size=2, read_count=2,
                maximum=65535, source=f"TL280 [851][{base + off}]", help=help_text)
        for s, base in _TL280_SESSIONS
        for off, key, title, help_text in (
            (7, "poll_port", "polling port", "Server port used for polling."),
            (9, "out_port", "outgoing port", "Local port for UDP integration."),
            (10, "in_port", "incoming port", "Local port for TCP integration."),
        )
    ),
    *(
        Setting(f"comm_s{s}_zones_{g * 8 + 1}", f"Session {s} zones {g * 8 + 1}-{g * 8 + 8}",
                "communicator", (lambda _i, sec=base + 11 + g: (851, sec)), "bits",
                bits={b: f"Zone {g * 8 + b}" for b in range(1, 9)},
                source=f"TL280 [851][{base + 11 + g}]",
                help="Zones whose changes this session is told about.")
        for s, base in _TL280_SESSIONS
        for g in range(8)   # zones 1-64 (HS2064); groups 9-16 = base+19..base+26
    ),
    *(
        Setting(f"comm_s{s}_notify_control", f"Session {s} event types", "communicator",
                (lambda _i, sec=690 + s: (851, sec)), "bits",
                bits=TL280_NOTIFY_CONTROL_BITS, source=f"TL280 [851][{690 + s}]",
                help="Event groups sent to this integration session.")
        for s, _base in _TL280_SESSIONS
    ),
    *(
        Setting(key, title, "communicator", (lambda _i, sec=sec: (851, sec)), "number",
                size=size, read_count=size, maximum=(1 << (8 * size)) - 1, unit=unit,
                source=f"TL280 [851][{sec}]", help=help_text)
        for sec, key, title, size, unit, help_text in (
            (709, "comm_retry_timeout", "Event retry timeout", 4, "s",
             "How long an undelivered event keeps being retried."),
            (710, "comm_log_sync_timeout", "Event log sync timeout", 4, "s",
             "Interval for syncing the lifestyle event log."),
            (711, "comm_inactivity_timeout", "Integration inactivity timeout", 4, "s",
             "Idle time before an integration link counts as lost."),
            (716, "comm_lifestyle_reset", "Lifestyle reset window", 2, "s",
             "Window for lifestyle event resets."),
            (720, "comm_debug_port", "Local debug TCP port", 2, None,
             "Local debug port; 0 = off."),
        )
    ),
)
