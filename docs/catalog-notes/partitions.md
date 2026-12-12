> Extraction notes for the catalog (E7 phase 1d, 2026-12-12), kept for the one-by-one review: defaults, manual line numbers (`rm135.txt` = text of the Neo Reference Manual V1.35), uncertainties and excluded sections. The Python blocks are now in `custom_components/dsc_neo_itv2/catalog_*.py`; nothing here is verified at the keypad yet.

# Catalog group: PARTITIONS (Neo RM V1.35, sections 1xx-2xx)

Sources read: `rm135.txt` TOC lines 332-334; descriptions 6932-7058; worksheets 10526-10990;
labels 4090-4124, 4229-4246, worksheet 8929-8960, ASCII chart 14810-14830;
`ig.txt` 4999-5082 (descriptions), 7813-7830 (worksheet with defaults).

Stored installer sections in the 1xx-2xx range (top level) are only:
`[151]`-`[158]` partition auto-arm/disarm, `[200]` partition mask, `[201]`-`[208]` partition
zone assignment. `[100]`-`[108]` and `[201]`-`[208][001]`-`[004]` in the TOC are **sub-sections
of `[000]` Label Programming** (address `(0, 100)`, `(0, 101..108)`, `(0, 201..208, 1..4)`), not
top-level sections; see "Labels" below. Note the clash: top-level `[201]` = zone assignment,
`[000][201]` = command output labels.

## 1. Area proposal

| Field | Value |
|---|---|
| Area key | `partitions` |
| Sidebar title | Partitions |
| MDI icon | `mdi:view-grid-outline` (alternative `mdi:floor-plan`) |
| One item | one partition, 1-8 (HS2064 E supports 8, RM line 7023) |
| Item list | the **enabled partitions**: bits set in `[200][001]` (partition 1 is always on, RM 7016). Read `[200][001]` once, list partitions whose bit is set. The existing `times` area (`[005][001]-[008]`, item = partition) should use the same list. |
| LOCKED | **Yes, recommended for phase 2 (at least for zone assignment).** Clearing a zone bit in `[201]-[208]` makes the panel stop supervising that zone without any alarm (RM 7052-7054), and clearing a partition in `[200]` removes it. Too easy to break the system silently from a sidebar. The auto-arm timers are harmless, so if phase 2 wants them writable, split into `partitions` (auto-arm, unlocked) + `partition_zones` (locked). |

Per partition vs system-wide:

- **Per partition (item = p):** `[150+p][001]` auto-arm times, `[150+p][002]` auto-disarm times,
  `[150+p][003]` holiday schedule, `[150+p][004]`-`[007]` timers, `[200+p][001]-[016]` zone
  assignment, label `[000][100+p]`, command output labels `[000][200+p][001]-[004]`.
- **System-wide (item 1):** `[200][001]` partition enable mask, system label `[000][100]`.
  The mask is in the Python block as area `"system"` (item 1, `lambda _i: (200, 1)`) because
  repeating it for every partition item would read the same byte 8 times. If no `system` area
  exists yet, the flow can read it as the item-list source for `partitions` and show it at the
  top of the page. Rename the area string to taste.
- Related per-partition settings **outside** this group (for whoever builds the page):
  `[005][001]-[008]` entry/exit/settle (already area `times`), `[005][900]` bell delay partition
  mask (system), `[311]-[318]` partition call directions (comms group), `[861]-[876][000]`
  keypad partition mask (keypads group), PGM partition assignment (PGM group).

## 2. Python block

Paste into `CATALOG` (keypad order: `[151]..` then `[200]` then `[201]..`). Auto-arm/disarm
times (`[15x][001]`/`[002]`) are NOT included: they need a new kind (see Uncertainties U1).

```python
PARTITION_BITS: dict[int, str] = {n: f"Partition {n}" for n in range(1, 9)}

HOLIDAY_BITS: dict[int, str] = {n: f"Holiday {n}" for n in range(1, 5)}

# HS2064 E: 64 zones = zone groups 001-008. Groups 009-016 (zones 65-128) exist
# only on the HS2128; raise this for a 128-zone panel.
PARTITION_ZONE_GROUPS = 8
```

```python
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
```

All entries are `verified=False` (the default). `digits` is irrelevant (no `choice` here).
The `s=s` / `g=g` default-argument trick follows the existing `fkey_{k}` pattern.

## 3. Per-setting table

| Key | Section (item p) | offset/size, count | Kind | Default | RM lines |
|---|---|---|---|---|---|
| `partition_mask` | `(200, 1)` | 0 / 1, count 1 | bits 1-8 | partition 1 on, 2-8 off (zones 1-8 on P1 by default; worksheet shows P1 fixed) | 7009-7030, 10852-10870; ig 5053-5070 |
| `autoarm_holidays` | `(150+p, 3)` | 0 / 1, count 1 | bits 1-4 | all Off (ig worksheet "R Off") | 6960-6962, 10556-10565; ig 7826-7830 |
| `autoarm_prealert` | `(150+p, 4)` | 0 / 1, count 1 | number, min, 1-255 | 004 | 6964-6971, 10567 |
| `autoarm_postpone` | `(150+p, 5)` | 0 / 1, count 1 | number, min, 0-255 | 000 | 6973-6984, 10569 |
| `noactivity_arm` | `(150+p, 6)` | 0 / 1, count 1 | number, min, 0-255 | 000 | 6986-6999, 10571 |
| `noactivity_prealert` | `(150+p, 7)` | 0 / 1, count 1 | number, min, 0-255 | 001 | 7001-7007, 10575 |
| `zones_group_1`..`_8` | `(200+p, g)`, g = 1..8 | 0 / 1, count 1 each | bits 1-8 = zones (g-1)*8+1 .. g*8 | P1: group 1 = 0xFF (zones 1-8), all other groups/partitions 0x00 | 7032-7054, 10872-10990; ig 5072-5082 |

Zone assignment byte layout: one byte per zone group, bit 0 (option 1) = lowest zone of the
group. Zone z of partition p lives at `(200+p, (z-1)//8 + 1)`, bit `(z-1) % 8`.
64 zones = 8 bytes = 8 reads per partition (16 bytes/reads for 128 zones). With 1 enabled
partition that is 8 reads; worst case 8 partitions x 8 = 64 reads.

Not in the block (needs a kind), but for completeness:

| Setting | Section | Default | RM lines |
|---|---|---|---|
| Auto-arm times (8 entries: "24-Hour", Sun..Sat) | `(150+p, 1)` | 9999 (= disabled) each | 6938-6947, 10531-10541 |
| Auto-disarm times (8 entries, same layout) | `(150+p, 2)` | 9999 each | 6949-6958, 10543-10554 |

## 4. Uncertainties

- **U1 Auto-arm/disarm times need a new kind `hhmm`.** Keypad entry is 4 digits HH:MM per day,
  8 entries per sub-section (worksheet lists "24-Hour", then Sunday..Saturday; "24-Hour"
  presumably = every day). Default `9999` = disabled; valid 0000-2359. A binary hour byte
  could never hold 99 sensibly, so the panel likely stores each time as **2 BCD bytes**
  (`0x99 0x99` = off, `0x23 0x59` = 23:59), i.e. 16 bytes per sub-section, readable as one
  block `(150+p, 1)` with `read_count` 8 (entries) or 16 (bytes): unknown which the ITv2 read
  count counts. This contradicts the "values are binary" rule proven for timers, so it must be
  checked at the keypad (program one time, read raw). Proposed decode: per entry
  `f"{b0:02x}:{b1:02x}"`, `99:99` -> "off". Until then: leave out.
- **U2 Holiday schedule `[15x][003]`.** The worksheet heading says "(3-digit decimal)" (ig also
  adds "(000-255 minutes)", clearly a copy error) but the boxes are four On/Off toggles. Assumed
  a bit mask, bit 0 = Holiday 1. Could instead be one value 0-4; check raw at the keypad.
- **U3 Zone assignment read size.** Each zone group is assumed to be its own sub-section, one
  byte, read with count 1. A single read of `(200+p, 1)` with `read_count=8` returning all
  groups would cut 8 reads to 1, but it is unproven that a read crosses sub-section
  boundaries (the proven `[005][001]` block is 4 values inside ONE sub-section). Try it on the
  panel; if it works, switch to one read + `offset=g-1`.
- **U4 Groups 009-016 on an HS2064 E.** Probably answered with an error/no data; not read
  (`PARTITION_ZONE_GROUPS = 8`).
- **U5 `[200][001]` address.** Assumed two-level `(200, 1)`, consistent with `(5, p)`. Bit 0
  for partition 1 is assumed always set; the flow should still list partition 1 if the bit
  reads 0.
- **U6 Timer ranges.** Pre-alert valid 001-255 (RM 6966), others 000-255. Units minutes per
  RM; the old/new RM agree. Binary storage assumed (as proven for `[005]`).
- **U7 Area "system".** `partition_mask` uses area `"system"`, which does not exist in `AREAS`
  yet; caller decides whether to create it or fold the mask into `partitions`.

## Labels (notes only, not in the Python block)

- Addresses: system label `[000][100]` -> `(0, 100)`; partition labels `[000][101]-[108]`
  -> `(0, 100+p)`; partition command output labels `[000][201]-[208][001]-[004]`
  -> `(0, 200+p, o)` (o = command output 1-4). Zone labels `[000][001]-[128]` -> `(0, z)`.
  `[000][000]` is language selection (2-digit, default 01 English; a `choice` candidate).
- Length: system label 1 x 14 characters (RM 4232, worksheet 8929). Partition labels:
  description says 14 x 2 (RM 4237) but the worksheet says 1 x 14 (RM 8931): conflict, expect
  28 bytes and show line 2 only if non-blank. Command output labels 2 x 14 (RM 4245, 8944).
- Encoding (RM ASCII chart 14810-14830): one byte per character. Codes 32-127 are ASCII
  (32 = space assumed, the chart starts at 33 `!`); codes 160-253 are DSC-specific glyphs
  (accented/Cyrillic/Greek etc., not reliably Latin-1). Expect fixed-length fields padded with
  spaces (guess; could be 0x00).
- Proposed kind `text`: `size` = 14 or 28, `read_count` = bytes (or characters, same thing);
  decode bytes 32-126 as ASCII, anything else as `?` (or a lookup table later), split into
  14-char lines, `rstrip()` each line. Unverified whether ITv2 serves labels through the normal
  installer-section read or a separate label command.

## 5. Excluded

| Section | Reason |
|---|---|
| `[15x][001]` / `[15x][002]` auto-arm / auto-disarm times | needs new `hhmm` kind (U1), not invented |
| `[000][100]`, `[000][101]-[108]`, `[000][201]-[208][001]-[004]` labels | need new `text` kind; notes only, as asked |
| `[201]-[208][009]-[016]` zone groups 65-128 | not present on HS2064 E (U4) |
| Codes/keys/actions | none exist in 1xx-2xx; nothing sensitive found in this group |
