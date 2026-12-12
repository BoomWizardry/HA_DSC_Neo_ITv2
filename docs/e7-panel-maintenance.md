# E7: Panel maintenance (design)

Status: **phase 1 (read-only) in test; phase 1b (menu + catalog: zones, wireless, keypads, times) built; phase 1c (DSC Panel sidebar page) built** on `feat/e1-disarm-pin-arm-code` (1.0.7). This document
is the design for the next steps. Decided with the user on 2026-12-12; review before building.

## 1. Goal

Show the panel's installer settings in Home Assistant **the way the keypad's installer menu is
organised** (`[*][8]` → section → sub-section), so a change made at the keypad can be followed
in HA, and later (phase 2) made from HA. One area at a time, never "all settings at once".

## 2. Phases

| Phase | What | Writes? |
|---|---|---|
| 1 (done) | Fixed screens: zone types, keypad function keys, partition times; read-only probe | never |
| 1b (done) | **Menu tree + data-driven catalog**, read-only, area by area (Section 5) | never |
| 1c | **DSC Panel sidebar page** (custom panel + websocket API) over the same catalog, read-only (Section 9) | never |
| 2 | Save enabled per area, after that area is verified read-only, on the sidebar page | yes, per rules in Section 7 |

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
* ~~Phase 3 (tabs)~~: moved forward as phase 1c (Section 9): the user found the Configure
  dialogs fiddly (2026-12-12).

## 9. Phase 1c: DSC Panel sidebar page

Decided 2026-12-12 after using phase 1b on the panel: the options-flow dialogs (radio button +
Submit per step, no icons, one item at a time) are too fiddly for maintenance work.

**Mockup:** clickable design (private artifact "DSC Panel page mockup", owner only), with the
real zones, function keys, times and TL280 values. To be reviewed by the user before any code.

**Page**

* Sidebar entry **DSC Panel** (shield icon), **admin only**, registered by the integration when
  it loads (`panel_custom` / `frontend.async_register_built_in_panel`), removed on unload.
* Header: connection, armed state, time of the last read, *Read from panel*, *End session*.
* Start screen: installer code (held in the backend session for this visit only, never stored
  or logged), *Start read-only session*. Armed: everything read-only with a banner, no reads.
* Tabs with icons: **Zones** (cards: door / motion icon, name, type, PG4914 badge, "changed"
  mark; a click opens a side panel with type `[001]`, attributes `[002]` as toggle chips, and
  for wireless zones `[804]` active while disarmed, event counter, device options 1-8),
  **Keypads** (`[861]` function keys), **System times** (`[005]`, with a one-line meaning per
  delay), **Communicator** (TL280 `[851]` shown only, lock icon, never writable).
* Changes bar at the bottom: count, *Review changes* (list "before → after" with Undo per
  change), *Discard all*, *Save to panel* disabled until phase 2.

**Backend (websocket commands, admin only)**

* `dsc_neo_itv2/maintenance/start` (code) → session id; `…/catalog` (areas, settings, names,
  verified flags from `maintenance_catalog.py`); `…/read` (area, items) → decoded values + raw;
  `…/end`. Reuse `coordinator.async_read_sections` / `async_read_maintenance` and
  `_check_maintenance_allowed`; `FORBIDDEN_SECTIONS` stays enforced in the backend.
* Pending edits live in the page only (phase 1c writes nothing); the backend has no write
  command until phase 2.

**Frontend**

* One JavaScript web component (Lit, bundled into one file under `frontend/`), HA's own
  components and theme variables (dark/light), MDI icons. No build step on the HA box.

**Tests**

* pytest for the websocket commands (admin check, code never echoed or stored, armed refusal,
  forbidden sections, decode); the page is checked in the browser on the real panel.

**Growth (user, 2026-12-12):** the tab list grows with each catalog area until the page covers
the installer programming the user needs without DLS. Tabs stay in the keypad's section order
and get groups once there are more than ~8 (e.g. *System*: options, times, codes-free settings;
*Devices*: zones, wireless, keypads, modules; *Outputs*: PGMs; *Communication*: TL280, read-only;
*Logs*: event buffer, troubles). Not planned: firmware updates, module enrolment and anything
touching access codes (DLS or the keypad stay the tool for those). **Configuration snapshot**
(accepted 2026-12-12): a read-only button saves all catalog areas to a JSON file in HA's config
folder (no codes), to compare before and after keypad changes; being under `/config`, it is in
the daily HA backups.

**Old maintenance menu:** stays until the page works on the panel; then the options flow keeps
only a hint pointing to the sidebar page.

## 10. Hidden settings

Some catalog settings are read from the panel but are not shown on the DSC Panel page and are
not stored in snapshots, for a given device kind. The list lives in `maintenance_catalog.py`
(`HIDDEN_SETTINGS`, device kinds in `DEVICE_KINDS`); each entry carries the reason, the evidence
and the date. To put a setting back, delete its entry (and this table row). The compare view
skips a setting hidden on either side, so older snapshots that still contain it show no
difference.

| Setting | Hidden for | Since | Why | Evidence |
|---|---|---|---|---|
| `wl_event_counter` (Event counter, `[804][zone][016]`) | Wireless door/window contacts (option 2 Reed Switch on) | 2026-12-12 | A motion-sensor (PIR) setting; on a door contact `[016]` has no known meaning | Zone 2 (door) stayed `02` through 5 opens/closes; zone 3 (door) read `03`, once `0c`, then `03` again with no keypad change |

### Never read (codes)

Not to be confused with the hidden list above: these sections hold codes and are **never
requested from the panel**, permanently. They are not in the catalog, and the backend skips any
read under them even if a catalog entry pointed there (`FORBIDDEN_SECTIONS` in
`maintenance_catalog.py`, checked again in `panel.py`; both covered by tests). Not meant to be
revisited.

| Section | Holds |
|---|---|
| `[006]` | Installer and master codes |
| `[851][450]` / `[451]` | TL280 integration access code, session 1 (on a Type 1 panel `[450]` is the 8-digit key) |
| `[851][477]` / `[478]` | The same code pair, integration session 2 |
| `[851][504]` / `[505]` | The same code pair, integration session 3 |
| `[851][531]` / `[532]` | The same code pair, integration session 4 |

Other secrets never reach the page: user codes are not installer-programming sections; the
installer code typed on the page is kept only in memory for that page session; the stored user
PIN and keys live in the HA config entry and are never read or written by the page or snapshots.
