# E7: Panel maintenance (design)

Status: **phase 1 (read-only) done and released in 1.1.0** (phases 1 to 1f, every menu checked on the panel, 2026-12-12); writing to the panel is phase 2. This document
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
│   └── Zone N  (one screen per zone: type, attributes, label, wireless section replies)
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

## 10. Wireless settings and snapshot compatibility

The Zones tab shows the configured zone type. A reply to a wireless
settings request does not establish enrollment. A wired zone can return
option 2 (Reed Switch), and a panic button and camera PIR can both return
`08 24`. The meaning of the second byte remains unverified.

The collapsed **Wireless data [804]** section shows raw replies and their
addresses when expanded. New snapshots retain all four results, including
unanswered fields. Comparisons still skip fields marked hidden by older
snapshots. No device ID or camera request is added.

**Codes tab (user decision 2026-12-12).** These sections stay out of every session read,
snapshot and compare, but the page's **Codes** tab can show them on demand
(`panel/reveal_codes`, list `CODE_SECTIONS` in `maintenance_catalog.py`; a test keeps it inside
`FORBIDDEN_SECTIONS`). Safeguards: an open session of the same admin user; the installer code
**typed again** (the stored code is never used) and checked by the panel when it opens the
installer session; **and the master code** (user, 2026-12-12), which HA compares in constant time
with the first `[041]` digits (4/6/8) of `[006][002]` read in the same session (the rest of the
8 places is filler, not always A or F: seen on this panel): on a mismatch nothing is sent, three mismatches lock
the tab until a new session, and if the panel withholds `[006][002]` from the installer session
the tab says so and shows nothing; refused while debug logging is on for the integration or the websocket API
(either would write the values to HA's log); the answer is sent once and not kept in the
session, snapshots or logs (one INFO line without values); on the page the values live outside
the page state, stay masked until tapped and are wiped after 2 minutes, on End session and when
the page closes. Recommendation recorded: not reading codes at all is safer; the user chose the
gated view.

### Not read on this panel

Settings from the manuals that this panel does not have (or that only apply to devices not
installed). They are not read at all (`NOT_READ_SETTINGS` in `maintenance_catalog.py`, including
the original evidence); delete an entry to read the setting again.

| Settings | Why | Evidence |
|---|---|---|
| TL280 `comm_dls_out_port`, `comm_receiver_group_1`/`_2`, `comm_eth_rx1`/`rx2` options and supervision, `comm_s1`/`s2_notify_control`, `comm_retry_timeout`, `comm_log_sync_timeout`, `comm_inactivity_timeout`, `comm_lifestyle_reset`, `comm_debug_port` (14) | Not on TL280 firmware V05.03 (the manual describes V5.5) | Full read 2026-12-12: no answer |
| Wireless `wl_image_brightness`, `wl_image_contrast`, `wl_detection_range`, `wl_detection_sensitivity`, `wl_camera_toggles`, `wl_shock_sensitivity` (6) | Only for PowerG cameras and shock sensors; none on this system | Full read 2026-12-12: every door contact and PIR answered `01` |

### Never read (codes)

These sections hold codes and are **never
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
| `[301]`, `[402]` | Monitoring and DLS phone numbers |
| `[310]` | Account codes |
| `[403]`, `[404]`, `[407]` | DLS access code, DLS/SA panel ID, SA access code |
| `[851][422]` | TL280 integration identification number |
| `[851][423]` | Integration access code (Type 1 key), group 1 |
| `[851][700]` / `[701]` | Type 2 integration keys |

Other secrets never reach the page: user codes are not installer-programming sections; the
installer code typed on the page is kept only in memory for that page session; the stored user
PIN and keys live in the HA config entry and are never read or written by the page or snapshots.

## 11. Phase 1d: every installer section (read-only)

All stored installer settings of the Neo reference manual V1.35 (plus the HS2LCD, HSM2HOST and
TL280 sheets) are in the catalog, except codes, identifiers, phone numbers and actions. Still
**read-only**; writing stays phase 2. Every new entry is `verified=False` (⚠️ on the page) until it
is compared with the keypad; that review goes area by area.

| Tab | Areas (catalog) | Items | Settings | Locked |
|---|---|---|---|---|
| Zones | `zones` (+ door chime sound `[861][1xx]`), `wireless` (+ `[804][z][002]`, camera/shock subsections) | enabled zones | 3 + 10 | no |
| Partitions | `partitions` (auto-arm timers, holidays, zone assignment `[201]`-`[208]`), `times` | enabled partitions | 13 + 4 | no |
| System | `system` (`[012]`, `[013]`-`[025]`, `[040]`-`[042]`, `[982]`, partition mask `[200]`), `system_times` (`[005][000]`, `[005][900]`), `pgm_system` (main bell `[007]`/`[008]`/`[010]` `[000]`) | 1 | 26 + 7 + 3 | no |
| PGM outputs | `pgm` (`[007]`-`[011]` per PGM; attribute names follow the PGM type) | PGM 1-4 (on board) | 7 | no |
| Keypads | `keypads` (`[86x]` function keys, partition, options, PGM pulse) | keypad 1 | 15 | no |
| Wireless system | `wireless_system` (`[804][801]`/`[802]`/`[810]`/`[841]`) | 1 | 6 | no |
| Communicator | `communicator` (TL280 `[851]`: Ethernet, system options, receivers 1-2, integration sessions 1-2, timeouts) | 1 | 73 | yes |
| Reporting | `event_reporting` (`[308]`, `[309]`), `comm_options` (`[377]`, `[380]`-`[385]`), `dls` (`[401]`, `[405]`, `[406]`, `[410]`) | 1 | 28 + 23 + 8 | yes |
| Receivers | `receivers` (`[300]` path, `[350]` format) | receivers 1-4 | 2 | yes |
| Zone reporting | `zone_reporting` (`[307]`) | enabled zones | 1 | yes |
| (no tab) | `wireless_sirens` `[804][551+]`, `wireless_keys` `[804][601+]` | none until enrolment detection exists (none enrolled here) | 6 + 8 | no |

In total 243 settings. Structure: types in `catalog_types.py` (`Area`, `Setting`; new kind `hhmm`
for HH:MM entries, ⚠️ BCD or binary unproven; `bits_by` for option names that depend on another
setting); one module per group (`catalog_system.py`, `catalog_partitions.py`, `catalog_pgm.py`,
`catalog_devices.py`, `catalog_comms.py`); `maintenance_catalog.py` lists the areas and joins the
catalog. The page builds its tabs and read order from the area list; areas merged into another
tab show as titled parts of each item card.

**Never read** grew with this phase (Section 10 table): phone numbers `[301]`/`[402]`, account codes
`[310]`, DLS/SA codes and panel ID `[403]`/`[404]`/`[407]`, TL280 integration ID `[851][422]`,
group 1 key `[851][423]`, Type 2 keys `[851][700]`/`[701]`. A test runs every setting for every
item its area can have and checks none reaches a never-read section.

**Open questions to settle on the panel** (details per setting in `docs/catalog-notes/`):

* Top-level addresses such as `[013]` → `(13,)` and sub-section `000` → `(5, 0)` are unproven.
* Block sizes: `[005][000]` 6 values, `[012]` 4, `[042]` 3 (or 3 sub-sections), `[377][001]` 3,
  `[377][002]` 6, `[011]` per PGM 3 (prox user may need 2 bytes).
* HH:MM encoding (BCD or binary) for `[377][004]`, `[410][003]`, `[410][007]`.
* Units that depend on other settings (PGM timer base, burglary verification mode, test cycle).
* TL280 runs V05.03, the manual is V5.5: some `[851]` sections may not answer.
* Defaults where the manuals disagree (listed per group in the notes).

Not included on purpose: actions (`[899]`, `[901]`-`[904]`, `[912]`, `[989]`-`[999]`, `[804]`
enrolment), labels (need a `text` kind), `[900]` system information (needs a version kind), BCD,
temperature and text kinds in `[851]`/`[804]`, cellular sections (no cellular communicator here),
partition call directions `[311]`-`[318]`, module PGMs beyond 1-4.

**First full read (2026-12-12, after the restart at 17:54):** every area answered; 229 of 243
settings had a value, the 14 without are the TL280 sections above. Fixes from that read: HH:MM is
two **binary** bytes (`[377][004]` = `63 63` = 99:99, not BCD); PGM `[011]` is three **2-byte**
values (PGM 1: `00 01 00 01 00 01`); the camera/shock subsections answer `01` on every device (now
not read) and earlier versions hid external-input wiring for presumed PIRs. Top-level (`[013]` → `(13,)`) and `000`
(`[005][000]` → `(5, 0)`) addresses work; `[005][000]` is 6 values, `[012]` 4, `[042]` 3.
Values to check first at the keypad: main bell partitions `[007][000]` read `fe` (partitions 2-8,
not 1: suspicious), `[024]` option 1 (50 Hz) read off on a South African panel, PGM 2 attributes
`f9 ff` (option 16 set, unnamed for type 156).

## 12. Phase 1e: keypad user menus (read-only)

Phase 1d covered the installer sections (`[*][8]`) only; the keypad's user menus are read with
their own ITv2 configuration commands, not section reads. Planned in this order (user,
2026-12-12): Users, event log, schedules and clock, labels and system info, troubles and alarm
memory, enrolled modules and devices. Still read-only. The full list of what is left, checked against the manual, is in
[Section 13](#13-coverage-check-against-the-manual-2026-12-12).

**Users (`[*][5]`), tab Users.** Per user: name (label request, collection `0xD9`; the panel
already broadcast these, the integration ignored them), code type (user code configuration,
`0x073C`: not programmed / PIN / proximity tag), partitions (access code partition assignment,
`0x0738`) and attributes (access code attributes, `0x0737`: supervisor, duress, bypass, remote
access, bell squawk, one-time use). Only programmed users get a card; user 1 is the master code. The panel reports 500 possible
users, so the read scans (user, 2026-12-12): code types from user 1 in batches of 8, stopping
after the first empty user and 10 more empty users in a row (a programmed user in between starts
the count again); names, partitions and attributes are then read for the programmed users only.
If the panel refuses the code types, the tab says so and shows nothing.
**The panel answers these only in its user menu**: in an installer session it refused code type,
attributes and partitions with code 16 (first test, 2026-12-12; the names did answer). So the
Users tab asks for the **master code** and reads in access code programming mode (the keypad's
`[*][5]`), read-only; the code is used for that read and not kept. The automatic full read and
the snapshot re-read skip Users; a snapshot includes the session's last Users read with its own
read time, or no Users at all. The coordinator's `async_read_config` runs the requests in one
read-only session of the given mode (installer mode: control read first; one reply per request
matched by message type, a panel refusal code or `None` per request; a planner may pick the next
request from the replies so far). The answers use pseudo addresses (negative first number, never sent as a section
read), so snapshots and compare handle users like any area. ⚠️ Unverified on the panel: whether
the installer session may read users, and the reply layouts (from the library's DLS5/NeoHub-based
definitions).

**User codes** are not read for the Users tab. The Codes tab reads them (access code read,
`0x0736`, one per programmed user known from a Users read) in a second session in the user menu
with the master code, only after the installer code and the master code checked out, with the
same safeguards as the other codes.

Empty phone slots (`[301]`, `[402]`) show "not programmed" (fewer than 3 digits after the F
padding; seen on the panel: 1-2 digits left in unused slots).

**Secure snapshots and deleting (user, 2026-12-12).** The Snapshots tab has an "Include secure
values" option: with the installer code and the master code (same checks and three-try lock as
the Codes tab, refused while debug logging is on) it reads Users fresh with the master code and
the Codes tab values, and stores those values only encrypted in the file's `secure` part
(`secure_box.py`: scrypt n=2^15 over both codes, AES-256-GCM; neither code stored). The user chose
both codes as the key over the master code alone: a 4-digit master code could be brute-forced
from a backup copy, both codes together cannot. Opening a secure snapshot ("Secure values")
decrypts it in HA with both codes, no panel traffic; values are masked, cleared after
2 minutes, and wrong codes count towards the lock. Compare ignores the `secure` part. Each
snapshot can be deleted (on-page confirmation; only snapshot file names are accepted).

## 13. Coverage check against the manual (2026-12-12)

The user asked whether any menu or submenu was still missing. Checked against the Reference
Manual V1.35: every keypad command `[*][0]`-`[*][9]` with its submenus, and every installer
section in the table of contents, compared with the catalog. This table is the agreed reference
for what is left.

**A. Still to show (read-only)**

| # | Menu / section | Content | Note |
|---|---|---|---|
| 1 | Event log `[*][6]` | Event buffer | Phase 1e list |
| 2 | Clock and schedules `[*][6]` | Time/date, auto-arm on/off and times, late-to-open on/off and times | Phase 1e list |
| 3 | Labels `[000]` | Partition labels, system label `[100]`, keypad labels `[801]`, HSM2HOST label `[806]`, alternate communicator label `[815]`, zone tamper/fault labels `[051]`/`[052]`, event messages `[064]`-`[067]` (CO alarm, fire alarm, fail to arm, alarm when armed) | Phase 1e list, wider than first planned |
| 4 | System info `[900]` | Firmware versions | Phase 1e list |
| 5 | Troubles and alarm memory `[*][2]`/`[*][3]` | Current troubles, last alarms | Phase 1e list |
| 6 | Enrolled modules and devices | Modules and PowerG devices | Phase 1e list; only read-only sources, never the `[902]`/`[903]` actions |
| 7 | DLS / system service window `[*][6]` 05 | Whether the user opened installer/DLS access | New: status, if the panel reports it |
| 8 | Door chime `[*][4]` | Chime on/off per partition | New: status |
| 9 | Keypad brightness, contrast, buzzer `[*][6]` 12-14 | Stored in each keypad | New: ⚠️ probably not readable over ITv2, test first |
| 10 | Keypad slot `[860]` | Keypad's slot number | New: probably keypad-only |
| 11 | Call waiting cancel string `[304]` | Phone-line setting | New: low priority (no phone line) |
| 12 | SMS programming `[*][6]` | SMS numbers | Not applicable (no cellular) |

**B. Actions, not settings** (nothing to show; at most a button, so a command or write: Phase 2
at the earliest, or never): system test, user call-up, user walk test, authorize firmware
update, interactive services (`[*][6]`); installer walk test `[901]`, add/remove modules
`[902]`, confirm module `[903]`, wireless placement test `[904]`, soak test `[912]`; template
programming `[899]`. Bypass `[*][1]`, command outputs `[*][7]` and sensor reset are already HA
entities and buttons.

**C. Never** (in `FORBIDDEN_SECTIONS`, user 2026-12-12): default master code `[989]`, installer
lockout `[990]`, defaults `[991]`-`[999]` (keypads, alternate communicator, wireless receiver,
HSM2955, system). They are not codes but must never be touched in any phase.

**D. Not installed on this panel:** audio verification module `[802]`, HSM2955 label `[808]`,
cellular signal strength `[850]`.

**Already covered:** the PGM output types 101-184 (choices of the PGM settings, all in the
catalog), user authentication `[040]` (code or tag / code and tag), proximity tags (a user's code
type).

Second pass and build: [Section 14](#14-phase-1f-the-remaining-menus-read-only).

## 14. Phase 1f: the remaining menus (read-only)

The user asked to finish every menu before a release (2026-12-12). A second, complete pass over
the manual's table of contents found sections the first coverage check had missed: daylight
saving `[005][901]`/`[902]`, partition call directions `[311]`-`[318]`, virtual inputs `[560]`,
PGM schedules `[601]`-`[604]`, holiday schedules `[711]`-`[714]`, and `[000][999]` default
labels (added to `FORBIDDEN_SECTIONS`). All new settings are unverified (⚠️) until read on the
panel. Code: `catalog_more.py`, `probe.py`, `panel/status`, `panel/probe`.

**Built from known layouts (installer sections):**

| Tab | Content | Source |
|---|---|---|
| System | System label, zone tamper/fault labels, event messages | `[000][100]`, `[051]`, `[052]`, `[064]`-`[067]` |
| System (times) | Daylight saving begin/end: month, week, day, hour, change | `[005][901]`/`[902]` |
| Partitions | Partition label, command output 1-4 labels; call directions (locked) | `[000][101]`-`[108]`, `[000][201]`-`[208]`, `[311]`-`[318]` |
| Keypads | Keypad label; the cards follow the enrolled keypads from Modules | `[000][801]` |
| Wireless system | HSM2HOST label | `[000][806]` |
| Communicator (locked) | Alternate communicator label, call waiting string, virtual inputs 1-32 | `[000][815]`, `[304]`, `[560]` |
| PGM schedules | Per schedule 1-4: label, intervals 1-4 (start, end, days, holiday groups) | `[000][601]`-`[604]`, `[601]`-`[604]` |
| Holidays | Programmed dates per holiday group 1-4 | `[711]`-`[714]` (read in four blocks) |
| Modules (locked) | Control panel and every module slot; a slot that answers is enrolled; raw model/version bytes | `[900]` |

Labels are decoded as UTF-16BE (NeoHub) or one byte per character, whichever the panel sends.
The call waiting string shows all hex digits (D, E and F are dialling symbols there).

**Status tab (no session, nothing sent):** panel clock, per partition armed/ready, alarm memory
(`[*][3]`), troubles present (`[*][2]`), door chime (`[*][4]`), bypass and last user; zones in
alarm or with tamper/fault/low battery; trouble groups the panel reported. All from messages the
integration already receives.

**Read-only probe (Status tab):** the event log, auto-arm and late-to-open schedules, trouble
detail, alarm memory detail, door chime and bus status have only placeholder layouts in the
library and the ITv2 layouts are not public (NeoHub, the other forks and rmilecki's notes do not
cover them; DSC keeps the protocol under NDA). The probe sends a few request shapes for each,
without a session, in the user functions menu (`[*][6]`, master code) and in installer
programming, and saves raw replies or refusal codes to `/config/dsc_neo_itv2/probes/`. Only
commands in `probe.ALLOWED_PROBE_COMMANDS` (reads, logging reads, listed status requests) can
be sent; tests check that none writes, controls, deletes or upgrades. Note from the original
code: TL280 firmware 5.61 refused all four system-trouble queries with code 1, so trouble
detail may not be readable at all.

**Next:** read everything on the panel, check the new values at the keypad, run the probe,
then decode the replies into Event log and Schedules (auto-arm, late to open) views.
Coverage status after this phase (Section 13 table A): 3, 4, 6 built (labels, system info,
modules); 2 partly (clock on Status, PGM schedules; auto-arm/late-to-open by probe); 5 partly
(flags on Status; detail by probe); 1, 7 by probe; 8 on Status; 9, 10 not readable over ITv2
as far as known; 11 built; 12 not applicable.

**First panel read and probe (2026-12-12, 21:06-21:10):**

- Labels answer as **UTF-16BE**, 14 characters (28 bytes) per line: system "System Area",
  partition "Partition 1", keypad "Keypad 1", HSM2HOST "PowerG Host", alternate communicator
  "Alternate Comm", messages ("System Has Failed To Arm", ...), command output labels
  "Partition 1 Command O/P n", schedule labels "Schedule n": the factory names.
- Partition 1 call directions: alarm and tamper to receiver 1, openings/closings to none.
  Call waiting string `DB70EF` (default). Virtual inputs all 0. PGM schedules all 00:00 with no
  days; holiday groups empty (75 bytes per block of 25 dates, all zero).
- Daylight saving returned one byte per section (month only: begin 3, end 11): now read with
  count 5, as `[005][001]` needed count 4.
- **`[900]` answered nothing** for any slot (not even `[000]` control panel): the Modules tab
  had no items, so the keypad list stays at keypad 1. The probe now tries other address shapes
  (count 4, no subsection, module byte, HSM2HOST and communicator slots).
- Probe: door chime status (no session) answered `00` (chime off; Status tab agrees); late to
  open in `[*][6]` answered `00`; bus status refused (code 1); late to open in installer mode
  refused (code 16, wrong menu). Everything else got no reply of the expected type. The probe now
  also records **every** message the panel sends during the run (command, type, raw body), so
  replies of an unexpected type show up instead of looking like "no answer".
- Status tab panel clock showed 2026-09-29 06:00: the keypad showed the same (decoding right);
  the user set the panel to the correct date and time at the keypad.

**Second probe (2026-12-12, 21:35):** daylight saving with count 5 answers all fields
(`03 02 00 02 01` = begin March, week 2, Sunday, 02:00, +1 h; `0b 01 00 02 01` = end November,
week 1, Sunday, 02:00, +1 h: the factory defaults, North American rules; South Africa has no
daylight saving). Panel clock now correct. The recorded inbound messages showed what "no answer"
was: **27 Command_Error replies**. The panel rejected the event buffer, auto-arm, late-to-open
time and the alarm memory / trouble detail / zone alarm / diagnostic status requests with code 1
(invalid command length), the single-day reads with code 2 (invalid command), and every `[900]`
read with code 1 (with a module byte: Command_Response code 3). So the panel knows these
commands; the guessed request bodies had the wrong size. Round 3 of the probe tries a range of
body lengths for each request, and a Command_Error now answers the waiting step at once (probe
only). `[900]` system information is not readable over ITv2 on this panel as far as tried:
the Modules area is left out of the read (each rejected `[900]` read cost a 2 s timeout, about
1.5 minutes per full read); keypads stay at keypad 1.

### Third probe (2026-12-12, body-length sweeps)

The panel answers a request only with the right body after the command
sequence. What it accepted:

| Request | Mode | Body that works | Answer |
|---|---|---|---|
| Door chime status (0x0819) | none | empty | 1 byte, `00` = off |
| Alarm memory (0x0815) | none | `[partition][count]` (`01 01`) | `01 01` + 17 bytes, all zero with no alarm |
| Auto-arm time (0x0739 → 0x4739) | `[*][6]` user functions | `[partition][count]` | `01 01` + 7 × (hour, minute), `99:99` = not set |
| Late-to-open time (0x0733 → 0x4733) | `[*][6]` user functions | `[partition][count]` | same layout as auto-arm |
| Late to open (0x0732) | `[*][6]` user functions | empty | 1 byte, `00` |

Still not answered, whatever the body length:

- **Event buffer** (0x0100 event info, 0x0101 event read): code 2
  (InvalidCommand) in every mode. This TL280 does not offer the event log
  over ITv2.
- **Trouble detail** (codes 26 and 29), **zone alarms** (codes 2 and 20),
  **misc alarms** (codes 23 and 20) and **diagnostic** (codes 3 and 6):
  refused. These look like "nothing to report" or "not supported"; the
  integration's trouble view keeps using the broadcast notifications.

What was built from it (phase 1f, part 2):

- New tab **Auto-arm and late to open** (`user_schedules`, `user_menus.py`):
  read with the master code like Users, never part of a full read. A secure
  snapshot reads it along with Users. ⚠️ The day order (Sunday first) is
  assumed until a day is set.
- **Status → Ask the panel**: door chime and alarm memory per partition, as
  status requests (allow-listed in `probe.py`, no programming session).
  ⚠️ The alarm-memory zone bitmap is assumed until an alarm is seen.
- Probe refusals are logged at debug level, not as warnings.

### On-demand reading (2026-12-12)

With about twenty menus, reading everything at session start took minutes.
Now:

- **Start** reads only the menu that is open (Zones).
- **Opening a menu** reads it the first time; **Read again** on the menu
  reads it again. Clicks queue up and are read one after the other (one
  panel session at a time); a menu already queued or being read is not
  added twice.
- The **Reading from the panel** strip is always visible. It lists every
  menu, including Users, the auto-arm tab, Status and Codes, each with its
  state (not read, waiting, reading, read with the time, failed). A click
  on a menu name opens it.
- **Read from panel** (top bar) still reads every menu already read.
- **Save snapshot** still reads every area first (shown in the strip). The
  page sends `since`, the time it started that run. The backend counts
  every read from then on as fresh, however long the run took, so no area
  is read twice and the snapshot call itself stays short. A `since` in the
  future, without a time zone, or older than 30 minutes falls back to the
  5-minute window. A second snapshot request while one runs in the same
  session is refused (`snapshot_busy`).

## Multiple panel entries

When more than one sidebar-enabled panel is loaded, choose the panel by
name and TCP port before entering an installer code. End the session to
change panels. A single panel opens directly. A request specifying a missing
entry fails even if another panel is available.

New snapshots live under `dsc_neo_itv2/snapshots/<entry_id>/` in the HA
configuration directory. Earlier files directly under `snapshots/` contain
no reliable panel identifier. They remain on disk outside the new lists.
To restore a verified older snapshot to the sidebar, copy it into the
correct panel's folder shown in Snapshots. Preserve its filename and check
for an existing file with the same name first.
