# E7: Panel maintenance (design)

Status: **phase 1 (read-only) in test; phase 1b (menu + catalog: zones, wireless, keypads, times) built** on `feat/e1-disarm-pin-arm-code` (1.0.7). This document
is the design for the next steps. Decided with the user on 2026-12-12; review before building.

## 1. Goal

Show the panel's installer settings in Home Assistant **the way the keypad's installer menu is
organised** (`[*][8]` → section → sub-section), so a change made at the keypad can be followed
in HA, and later (phase 2) made from HA. One area at a time, never "all settings at once".

## 2. Phases

| Phase | What | Writes? |
|---|---|---|
| 1 (done) | Fixed screens: zone types, keypad function keys, partition times; read-only probe | never |
| 1b | **Menu tree + data-driven catalog**, read-only, area by area (Section 5) | never |
| 2 | Save enabled per area, after that area is verified read-only | yes, per rules in Section 7 |
| 3 (optional) | Own HA page with **tabs** (custom panel) instead of Configure menus | as phase 2 |

## 3. What the probe proved (2026-12-12, HS2064 E, TL280 V05.03)

| Section | Answers? | Notes |
|---|---|---|
| `[001][zone]` zone type | ✅ | 1 byte |
| `[861][001-005]` keypad 1 function keys | ✅ | 1 byte, **binary** (key 4 "22" = `0x16`) |
| `[005][001]` partition 1 times | ✅ | count 1 → 1 byte; **count 4 → 4 bytes** (entry 1, entry 2, exit, settle; confirmed at the keypad) |
| `[804][zone][003]` wireless "active while disarmed" | ✅ | `03` on zones 6 and 8 = **"Yes – 5s Delay"** (HSM2HOST V1.1 worksheet: list starts at `01` Not Active) |
| `[804][zone][016]` wireless event counter | ✅ | `01` = `001` (range 001-002, default 002; HSM2HOST worksheet) |
| `[804][zone]` (2-level) | ❌ no answer | only the 3-level option addresses answer |
| `[002][zone]` zone attributes | ✅ | 2 bytes, option N = bit N-1 LSB first (zone 6 `ad 00` = 1, 3, 4, 6, 8: **confirmed at the keypad**) |
| `[804][zone][001]` device options | ✅ | 2 bytes; byte 1 = options 1-8 (`09` = Alarm LED + Supervision); byte 2 (`24` on a PG4914) layout unknown |
| `[851][452]`/`[453]` TL280 integration options | ✅ | bit fields, option N = bit N-1 (`0x14` = options 3 + 5) |
| `[851][455]` integration server IP | ✅ | 4 bytes; a larger count returns the **following** sections too |
| `[851][456]` integration port | ✅ | 2 bytes big-endian (`0C00` = 3072) |

Consequences:
* A read with `count > 1` returns consecutive items/sections: one read can fetch a block.
* No panel rejection codes were seen for any read in read-only installer mode.
* The keypad stays silent during HA's installer session.

## 4. Screens: keypad-like menu tree

Configure → **Panel maintenance** → installer code (per session, never stored) → menu:

```
Panel maintenance
├── Zones                         [001] type, [002] attributes, labels
│   └── Zone N  (one screen per zone: type, attributes, label, wireless options if wireless)
├── System times                  [005] partition 1-8 delays, [005][000] system times
├── Keypads                       [861]-[876] function keys, keypad options [021]-[023]
├── Wireless devices              [804] per zone: [003] active while disarmed, [016] event counter, ...
├── Communicator (TL280)          [851] integration and reporting sections: READ-ONLY FOREVER
├── System options                [013]-[025] option toggles            (needs reference manual)
├── PGM outputs                   [007]/[009] (already read for PGM entities)
├── Probe (raw)                   fixed probe list, for diagnosis
└── Review changes → Save (phase 2) / Read again / Close
```

Each leaf screen: a short table "on the panel" (named value + raw bytes + read time), the fields,
and **Next**: back to the menu / review / read again / close. Fields use the right selector per
type (Section 6). HA's Configure forms have **no tabs**: the menu tree is the tab replacement
until phase 3.

**Read strategy:** a screen reads only its own sections, in one read-only installer session
(`_read_sections_session`), using block reads (`count`) where Section 3 shows they work. Reading
everything up front would mean a long session and many reads; per-screen keeps it fast.

## 5. Order of areas

| # | Area | Source of truth | Why first |
|---|---|---|---|
| 1 | Zones: type ✅, label ✅, attributes `[002]` | `zone_definitions.py`, reference manual | the zone plan (PIRs to 005) |
| 2 | Wireless devices `[804]` `[003]`, `[016]` | HSM2HOST V1.1 worksheet, PG4914 guide | last night's PIR changes |
| 3 | Keypad function keys ✅, keypad options | HS2LCD installation sheet | Instant Stay key |
| 4 | System times `[005]` ✅ | reference manual | done for partition 1 |
| 5 | Communicator `[851]` (read-only) | TL280 manuals V5.0 / V5.5 | check the HA link settings |
| 6 | System options, PGMs, others | **Neo reference manual (not in the repo yet)** | completeness |

Each area is finished only when its values are **confirmed against the keypad once** (as the
delays were). Until then its labels carry ⚠️.

## 6. Catalog format

The program code is generic; each setting is a catalog entry (Python dataclasses in
`maintenance_catalog.py`, so tests can import and check them):

```python
Setting(
    key="wireless_disarm_activity",
    title="Active while disarmed",
    address=lambda zone: (804, zone, 3),     # per zone / partition / keypad
    scope="zone",                            # zone | partition | keypad | system
    kind="choice",                           # choice | number | bits | text | hex | ip | port
    size=1,
    choices={1: "Not Active", 2: "Yes - No Delay", 3: "Yes - 5s Delay", ...},  # HSM2HOST
    unit=None,
    verified=False,                          # True once confirmed at the keypad
    writable=False,                          # phase 2 switch, per setting
    source="HSM2HOST V1.1 worksheet",
)
```

Kinds and their decoding:

| Kind | Bytes | Shown as | Example |
|---|---|---|---|
| `choice` | 1 | dropdown with names | zone type, function key |
| `number` | 1-2 | number box with unit | delays (s) |
| `bits` | 1 | checkboxes "option 1-8" with names | `[851][452]` `--3-5---` |
| `text` | n | text field | zone label |
| `hex` | n | text (hex) | codes are **never** read or shown |
| `ip` | 4 | `a.b.c.d` | `[851][455]` |
| `port` | 2 | number, big-endian | `[851][456]` |

**Never in the catalog:** access codes and keys (`[851][450]`/`[451]` and their session copies,
`[006]` installer/master codes, user codes, Type 1/2 keys). Tests assert none of these addresses
appear.

## 7. Phase 2 rules (writing)

* Per setting `writable=True` only after `verified=True`.
* Refused while armed, in exit delay, or not connected; only `ConfigurationEnter(read_write=1)`
  for the session that writes, nothing else in it.
* Confirm step "before → after" (exists), then write, **read back and compare**, show the
  result, log before/after (never codes).
* First write test on a harmless setting (a zone label), then one zone type, then the rest.
* **Communicator `[851]`: never writable** (a wrong value cuts HA off from the panel).
* Every write is also recorded by the user in the system's programming log (LocalHomeServer
  `Hardware/dsc-alarm-programming.md`).

## 8. Open points

* ~~`[804][zone][003]` list start~~: settled from the HSM2HOST worksheet (`01` = Not Active).
* Sources (LocalHomeServer `Infrastructure/Hardware/manuals/`, git-ignored): **Neo Reference
  Manual V1.35, document 29009812R005** (main source; its "Feature Changes" chapter lists V1.31,
  the panel's firmware: only a burglary-verification fix): `[001]` zone types, `[002]` zone
  attributes, `[005]` partition timers, `[013]`-`[025]` system options, worksheets from page 159.
  Reference Manual V1.1 R001/R002 (older, superseded). HSM2HOST V1.1 (`[804]` options), HS2LCD
  sheet (`[861]`), TL280 V5.0/V5.5 (`[851]`). Each area is still confirmed once against the
  keypad before its ⚠️ is removed.
* Labels: reading works via `NotificationLabelText`; writing labels is a different message
  (phase 2 research).
* Phase 3 (tabs) only if the Configure menus feel limiting: needs a custom panel + websocket API.
