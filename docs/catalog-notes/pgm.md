> Extraction notes for the catalog (E7 phase 1d, 2026-12-12), kept for the one-by-one review: defaults, manual line numbers (`rm135.txt` = text of the Neo Reference Manual V1.35), uncertainties and excluded sections. The Python blocks are now in `custom_components/dsc_neo_itv2/catalog_*.py`; nothing here is verified at the keypad yet.

# Catalog group: PGM OUTPUTS ([007]-[011])

Sources: RM = `rm135.txt` (Neo Reference Manual V1.35), IG = `ig.txt` (installation guide
worksheets). Line numbers refer to those text files.

## 0. Background: how many PGMs, how the address is formed

- **On-board PGMs on an HS2064 E: 4** (PGM 1-4). RM 655 ("up to 4 programmable outputs on the
  alarm controller"), RM 1120-1124 and 1546-1553 (terminals PGM1-PGM4: PGM 1/3/4 = 50 mA,
  PGM 2 = 300 mA; PGM 2 can also be an input: 2-wire smoke, 24 h silent/audible input).
  The "2 or 4 PGMs" in RM 5010 is the HS2016 (2) versus the larger boards (4).
- **Modules add more** (numbering 1-164): HSM2204 high-current output module (4 outputs, up to 4
  modules) and HSM2208 8-output expander (up to 16 modules). The [011] worksheet (RM 10080-10260,
  IG 7401-7600) pairs PGM numbers with modules, but the PDF-to-text layout is garbled. Best reading:
  PGM 1-4 = panel, PGM 5-20 = HSM2204 #1-#4 (4 each), PGM 37-164 = HSM2208 #1-#16 (8 each,
  16 x 8 = 128 = 164 - 36). PGM 21-36: not clear in the worksheet ⚠️ (maybe reserved).
- Keypad P/Z terminals used as an output are **not** PGM 1-164. They belong to the keypad
  (`[861]-[876]` subsection `[011]` zone/PGM number, `[012]` local PGM pulse time, keypad
  option 3 "5th terminal is PGM output", HS2LCD sheet lines 224-263): keypads group, not here.
- **Address**: section, then the 3-digit PGM number: `[009][001]` = type of PGM 1 -> `(9, 1)`,
  `[010][004]` = attributes of PGM 4 -> `(10, 4)`. Subsection `[000]` in [007], [008], [010] is a
  system-wide value (main bell partitions, timer base, main bell mask) -> `(7, 0)`, `(8, 0)`,
  `(10, 0)`. A `0` as an address part is unproven ⚠️ (all proven addresses use 1+).

## 1. Area proposal

### Area A: `pgm`
- Sidebar title: **PGM outputs**. Icon: `mdi:electric-switch` (alternative `mdi:export`).
- **One item = one PGM output, PGM 1-164.** Address `(section, pgm)`.
- **How to list the items (N):** a fixed count of **4** (the on-board PGMs), plus an option for
  extra module PGM numbers if a HSM2204/HSM2208 is ever enrolled. Do **not** use "only PGMs whose
  type is not Null": the factory default type for PGM 3-164 is **101 (Bell Follower)**, not 100
  (RM 9760, IG 7071), so unused module slots never read as "not used" and the filter would list
  all 164 (and reading 164 x 4 sections is slow). If the module list from the panel is known to
  the integration later, list panel 1-4 + the PGM ranges of enrolled modules.
- **LOCKED: no, but treat with care.** PGM types 103/104/134/135 change PGM 2 between output and
  fire/alarm input; phase 2 should at least warn on [009] for PGM 2. Reading is harmless.

### Area B: `pgm_system` (system-wide PGM/bell values)
- Sidebar title: **Main bell & PGM timer**. Icon: `mdi:bullhorn`.
- **One item = the whole system (item 1).** The three `[000]` subsections do not depend on a PGM,
  so they should not be repeated on every PGM item. (Alternative: show them as a header block of
  the `pgm` area; that needs page code support.)
- **LOCKED: yes (recommended).** Clearing a main bell partition or a mask bit silently stops the
  siren for those alarms; a sidebar is not the place to change that.

## 2. Python block

Needs no new kind for most entries. Notes on what is not covered by the existing `Setting`:
- `pgm_timer` unit is seconds **or** minutes depending on `pgm_timer_minutes` (dynamic unit:
  not supported; title says so).
- `pgm_attributes` option names depend on the PGM type (`pgm_type`). The block gives a generic
  dict for the existing `bits` kind, plus `PGM_ATTRIBUTE_BITS_BY_TYPE` for a future type-aware
  describe ("bits whose names depend on another setting of the same item"); no code proposed.
- `[011]` byte layout is a guess (see Uncertainties); entries are marked ⚠️.

```python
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

PARTITION_BITS: dict[int, str] = {n: f"Partition {n}" for n in range(1, 9)}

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
    **{t: _CMD for t in range(121, 125)},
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
    **{t: _ZONE_FOLLOW_GROUP for t in range(201, 217)},
}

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
            source="RM [010][001]-[164]",
            help="Behaviour toggles; options 4-16 mean different things per type."),
    # [011]: three values per PGM; layout unproven (see notes). Guess: one block.
    *(
        Setting(name, title, "pgm", lambda p: (11, p), "number",
                read_count=3, offset=i, minimum=0, maximum=maximum,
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
```

`verified` is left at its default `False` on every entry. Add `"pgm"` and `"pgm_system"` to
`AREAS`, and `"pgm_system"` to `LOCKED_AREAS` if Area B is accepted locked.

## 3. Per-setting table

| key | section | read (count) / offset / size | kind | default | lines used |
|---|---|---|---|---|---|
| bell_partitions | (7, 0) | 1 / 0 / 1 | bits 1-8 | RM text: all partitions; worksheets: partition 1 only ⚠️ | RM 4983-4987, 9634-9637; IG 6919-6922 |
| pgm_timer_minutes | (8, 0) | 1 / 0 / 1 | bits {1} ⚠️ | not given (expect seconds) ⚠️ | RM 4998-4999, 9643-9644; IG 6928-6929 |
| bell_mask | (10, 0) | 1 / 0 / 1 | bits 1-5 | all on (opts 1-5) | RM 5383-5418, 9840-9844; IG 7124-7132 |
| pgm_partitions | (7, p) | 1 / 0 / 1 | bits 1-8 | partition 1 on, others off | RM 4989-4994, 9639-9641; IG 6924-6926 |
| pgm_timer | (8, p) | 1 / 0 / 1 | number 1-255 | 005 | RM 5001-5005, 9646-9650; IG 6931-6935 |
| pgm_type | (9, p) | 1 / 0 / 1 | choice (3 digits) | PGM 1: 121, PGM 2: 156, PGM 3-164: 101 | RM 5007-5375, 9712-9762; IG 7028-7072 |
| pgm_attributes | (10, p) | 1 / 0 / 2 | bits 1-16 | by type (below) | RM 5420-5950, 9845-10020 ("16-Bit Toggles" 10019-10021); IG 7134-7310 |
| pgm_follow_zone | (11, p) | 3 / 0 / 1 ⚠️ | number 0-128 | RM V1.35: 000; IG: 001 ⚠️ | RM 5960-5962, 10080-10090; IG 4345-4346, 7404-7406 |
| pgm_prox_user | (11, p) | 3 / 1 / 1 ⚠️ | number | RM: 000; IG: 001 ⚠️ | RM 5968-5972; IG 4347-4349 |
| pgm_schedule | (11, p) | 3 / 2 / 1 ⚠️ | number 0-4 | RM: 000; IG: 001 ⚠️ | RM 5974-5978; IG 4350-4351 |

**Attribute defaults by type** (IG worksheet 7134-7310, "R" = on, "o" = off; the column layout is
garbled, so treat as a guide ⚠️): option 1 True Output = **on** for every type that has it.
Option 2 Timed = **off** for 111, 121-124, 132, 155, 156, 157, 161, 176, 200, 201-216;
**on** for 149 and 184. Option 3 Code Required: 103 off; 121 on; 122-124 off ⚠️ (inconsistent
rows). Event options: 111 opts 9, 10, 12, 13, 14 on (11 Door Chime: not shown, probably off);
149 opts 4-14 all **off**; 155 opts 4-16 all on; 156 opts 4-15 all on; 157 opts 9, 10 on;
161 opts 9, 10 on; 201-216 terminals 9-16 all on.

**Factory PGM setup on the board**: PGM 1 = Command Output 1 (`[*][7][1]`), PGM 2 = Latched
System Event (strobe), PGM 3/4 = Bell Follower, all on partition 1, timer 5 s (if base = s).

## 4. Uncertainties (8)

1. **`[011]` layout.** The worksheet shows three columns per PGM (follow zone, prox user,
   schedule), but whether the panel returns them as one block (count 3), as sub-addresses
   `(11, p, 1..3)`, or as a single type-dependent value is unknown. Worse, V1.35 allows prox user
   **0002-1000** (RM 5971-5972), which does not fit a byte; the older IG says 002-095
   (IG 4348). If it is 2 bytes the block is count 4: zone @0, user @1-2 (size 2), schedule @3.
   Recommend: read `(11, 1)` with count 4 once and log the raw bytes, then fix the entries.
   Defaults differ too (000 in V1.35, 001 in IG).
2. **`[008][000]` timer base encoding.** The worksheet offers "Minutes / Seconds"; whether it is a
   toggle byte (option 1 = minutes?) or a 2-value choice, and the default, are not given.
   Show raw until checked at the keypad.
3. **`[007][000]` default** contradicts itself: description says all partitions on (RM 4986),
   both worksheets mark only partition 1 (RM 9634-9637, IG 6920-6922).
4. **Address part `0`** for the `[000]` subsections ((7, 0), (8, 0), (10, 0)) is unproven.
5. **Module PGM numbering** (PGM 5-20 HSM2204, 37-164 HSM2208, 21-36 ?) is read from a garbled
   worksheet.
6. **PGM type list errors in the RM**: 132 appears twice (Holdup Output and 24-Hour Audible
   Input); the worksheets show 24-Hour Audible Input = **135** (RM 9726, IG 7044), used here.
   **133 Burglary Verified** appears only in the attribute worksheet (RM 9901, IG 7173), not in
   the type list: kept with ⚠️.
7. **Attribute option 2 on type 161** is described inverted ("ON = until code", RM 5838-5841),
   unlike every other type; and 165/166 call option 1 "True Output/Latched Output" (probably a
   typo for Inverted). Defaults by type (table above) come from a garbled worksheet.
8. **[010] size 2** is taken from the worksheet "(16-Bit Toggles)" (RM 10020) and options up to 16
   (type 155, 201-216); same pattern as `[002]`, but not yet seen on the panel.

## 5. Excluded / elsewhere

- No secrets in this group. `[011]` prox user holds a **user number** (not a code): included.
- Actions: none in [007]-[011]. Related actions elsewhere, not catalogued: `[*][7][1-4]` command
  output activation, `[*][7][2]` sensor reset, keypad function `[31]` Local PGM Activate, DLS
  "Remote Operation" (type 176) commands, `[902]`/`[903]` module add/confirm for HSM2204/2208.
- PGM-related values in other groups (for those catalogs, not duplicated here):
  - `[018]` option 3 "Armed Status PGM ON at end of exit delay" (RM 6377-6392), system options.
  - `[021]` option 5 "PGM Blanking" (RM 6614-6622; text shows "55", likely option 5 ⚠️).
  - `[601]-[604]` schedules that command outputs / type 166 follow (RM 8277-8310), and schedule
    labels (RM 4251).
  - Keypad `[861]-[876]` `[011]` zone/PGM number, `[012]` local PGM pulse time, keypad option 3
    (HS2LCD sheet 224-263).
  - Module labels for HSM2204/HSM2208 (`[802]` labels area, HSM2HOST IM 724, 751): labels group.
