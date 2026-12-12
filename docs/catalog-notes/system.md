> Extraction notes for the catalog (E7 phase 1d, 2026-12-12), kept for the one-by-one review: defaults, manual line numbers (`rm135.txt` = text of the Neo Reference Manual V1.35), uncertainties and excluded sections. The Python blocks are now in `custom_components/dsc_neo_itv2/catalog_*.py`; nothing here is verified at the keypad yet.

# Catalog group SYSTEM: [005] system times, [012], [013]-[025], [040]-[042], [982], [900]

Sources: `rm135.txt` (RM V1.35), `ig.txt` (IG worksheets, defaults marked `R` = on, `o` = off),
`manuals2/HS2016-HS2032-HS2064_HS2128_V1-13_IG_Eng_R003.txt` ("QR" = quick-reference menu tree
in the V1.13 IG). All line numbers below are in those text files.

## 1. Area proposal

### Area `system` (new)
- Sidebar title: **System options**. MDI icon: `mdi:cog-outline` (alternative `mdi:tune-vertical`).
- One item = **the whole system** (item 1 only). Addresses do not depend on the item
  (`lambda _i: (13,)` etc.).
- Listing: fixed, one item.
- Contents: [012] lockout, [013]-[025] system options 1-13, [040] user authentication,
  [041] access code digits, [042] verified events, [982] battery charge settings.
- LOCKED? **Not as a whole area** (most toggles are ordinary feature switches the user may want
  to change in phase 2). But several settings here can lock the user out or break wiring or
  timekeeping if changed by mistake. Recommendation: phase 2 needs a per-setting lock list
  (new concept; today `LOCKED_AREAS` works per area only). Lock forever:
  - `access_code_digits` [041] (changing it changes the length of every access code),
  - `user_authentication` [040] (code AND tag can lock out users without tags),
  - `lockout` [012] (four values: lockout counts/durations),
  - `system_option_1` options 1-2 (EOL wiring mode: all hardwired zones would go to alarm/tamper),
  - `system_option_12` options 1-2 (50/60 Hz and crystal timebase: clock drift),
  - `system_option_8` options 3, 4, 5, 7 ([*][8] while armed, remote reset, engineer's reset,
    installer access needs user) and `system_option_13` option 7 (1-hour DLS window).
  If a per-setting lock is not wanted, put [012]/[040]/[041] in a small LOCKED area
  `system_security` (same item 1) and keep `system` unlocked.

### Area `times` (existing, keep)
- One item = partition 1-8 (address `(5, p)`), listed as the enabled partitions as today.
- **The partition block holds exactly 4 values** in keypad order: Entry Delay 1, Entry Delay 2,
  Exit Delay, Settle Delay. Every source agrees (RM text 4878-4893, RM worksheet 9555-9566,
  IG worksheet 6775-6779, QR menu tree 836-843): no fifth value. Keep `read_count=4`.
- Only refinements to the existing entries (optional): `entry_delay_1`/`entry_delay_2`
  minimum 1 (valid 001-255), `settle_delay` maximum 10 (valid 000-010), `exit_delay` per manual
  has no stated range (keep 0-255).

### Area `system_times` (new)
- Sidebar title: **System times**. MDI icon: `mdi:timer-cog-outline` (alternative `mdi:bell-cog`).
- One item = the whole system (item 1). Fixed, one item.
- Contents: [005][000] system area (6 values, one block read), [005][900] bell delay
  partition mask (1 byte, 8 toggles = partitions 1-8).
- Not locked. Could also be merged into `times` as a "system" pseudo-item, but `times` items are
  partitions, so a separate area is cleaner (and mirrors the keypad: [005] -> [000] vs [001]-[008]).

## 2. Python block (paste into maintenance_catalog.py)

Dicts (module level, before `CATALOG`):

```python
PARTITION_BITS: dict[int, str] = {n: f"Partition {n}" for n in range(1, 9)}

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
```

Entries (inside `CATALOG`, after the `times` block, in keypad order):

```python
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
```

Also add `"system_times"` and `"system"` to `AREAS` (keypad order: `zones, wireless, keypads,
times, system_times, system`). All new entries default `verified=False` (the dataclass default).

## 3. Per-setting table

Defaults: "IG" = IG V1.35 worksheet, "QR" = V1.13 quick reference, "RM" = RM V1.35 worksheet.
Region variants as printed (EN = EN50131, CP-01 = SIA false-alarm standard, NA = North America).

| key | section (address) | offset/size | kind | default | lines used |
|---|---|---|---|---|---|
| bell_cutoff | [005][000] `(5, 0)` count 6 | 0 / 1 | number 1-255 min | 004 min | RM 4813-4820, RM ws 9544, IG ws 6769, QR 825 |
| bell_delay | [005][000] | 1 / 1 | number 0-255 min | 000 (off) | RM 4822-4825, RM ws 9546, IG ws 6770, IG 3500-3503 |
| burglary_verification_timer | [005][000] | 2 / 1 | number 0-255 (min or s per [042]) | 060 | RM 4827-4832, IG ws 6771, RM 15633-15640 ("[005]>[000], option 3") |
| holdup_verification_timer | [005][000] | 3 / 1 | number 0-255 h | 008 h (QR says "008 sec.") | RM 4834-4840, RM ws 9550, IG ws 6772, QR 830-831 |
| zone_loop_response | [005][000] | 4 / 1 | number 5-255 x10 ms | 025 (250 ms) | RM 4842-4844, IG ws 6773, QR 832 |
| clock_adjust | [005][000] | 5 / 1 | number s | 060 (no change) | RM 4846-4861, IG ws 6774 |
| entry_delay_1 (existing) | [005][001-008] `(5, p)` count 4 | 0 / 1 | number 1-255 s | 030 | RM 4863-4872, IG ws 6775 |
| entry_delay_2 (existing) | same | 1 / 1 | number 1-255 s | 045 (CP-01 030) | RM 4874-4876, IG ws 6776 |
| exit_delay (existing) | same | 2 / 1 | number s | 120 (CP-01 060) | RM 4880-4883, IG ws 6777 |
| settle_delay (existing) | same | 3 / 1 | number 0-10 s | 010 (CP-01 000) | RM 4887-4893, IG ws 6778 |
| bell_delay_partitions | [005][900] `(5, 900)` | 0 / 1 | bits 1-8 | all partitions Y | RM 4895-4900, IG ws 6845-6846, RM ws 9591-9600 |
| keypad_lockout_attempts | [012] `(12,)` count 4 | 0 / 1 | number 0-255 | IG/QR 000; RM ws "003 000 006" (regional) | RM 5980-5991, RM ws 10285-10300, IG ws 7586-7598, QR 952-953 |
| keypad_lockout_duration | [012] | 1 / 1 | number min | IG/QR 000; RM ws "001 000 002" | RM 5993-5999 |
| remote_lockout_attempts | [012] | 2 / 1 | number 3-255 | 006 | RM 6001-6012 |
| remote_lockout_duration | [012] | 3 / 1 | number min (0 = off) | 060 | RM 6014-6018 |
| system_option_1 | [013] `(13,)` | 0 / 1 | bits | on: 3, 5, 6, 7 (EN also 2) | RM 6021-6102, IG ws 7600-7612 |
| system_option_2 | [014] `(14,)` | 0 / 1 | bits | all off | RM 6104-6153, IG ws 7614-7625 |
| system_option_3 | [015] `(15,)` | 0 / 1 | bits | on: 1, 4, 7 | RM 6155-6211, IG ws 7627-7634 |
| system_option_4 | [016] `(16,)` | 0 / 1 | bits | on: 1, 5 (EN also 2, 3, 4, 8) | RM 6213-6276, IG ws 7636-7656 |
| system_option_5 | [017] `(17,)` | 0 / 1 | bits | all off (EN 1, 2 on) | RM 6278-6351, IG ws 7658-7676 |
| system_option_6 | [018] `(18,)` | 0 / 1 | bits | all off (CP-01 7 on, EN 8 on) | RM 6353-6409, IG ws 7678-7690 |
| system_option_7 | [019] `(19,)` | 0 / 1 | bits | on: 7 (EN also 2) | RM 6411-6463, IG ws 7692-7703 |
| system_option_8 | [020] `(20,)` | 0 / 1 | bits | all off (EN 2, 7, 8 on) | RM 6465-6581, IG ws 7705-7722 |
| system_option_9 | [021] `(21,)` | 0 / 1 | bits | all off (EN 5, 7 on) | RM 6583-6635, IG ws 7724-7748 |
| system_option_10 | [022] `(22,)` | 0 / 1 | bits | all off (EN 8 on) | RM 6637-6683, IG ws 7750-7760 |
| system_option_11 | [023] `(23,)` | 0 / 1 | bits | all off (EN 4, 5, 6, 7 on) | RM 6685-6741, IG ws 7762-7778 |
| system_option_12 | [024] `(24,)` | 0 / 1 | bits | 1 on per worksheet (NA/EN marked; see U7), rest off (EN 2, 3 on) | RM 6743-6801, IG ws 7780-7792 |
| system_option_13 | [025] `(25,)` | 0 / 1 | bits | on: 2 (Force Dial) | RM 6803-6856, IG ws 7793-7801 |
| user_authentication | [040] `(40,)` | 0 / 1 | choice 1-2 | 01 code or tag | RM 6858-6869, IG ws 7803-7804 |
| access_code_digits | [041] `(41,)` | 0 / 1 | choice 0-2 | 00 (4 digits) | RM 6871-6889, IG ws 7806-7807 |
| burglary_verified_counter | [042] `(42,)` count 3 | 0 / 1 | number 0-255 | 002 | RM 6891-6895, RM ws 10515-10525, IG ws 7808-7811, QR 982-990 |
| holdup_verified_counter | [042] | 1 / 1 | number | 002 | RM 6896-6901 |
| burglary_verification_mode | [042] | 2 / 1 | choice 1-3 | 001 Police Code | RM 6902-6918 |
| battery_panel | [982][000] `(982, 0)` | 0 / 1 | bits (opt 1) | off (400 mA) | RM 8736-8742, RM ws 12794-12815, IG ws 9689-9699 |
| battery_hsm2204 | [982][010] `(982, 10)` | 0 / 1 | bits 1-4 | all off | RM 8744-8745, IG ws 9693-9696 |
| battery_hsm2300 | [982][020] `(982, 20)` | 0 / 1 | bits 1-4 | all off | RM 8748-8749, IG ws 9697-9699 |

## 4. Uncertainties

- **U1 Top-level addresses.** `(12,)`, `(13,)`...`(25,)`, `(40,)`, `(41,)`, `(42,)` as 1-tuples
  are unproven (every proven read so far had 2+ levels). First probe: read `(13,)` count 1 and
  compare with the keypad [013] toggles.
- **U2 [042] layout.** Worksheet and QR list "01 Burglary Verified Counter, 02 Holdup Counter,
  03 Burglary Verification Selection" under [042]. Could be one 3-value block at `(42,)` (as
  proposed, matching how "[005]>[000], option 3" names the 3rd value of a block, RM 15633-15640,
  and how "[042]>Selection 3" is written) or three subsections `(42, 1)`, `(42, 2)`, `(42, 3)`.
  Probe both; if subsections answer, change the three entries to `lambda _i: (42, n)` count 1.
- **U3 [012] block of 4.** Worksheet shows four unnumbered fields (like [005][000]), so one
  4-byte block at `(12,)` is assumed. Order taken from RM text/worksheet: keypad attempts,
  keypad duration, remote attempts, remote duration.
- **U4 Units of [005][000].** Bell delay: worksheet says minutes, RM text gives no unit.
  Hold-up timer: V1.35 worksheets say hours, V1.13 QR says "sec.". Burglary verification timer:
  minutes for Police Code / Sequential, seconds for Cross Zoning (depends on [042] value 3), so
  `unit=None`; the page could show the unit from `burglary_verification_mode` (needs code).
  QR shows burglary timer as "060 sec." too. Clock adjust: no range given in RM; the value is
  "seconds in the last minute of the day" (60 = none), keep 0-255 until checked.
- **U5 [040]/[041] value encoding.** Assumed stored as a plain number (01/02, 00/01/02). For
  [040] a one-hot bit encoding (bit 0 = option 1, bit 1 = option 2) gives the same bytes 1/2,
  so the choice dict works either way. [041] "00" cannot be a bit number, so plain value 0/1/2
  is expected. The panel is 4-digit by default; [041] value 02 (8 digits) is in RM V1.35 only.
- **U6 Option names differ between manuals.** [017] opt 7 (RM "Silence Chime During Quick Exit",
  IG "Not Used"), [018] opt 3 (RM "Armed Status PGM ON at End of Exit Delay", IG "Not Used"),
  [018] opt 5 (RM text "Keypad Buzzer Follows Bell", worksheet "Keypad Buzzer Alarm"),
  [022] opt 6 (RM text "2-Way Audio Disconnect", worksheets "2 Way Full Duration"),
  [024] opt 7 (RM "Brownout Detection", IG "Not Used"). RM text typos: [014] lists option 5 as
  "4 - Bell Squawk On Trouble"; [016] lists option 3 as "5 - Keypad Blanking"; [014] opt 1,
  [021] opt 2, [024] opt 1 have no number in the RM text (positions from the worksheets).
  [020] opt 1 meaning: ON = only keyswitch/tag can disarm during entry delay, so the short name
  "Tag Only During Entry Delay" is mine (manual title "Access Code Entry During Entry Delay").
- **U7 [024] option 1 default.** The IG worksheet marks option 1 on for both "NA" and "EN" lines
  (NA should be 60 Hz = off); the text is garbled. For this South African panel it should read
  ON (50 Hz). Good keypad check.
- **U8 Block width check for `times`.** Proven: count 4 at `(5, 1)` = the 4 delays. Per the
  probe, a larger count returns the following section's bytes. Optional proof that the block is
  exactly 4: read `(5, 1)` count 5 and see whether byte 5 equals partition 2 entry delay 1.
  Same trick could check `(5, 0)` count 7 (byte 7 should be partition 1 entry delay 1 = 030).
- **U9 Block reads across sections.** Because a larger count returns following sections, `(13,)`
  count 13 might return all 13 option bytes in one read. Not proposed (the catalog reads per
  setting address); worth a probe only if reads get slow.
- **U10 [982][010]/[020]** concern HSM2204/HSM2300 modules this system does not have
  (HS2064 E + HSM2HOST only per the README); the panel may answer with zeros or not at all.
  Could be hidden when the module is not enrolled (or dropped).
- **U11 Defaults for [012].** IG/QR give 000/000/006/060; RM V1.35 worksheet prints "003 000 006"
  and "001 000 002" for the keypad fields (three regional variants, columns not labelled).
- **U12 Range text.** RM says keypad lockout entries are "000 to 255 minutes" for the attempts
  field (copy error in the manual); treated as a count.

## 5. Excluded (and why)

- **[900] System Information**: not in the Python block. It is a stored read-only value (not an
  action): [900][000] control panel version, [900][001]-[016] keypads, [101]-[116] HSM2108,
  [201]-[216] HSM2208, [460] alternate communicator (TL280), [461] HSM2HOST, [481] HSM2955,
  [501]-[504] HSM2300, [521]-[524] HSM2204 (RM 8437-8460, IG ws 9596-9614, QR 1164-1180).
  Encoding: RM only says it holds model number, software version and hardware revision, shown
  as 4 digits where "1234" means version 12.34. The byte layout is unknown (likely BCD or
  binary pairs, perhaps more than one field), so it needs a **new kind** (e.g. `version`: show
  raw hex, then decode as "NN.NN" once probed). Suggested probe: read `(900, 0)` count 1 and
  count 4, `(900, 461)` and `(900, 460)`, and compare with the keypad's [900] display. Being
  read-only it would belong in a LOCKED area (or the existing communicator/info view).
  Unclear whether module sub-sections answer over ITv2 at all.
- **[005][901]/[902] Daylight Savings Begin/End**: not in my brief's list. Each is 5 values
  (month, week, day, hour, increment; RM 4902-4931). South Africa has no DST and [017] opt 6 is
  off by default, so low value; could be added later as `system_times` entries
  (`(5, 901)`/`(5, 902)` count 5, unproven).
- **[006] Installer Defined Access Codes** (installer/master/maintenance codes) and its
  sub-section **[006][005] Code Version** (a pin used to compute remote reset codes): secrets,
  hard rule 1. Already in `FORBIDDEN_SECTIONS` as `(6,)`.
- **Actions** in the neighbourhood (not catalogued): [901] walk test, [902] add/remove modules,
  [903] confirm modules, [904] placement test, [912] soak test, [989]-[999] defaults.
- Nothing in [012]-[025], [040]-[042], [982] holds a code, key or identifier: [041] is the code
  *length*, [015] opt 6 / [020] opt 7 are toggles about codes, not codes.
