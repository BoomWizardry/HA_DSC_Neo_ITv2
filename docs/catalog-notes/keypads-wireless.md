> Extraction notes for the catalog (E7 phase 1d, 2026-12-12), kept for the one-by-one review: defaults, manual line numbers (`rm135.txt` = text of the Neo Reference Manual V1.35), uncertainties and excluded sections. The Python blocks are now in `custom_components/dsc_neo_itv2/catalog_*.py`; nothing here is verified at the keypad yet.

# Catalog extension: KEYPADS + WIRELESS + TL280 EXTRAS (read-only proposal)

Sources (all in the scratchpad):
- **HS2LCD** = `m_HS2LCD-ICON-RF_IS_Eng-Fre-Spa-Por_R001.pdf.txt` (English part, lines 1-700; the text
  is in columns, the line numbers below are the line of the row, read with `cut -c1-105` / `-c100-`).
- **RM** = `rm135.txt` (Neo RM V1.35), keypad worksheet lines 12548-12700, [804] overview 12490-12540.
- **HSM2HOST** = `m_HSM2HOST_V1-1_IM_Eng_NA-INT_R001.pdf.txt`.
- **TL280** = `tl_TL280LE_R_LE2080_R_3G2080R_TL2803GR_TL280_R_E_V5_5_Installation_Manual_29009553R010_EN.txt`
  (manual V5.5; the panel's TL280 runs **V05.03.04.04**, so every TL280 entry is from a newer manual ⚠️).
- **PG** = PG9914/8914/4914 guide (only 3 options on a PGx914: Alarm LED, Event Counter, disarm activity;
  all three are already in the catalog).

Every new entry is `verified=False`. Nothing here was checked at the keypad.

---

## 1. Area proposal

| Area key | Sidebar title | MDI icon | One item | How to list items | Locked? |
|---|---|---|---|---|---|
| `keypads` (extend) | Keypads | `mdi:dialpad` | keypad slot 1-16, address `[860+n]` | enrolled keypads (as today) | No. But flag `kp_partition` as "change with care" in phase 2: a wrong partition (or Global on an LED/ICON keypad) makes the keypad unusable for its partition. |
| `zones` (extend, 1 entry) | Zones | (as today) | zone 1-128 | as today | No |
| `wireless` (extend) | Wireless devices | `mdi:access-point` | wireless zone 1-128, address `[804][z][sub]` | zones with a wireless device (as today) | No |
| `wireless_system` (new) | Wireless system | `mdi:radio-tower` | item 1 = the whole system (PowerG receiver) | fixed: 1 item | No, but every setting here changes supervision or alarm behaviour for all wireless devices: phase 2 should show a warning. |
| `wireless_sirens` (new) | Wireless sirens | `mdi:bullhorn` | wireless siren 1-16, address `[804][550+n][sub]` | enrolled sirens only; **hide the area when none** (this system has none: the reference system's hardware list lists no PowerG siren) | No |
| `wireless_keys` (new) | Wireless keys | `mdi:remote` | wireless key (keyfob) 1-32, address `[804][600+n][sub]` | enrolled keys only; **hide the area when none** (none on this system) | No |
| `communicator` (extend) | Communicator | (as today) | item 1 = the TL280 | fixed: 1 item | **Yes, stays LOCKED** (as today): it carries the HA integration and ConnectAlarm (session 1); a wrong toggle cuts HA off from the panel. |

How to know which sirens/keys are enrolled: the panel's module/device enrolment data if the integration
already has it; otherwise read `[804][551][000]` etc. and drop items that do not answer. `[804][990]`
("show all devices") is a display menu, not a stored value, so do not rely on it (not proven either way).

Wireless keypads (`[804][701]-[716]`) and repeaters: **not** separate areas, see Section 5.

Door chime: the sound per zone is stored per keypad (`[86x][101]-[228]`, 128 values per keypad). Instead of
128 rows on a keypad item, add it to the **zones** area as "Door chime sound (keypad 1)", one read per zone.
If a second keypad is added later, add one setting per enrolled keypad (generator over keypads in use).

---

## 2. Python block

Paste the dicts above `CATALOG`, the entries into `CATALOG` (keypad order inside each area).
`_OPTION_BITS` already exists. `FUNCTION_KEY_NAMES` is not reused for wireless keys because their list
differs (01 Disarm, 51/52 alarm keys).

```python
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
```

```python
CATALOG: tuple[Setting, ...] = (
    # ... existing zones entries ...
    # --- Zones: door chime sound, stored per keypad (keypad 1 only) --------
    Setting("chime_sound_kp1", "Door chime sound (keypad 1)", "zones",
            lambda z: (861, 100 + z), "choice", choices=DOOR_CHIME_CHOICES,
            source="HS2LCD [861][101]-[228]",
            help="Chime keypad 1 plays when this zone opens with chime on."),

    # ... existing wireless entries ([001], [003], [016]) ...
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

    # ... existing keypad function keys 1-5 ...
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

    # ... existing communicator entries [452], [453], [455], [456] ...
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
```

Note: the generator over the two Ethernet receivers uses `for setting in (...)` inside a generator
expression, which is valid Python; if the project's ruff config flags it, write the 8 entries out.

### Entries that need a new kind (NOT in the block above; do not add until the kind exists)

```python
    # kind "bcd": each byte = two decimal digits (nibbles), value read as a decimal string.
    Setting("comm_eth_test_time", "Ethernet test time (HHMM)", "communicator",
            lambda _i: (851, 124), "bcd", size=2, read_count=2, source="TL280 [851][124]",
            help="Time of day of the test transmission; 9999 = off."),
    Setting("comm_eth_test_cycle", "Ethernet test cycle", "communicator",
            lambda _i: (851, 125), "bcd", size=3, read_count=3, unit="min",
            source="TL280 [851][125]",
            help="Minutes between test transmissions; under 5 = off."),
    # kind "temperature": sign + 3 digits + unit (C/F); layout unknown.
    #   [804][zone][019]-[022]: high warning, high alarm, low warning, low alarm (PGx905 only).
    # kind "text": ASCII label.
    #   [86x][030] downloaded LCD message (2 x 16 chars), [851][458] session 2 server DNS name (32).
```

---

## 3. Per-setting table

Default = factory default from the manual ("-" = not given). Line numbers are in the source file named.

### Keypads / zones

| Key | Section | Offset/size | Kind | Default | Lines |
|---|---|---|---|---|---|
| `chime_sound_kp1` | [861][100+z] | 0/1 | choice | 01 6 Beeps (HS2LCD); RM list also has 00 Disabled | HS2LCD 224-236 (right column), RM 12660-12690 |
| `kp_partition` | [860+n][000] | 0/1 | choice | 01 | HS2LCD 173-176 (right col.), RM 12552-12560 |
| `kp_io` | [860+n][011] | 0/1 | number | 000 | HS2LCD 218-220, RM 12620 |
| `kp_pgm_pulse_min` | [860+n][012] | 0/1 of 2 | number (min) | 00 | HS2LCD 222-224, RM 12622-12624 |
| `kp_pgm_pulse_sec` | [860+n][012] | 1/1 of 2 | number (s) | 05 | RM 12624 (HS2LCD gives no default) |
| `kp_options_1` | [860+n][021] | 0/1 | bits | 1 ON, 2 ON, 3 ON, 4 ON | HS2LCD 226-244, RM 12626-12640 |
| `kp_options_2` | [860+n][022] | 0/1 | bits | 1 ON, 2 OFF, 3 ON, 4 ON, 5 OFF, 6 ON, 7 ON, 8 OFF | HS2LCD 246-255, RM 12642-12656 |
| `kp_options_3` | [860+n][023] | 0/1 | bits | 1 OFF, 2 ON, 3 OFF, 4 ON, 7 OFF, 8 OFF | HS2LCD 258-269, RM 12658-12670 |
| `kp_message_duration` | [860+n][031] | 0/1 | number | 000 (unlimited) | HS2LCD 283-288, RM 12674 |
| `kp_temp_indoor_zone` | [860+n][041] | 0/1 | number | 000 | HS2LCD 292-294, RM 12676 |
| `kp_temp_outdoor_zone` | [860+n][042] | 0/1 | number | 000 | HS2LCD 218-220 (right col.), RM 12678 |

### Wireless zones (device-type specific)

| Key | Section | Offset/size | Kind | Device type | Default | Lines |
|---|---|---|---|---|---|---|
| `wl_zone_eol` | [804][z][002] | 0/1 | choice | devices with a wired input (door contact with "External Input On") | - | HSM2HOST 888-893 |
| `wl_image_brightness` | [804][z][004] | 0/1 | choice | camera PIR (PGx934) | - | HSM2HOST 881-888 |
| `wl_image_contrast` | [804][z][005] | 0/1 | choice | camera PIR | - | HSM2HOST 898-905 |
| `wl_detection_range` | [804][z][006] | 0/1 | choice | ⚠️ unknown which devices | - | HSM2HOST 906-909 |
| `wl_detection_sensitivity` | [804][z][007] | 0/1 | choice | ⚠️ unknown (worksheet also lists "03 UL Standard") | - | HSM2HOST 910-914 |
| `wl_camera_toggles` | [804][z][011] | 0/2 | bits | camera PIR | - | HSM2HOST 899-905 (right col.) |
| `wl_shock_sensitivity` | [804][z][018] | 0/1 | number 1-19 | shock sensor (PGx935) | 008 | HSM2HOST 906-907 (right col.) |

### Wireless system / sirens / keys

| Key | Section | Offset/size | Kind | Default | Lines |
|---|---|---|---|---|---|
| `wls_rf_jam` | [804][801] | 0/1 | choice | - (region dependent ⚠️) | HSM2HOST 442-466, 1110-1118 |
| `wls_supervision` | [804][802] | 0/1 | choice | - | HSM2HOST 467-497; RM 15249-15253 |
| `wls_options` | [804][810] | 0/1 | bits | - | HSM2HOST 499-535, 1112-1116 |
| `wls_visual_verification` | [804][841][001] | 0/1 | choice | - | HSM2HOST 543-544, 1127-1130 |
| `wls_view_window` | [804][841][002] | 0/1 | choice | - | HSM2HOST 546-548 |
| `wls_view_other_alarms` | [804][841][003] | 0/1 | bits | - | HSM2HOST 550-553 |
| `siren_partitions` | [804][550+n][000] | 0/1 | bits | - | HSM2HOST 917-923 |
| `siren_toggles` | [804][550+n][001] | 0/2 | bits | - | HSM2HOST 924-936 |
| `siren_strobe` | [804][550+n][002] | 0/1 | choice | - | HSM2HOST 920-923 |
| `siren_entry_exit_beeps` | [804][550+n][003] | 0/1 | choice | - | HSM2HOST 924-927 |
| `siren_squawk` | [804][550+n][004] | 0/1 | choice | - | HSM2HOST 919-923 (right col.) |
| `siren_volume` | [804][550+n][005] | 0/1 | choice | - | HSM2HOST 924-927 (right col.) |
| `wkey_partition` | [804][600+n][000] | 0/1 | choice | 01 | HSM2HOST 962 |
| `wkey_button_1`..`_5` | [804][600+n][001]-[005] | 0/1 | choice | 04, 03, 01, 52, 21 | HSM2HOST 963, 967-974 |
| `wkey_toggles` | [804][600+n][011] | 0/1 | bits | 01 (= Supervision on ⚠️) | HSM2HOST 964, 981 |
| `wkey_user` | [804][600+n][020] | 0/1 | number | 00 (not assigned) | HSM2HOST 965 |

### Communicator (TL280, item 1)

| Key | Section | Offset/size | Kind | Default | Lines (TL280) |
|---|---|---|---|---|---|
| `comm_eth_ip` | [851][001] | 0/4 | ip | 000.000.000.000 (= DHCP) | 1375-1384 |
| `comm_eth_mask` | [851][002] | 0/4 | ip | 255.255.255.000 | 1386-1391 |
| `comm_eth_gateway` | [851][003] | 0/4 | ip | 000.000.000.000 | 1393-1400 |
| `comm_system_options` | [851][005] | 0/1 | bits | 3 OFF, 4 OFF (TL280), 6 ON, 7 OFF, 8 OFF | 1402-1426, 3062-3070 |
| `comm_system_options_2` | [851][006] | 0/1 | bits | 1 region dependent, 5 OFF, 7 ON, 8 OFF | 1429-1447 |
| `comm_language` | [851][009] | 0/1 | choice | 01 English | 1472-1491 |
| `comm_system_options_3` | [851][010] | 0/1 | bits | 1-4 OFF | 1493-1512 |
| `comm_dls_in_port` | [851][012] | 0/2 | number | 0x0BF6 = 3062 | 1518-1522 |
| `comm_dls_out_port` | [851][013] | 0/2 | number | 0x0BFA = 3066 | ~1524-1532 |
| `comm_receiver_group_1/2` | [851][018] | 0,1/1 of 2 | choice | 00 00 | 1539-1556 |
| `comm_time_zone` | [851][020] | 0/1 | choice | 00 | 1571-1640, 3225 |
| `comm_format` | [851][022] | 0/1 | choice | 04 SIA | 1650-1660 |
| `comm_event_*` (10) | [851][023]-[030], [033], [034] | 0/1 | choice | FF, except [027] and [029] = 00 | 1689-1775 |
| `comm_sa_in_port` | [851][095] | 0/2 | number | 0x0C14 = 3092 | 1786-1787 |
| `comm_sa_out_port` | [851][096] | 0/2 | number | 3093 (manual prints 0C14/3093 ⚠️) | 1789-1790 |
| `comm_eth_rx1_options` | [851][100] | 0/1 | bits | 1 ON, 2 OFF | 1803-1811 |
| `comm_eth_rx1_remote_port` | [851][104] | 0/2 | number | 3061 | 1842-1844 |
| `comm_eth_rx1_local_port` | [851][105] | 0/2 | number | 3060 | 1846-1850 |
| `comm_eth_rx1_supervision` | [851][107] | 0/2 | number (s) | 135 | 1856-1865 |
| `comm_eth_rx2_options` | [851][110] | 0/1 | bits | 1 "ON/OFF" ⚠️, 2 OFF | 1867-1875 |
| `comm_eth_rx2_remote_port` | [851][114] | 0/2 | number | 3061 | 1907-1912 |
| `comm_eth_rx2_local_port` | [851][115] | 0/2 | number | 3065 | 1914-1919 |
| `comm_eth_rx2_supervision` | [851][117] | 0/2 | number (s) | 135 | 1925-1934 |
| `comm_trouble_delay` | [851][226] | 0/1 | number (min) | 0x0F = 15 | 2118-2122 |
| `comm_command_options` | [851][301] | 0/1 | bits | 1 ON, 2 OFF, 3 ON, 4 OFF, 5 OFF, 6 OFF | 2171-2184 |
| `comm_s1_options` | [851][425] | 0/1 | bits | 1 ON, 2 OFF, 3 OFF, 4 OFF, 5 ON, 6 OFF, 8 ON | 2270-2291 |
| `comm_s1_notifications` | [851][426] | 0/1 | bits | 1-4 OFF | 2293-2305 |
| `comm_s1/s2_poll_interval` | [851][427] / [454] | 0/2 | number (s) | 0x000A = 10 | 2307-2312, 2435 |
| `comm_s1_notify_port` | [851][429] | 0/2 | number | 0x0C00 = 3072 | 2319-2322 |
| `comm_s1/s2_poll_port` | [851][430] / [457] | 0/2 | number | 0x0C01 = 3073 | 2324-2327, 2435 |
| `comm_s1/s2_out_port` | [851][432] / [459] | 0/2 | number | 0x0C04 = 3076 | 2334-2337, 2435 |
| `comm_s1/s2_in_port` | [851][433] / [460] | 0/2 | number | 0x0BFF = 3071 | 2339-2342, 2435 |
| `comm_s1_zones_*` (8) | [851][434]-[441] | 0/1 | bits | all ON | 2344-2392 |
| `comm_s2_zones_*` (8) | [851][461]-[468] | 0/1 | bits | all ON | 2435 (repeat rule) |
| `comm_s1/s2_notify_control` | [851][691] / [692] | 0/1 | bits | - | 2437-2444 |
| `comm_retry_timeout` | [851][709] | 0/4 | number (s) | 0x12C = 300 | 2457-2458 |
| `comm_log_sync_timeout` | [851][710] | 0/4 | number (s) | 0x15180 = 86400 | 2460-2461 |
| `comm_inactivity_timeout` | [851][711] | 0/4 | number (s) | 0x12C = 300 | 2463-2464 |
| `comm_lifestyle_reset` | [851][716] | 0/2 | number (s) | 0x0E10 = 3600 | 2466-2467 |
| `comm_debug_port` | [851][720] | 0/2 | number | 0 | 2469-2470 |
| (new kind) `comm_eth_test_time` | [851][124] | 0/2 | bcd | 9999 (off) | 1936-1940 |
| (new kind) `comm_eth_test_cycle` | [851][125] | 0/3 | bcd | 000000 | 1942-1955 |

---

## 4. Uncertainties

1. **Sub-section 000 address** (`kp_partition` (861, 0), `siren_partitions`, `wkey_partition`): a zero
   last element is unproven. Likewise the 3-level `[804][841][00x]` and `[804][550+n][00x]`.
2. **Keypad 3-digit entries** (`kp_io`, `[031]`, `[041]`, `[042]`) assumed 1 binary byte (as `[001]` zone
   type 022 arrived as 0x16). Values up to 128/255 fit.
3. **`[012]` PGM pulse** assumed one block of 2 values (min, sec), like `[005]`.
4. **`[022]` option 4** is "for future use" but defaults ON: shown so the byte is complete.
5. **`[023]` option 2 name**: ON = status shows "Stay" only, OFF = Stay/Away. The RM calls it "Keypad Status
   Shows Arm Mode"; I named the ON meaning.
6. **Door chime default**: HS2LCD says 01, the RM option list starts at 00 Disabled.
7. **Wireless zone sub-sections 002-022 are device-type specific**: on a device that lacks the feature the
   panel may answer with an error, nothing, or a meaningless byte (cf. `[016]` on door contacts). Suggest
   HiddenSetting rules: `wl_zone_eol` only when `[001]` option 3 (External Input On) is set; camera,
   detection, shock and temperature entries hidden unless that device type is known. On this system
   (PG4914 PIRs + PowerG door contacts) probably only `wl_zone_eol` matters, on the door contacts.
8. **HSM2HOST worksheet typos**: `[007]` lists "03 High" and "03 UL Standard"; the temperature block lists
   `[019]` twice (fourth is surely `[022]`); RM says thresholds are in `[019]-[020]`.
9. **`[804][802]` encoding**: the HSM2HOST lists codes 00-06, but RM line 15249-15253 says "program the
   value 16" for 4 h and "96" for 24 h (looks like 15-minute units). If the live read is > 6, the byte is
   in 15-minute units and the choice dict must become a number with a 15-min scale.
10. **`[804][841][001]`**: the text says On/Off, the worksheet 01 Disabled / 02 Enabled.
11. **Siren toggles** `[001]` assumed 2 bytes (12 options), like zone `[002]`. Siren list is `[551]-[566]`
    (HSM2HOST line 432; the worksheet header and RM say "551-556 ... 1-16", a typo).
12. **Wireless key partition `[000]`**: the worksheet prints "Partition 12345678" (a bitmask look) but the
    text says one partition, default 01. Modelled as a choice; 01 means partition 1 either way.
13. **Wireless key `[011]`**: only "Supervision" known (default 01).
14. **TL280 manual is V5.5, panel's TL280 is V05.03**: sections added after 5.03 may not answer (e.g.
    `[006]` option 5 is "v5.6+", `[019]` network profile is v5.6+ AU only). The session layout itself is
    proven (`[452]/[453]/[455]/[456]` = session 2 = base 450 + 2/3/5/6).
15. **TL280 2- and 4-byte numbers** assumed big-endian binary (as `[456]` 0C00 = 3072 is proven). The
    decimal-digit sections `[124]` (HHMM, 9999 = off) and `[125]` (6 digits) are probably nibble/BCD
    coded: hence the proposed `bcd` kind.
16. **`[018]`** assumed 2 bytes, one receiver code each (manual example 0103).
17. **`[020]` time zone**: code formula reconstructed from the garbled table (every listed HEX matches
    `4*(h+12)+1`); the worksheet says valid 00-99, the text 00-FF.
18. **`[096]` default**: printed as 0C14/3093; 0C14 = 3092, so one of the two is a typo.
19. **`[110]` option 1**: manual title says "Ethernet Receiver 1 Enabled - Default ON/OFF" for receiver 2.
20. **Notification zone toggles**: only groups 1-8 (zones 1-64, HS2064) included; each group is its own
    section, read separately (a block read of 8 is untested).
21. **Integration sessions 3-4**: the brief's forbidden list (`[477]/[478]`, `[504]/[505]`, `[531]/[532]`)
    and DSC's "4 integration groups" imply sessions at base 477/504 (and 531?), but the V5.5 manual
    documents only 2. Not included.
22. **ConnectAlarm in session 1**: the reference system's hardware list says ConnectAlarm uses one group;
    the TL280 `[902]` template configures session 1, so session 1 is presumably ConnectAlarm (not checked).

---

## 5. Excluded

**Secrets / identifiers (hard rule 1):**
- `[851][011]` TL280 installer code; `[021]` account code; `[099]` SA password; `[101]`, `[111]`,
  `[201]`, `[211]` receiver account codes; `[102]`, `[112]`, `[202]`, `[212]` DNIS.
- `[851][422]` integration ID; `[423]`, `[450]` access codes; `[424]`, `[451]` SMS labels (connection
  validators); `[700]`, `[701]` Type 2 keys; `[477]/[478]`, `[504]/[505]`, `[531]/[532]`.
- Server/receiver addresses other than HA's: `[015]` DLS call-up IP + `[016]` its port; `[097]` SA call-up
  IP + `[098]` its port; `[103]`, `[113]` receiver IPs; `[106]`, `[116]` receiver domain names;
  `[203]`, `[213]` cellular receiver IPs; `[206]`, `[216]` domains; **`[428]` session 1 server IP and
  `[431]` session 1 DNS name** (ConnectAlarm's cloud, not HA).
- `[007]`, `[008]` Ethernet DNS server IPs: not secret, but strictly "server addresses": excluded as
  unsure. Easy to add (kind `ip`, default 0.0.0.0) if the user agrees.
- Cellular APN/user/password `[205]`, `[215]`, `[221]`, `[222]`, `[223]`; phone numbers `[229]`,
  `[311]-[342]`; `[343]-[406]` per-phone-number toggles/partitions (tied to phone numbers).
- Read-only identifiers: `[995]` SIM number, `[996]` cellular phone number, `[997]` IMEI, `[998]` MAC.
- Wireless device IDs / ESNs in `[804][001]-[716]` (pre-enrolment entry), `[804][000]` enrolment.

**Actions (hard rule 2):**
- `[804][000]` enrol, `[804][901]-[905]` delete, `[804][911]` modify device (menu), `[804][921]-[925]`
  replace, `[804][990]` show all devices (display menu), `[804][999]` reset devices.
- `[860]` keypad slot number (live display), `[991]` keypad reset (HS2LCD), `[902]`/`[903]` module
  enrol/confirm.
- TL280 `[901]` diagnostic test transmission, `[902]` load template, `[999]` software default/reset.

**Not applicable to this hardware (TL280 is Ethernet only):**
- Cellular `[028]`/`[029]` are kept (plain stored event switches), but these are excluded: `[019]`
  network profile (AU, v5.6+), `[200]`, `[204]`, `[207]`, `[210]`, `[214]`, `[217]`, `[224]`, `[225]`,
  `[227]`, `[228]`, `[237]`, `[238]` (cellular receivers/timers/DNS), `[308]`, `[309]` SMS retries,
  `[961]` cellular inactivity timeout, `[738]-[883]` SMS event labels (text).
- `[420]`, `[421]` serial port ('R' models only): the label reads "TL280/TL280RE", so they might exist;
  add them (choice 01-05 baud, bits parity/stop/flow) only if a read answers.

**Unclear / needs a new kind:**
- `[851][708]` event report retry interval: 8 bytes, meaning of the packed value unknown (default
  0A14285000000000 looks like 10/20/40/80 s steps).
- `[124]`, `[125]` (bcd), `[804][z][019]-[022]` temperatures (signed + unit), `[86x][030]` LCD message
  and `[851][458]` session 2 server DNS name (text): listed in the "new kind" block only.
- `[804][701]-[716]` wireless keypads: same sub-sections as `[861]-[876]` (partition, function keys,
  `[011]`-`[042]`, chime); whether they are a second view of the same keypad slot or separate storage is
  unknown. The keypad here is an HS2LCDRF (wired, with radio), so `[861]` covers it. Not added.
- Repeaters: the RM/HSM2HOST list only a label for them (no options): nothing to add.
- `[851][971]-[994]` read-only status (firmware, current IP/DNS/gateway, communicator status `[984]`):
  live readouts, not settings; `[991]` firmware and `[992]` current IP would be good "info" rows later.
- `[851][434]-[449]` / `[461]-[476]` groups for zones 65-128: not needed on an HS2064.
