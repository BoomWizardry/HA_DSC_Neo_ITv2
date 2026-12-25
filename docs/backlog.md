# Historical backlog from lnikon84’s fork

These are the original development notes. Status markers, release plans and
test results apply to the parent fork at the time. See the [changelog](../CHANGELOG.md)
and [known limitations](known-limitations.md) for this fork.

Bugs and enhancements found while installing **1.0.5** on a real panel (2026-12-11):
HS2064 V1.31, TL280 communicator **V05.03** (Type 1 only), integration group 2, 5 wireless PowerG PG4914 PIRs + 3 wired door contacts.

Legend: 🟡 done on the branch, waiting for the panel test · 🔍 investigating · ✅ verified on the panel.

**Release rule:** fix → tests → copy the build into Home Assistant → test on the panel → only then tag and publish a release. v1.0.5 is tagged but **not released**; the next release carries these fixes.

## Bugs

| # | Problem | Seen | Where to look | Priority | Status (branch `fix/backlog-1.0.6`) |
|---|---|---|---|---|---|
| B1 | **`Open zones` counter lags one event**: shows 1 while every zone is closed, 0 while one is open | every zone change | the count is computed before the zone's new state is applied (coordinator zone-status handling → open-zones sensor) | high | ✅ verified 2026-12-11 21:06–21:09: 16 zone changes (3 doors closing, 7 PIR detections), the count changed in the same second every time (4→3→2→…→0, 0→1→0) |
| B2 | **Some zone openings never reach the zone entity**: about 1 in 3 PIR detections only shows as a 1 s `Ready to arm` off/on (and `burglary_status` ready→disarmed), the zone's binary sensor stays `off` | all evening, every PIR | probably a second message type/field for short openings (partition status vs zone status); needs a debug capture of the raw ITv2 messages during such a blip | high | 🔍 not seen on 1.0.6 so far (21:06–21:09: every Ready off came with a zone event, 7/7). Needs a capture if it comes back: E2 is in; with debug logging on, walk past a PIR until a Ready blip without a zone event, then read the log |
| B3 | **`armed_away` flickers before `arming`** in the same second when arming starts | arm Away from ConnectAlarm | order of the partition arming-mode vs exit-delay updates | low | ✅ verified 2026-12-11 21:15: arm Away from ConnectAlarm → `disarmed` straight to `arming` (exit delay on, same ms), `armed_away` after 20 s, `disarmed` 21:16:08; no flash |
| B4 | **Config flow probe drops the panel's session**: after the codes step the entry is `loaded` but `disconnected` until the panel dials in again (user had to enter/leave `[*][8]` once more) | setup | `_probe_first_panel` closes the connection; the coordinator's listener starts later. Hand the session over, or tell the panel to reconnect, or at least say so in the UI | medium | 🟡 explained in the form and docs (panel redials in about 2 min); handing the session over not done (risky for little gain) |
| B5 | **Config flow wait-step text is wrong for TL280 v5.0x and for groups 2–4**: it says `[851][425]` bits 3, 4, 5; `[428]`; `[429]`. On v5.0x option 4 is Reserved (Type 2 only from v5.5); group 2 is `[452]`/`[455]`/`[456]` | setup | `strings.json` / translations of the wait step | medium | 🟡 wait-step text for groups 1+2 and firmware 5.0x/5.5 |
| B6 | **Type 2 field is required even when the panel reports encryption type 1** (it must be left at the default, confusing) | setup | confirm step: when `encryption_type == 1`, hide the Type 2 field and require the Type 1 code | medium | 🟡 fixed + tests (encryption type stored in the entry) |
| B7 | **Zone labels keep the panel's padding**: `Zone 1        Agter Deur` | entity names | collapse whitespace when reading labels | low | ✅ verified: open-zones attribute shows "Zone 1 Agter Deur" |
| B8 | **Device and entity names contain the Integration ID** (`DSC Neo (<id>) …`, entity ids `…_<id>_zone_1…`) | entity ids | device name without the ID (keep the ID in identifiers / diagnostics only) | medium | 🟡 fixed + test (device "DSC Neo"; existing entity ids unchanged). Follow-up seen in HA: serial number (and firmware) stay empty in the device registry, because device info is registered before the panel connects; update the device entry on connect |
| B9 | **PIRs get device class `opening`**: class comes from labels only, Afrikaans labels (`Sitkamer`, `Gang`, `Study`) aren't recognised | entity setup | use what the panel knows (e.g. wireless device type for PowerG zones) before falling back to labels; or an option to pick per zone | low (overridable in HA) | 🟡 interior zone types → motion; this panel's PIRs are Instant/Delay 2 like the doors, so HA's "Show as" stays the override here |
| B11 | **Codes can't be removed in Configure**: clearing the installer code (or user PIN / Type 1 code) and saving keeps the old value. The options schema uses `vol.Optional(..., default=<current value>)`; HA's form omits a cleared field, so voluptuous puts the old value back | 2026-12-11, removing the installer code after setup (stored entry still had a 4-character code) | `DscNeoOptionsFlow.async_step_init`: use `description={"suggested_value": ...}` instead of `default=` for the optional secrets, and treat a missing key as "" (cleared); add a test | **high** (security: a stored PIN could never be taken out) | ✅ verified 2026-12-11: installer code cleared in Configure, stored length 0 (user PIN 0, Type 1 still 8) |
| B12 | **Unload hangs while the panel is connected**: after saving Configure the entry stayed `unload_in_progress` (2026-12-11, 20:55, with 1.0.6). `ITv2Server.stop()` awaited `Server.wait_closed()` before closing the panel's socket; since Python 3.12.1 that waits for all client connections, so it never returned. Pre-existing (upstream code); also slows HA shutdown | saving Configure on 1.0.6 | `dsc_itv2/server.py` `stop()` | **high** | ✅ fixed + test; seen working on HA restart 20:58 (entry loaded within seconds). Re-check on the next Configure save |
| B13 | **Shutdown handler runs in a worker thread**: on HA stop, `coordinator.py` `async_start` registers `lambda _e: self.hass.async_create_task(self.async_stop())` for `EVENT_HOMEASSISTANT_STOP`; a plain lambda is run in the executor, HA 2026.12 raises "calls hass.async_create_task from a thread other than the event loop", so `async_stop()` never runs on shutdown (seen 2026-12-11 22:21:25, also in 1.0.6) | every HA restart | `coordinator.py` `async_start`: use an `async def` (or `@callback`) listener | medium | 🔧 fixed in 1.0.7: `async def` listener `_async_on_ha_stop` (clears the unsub, then `async_stop`); 2 tests; ✅ verified 2026-12-12 11:13 (no warning at HA shutdown) |
| B10 | **Docs: Type 2 sections `[700]`–`[703]` "for firmware v5.0 and later"** is wrong: v5.0 has no `[700]`/`[701]`; the v5.5 manual has `[700]`–`[701]` (sessions 1–2) and `[425]` option 4 | install | `docs/installation.md`: Type 1 path for v5.0x (8-digit `[423]`/`[450]`, digits only in the form), Type 2 from v5.5 | medium | 🟡 installation.md, README, configuration.md |

## Enhancements

| # | Idea | Why | Status |
|---|---|---|---|
| E1 | **Disarm with the stored PIN, arm only with a typed code** (decided 2026-12-11, option O6 in the user's HA design): config option "stored PIN for disarm only"; disarm with an empty code uses the stored PIN; arm refuses an empty code and sends the typed code to the panel; a service for automations (Face ID arming via an iPhone notification) | arming must never happen by accident; disarming from HA without a code is accepted | 🔧 built on `feat/e1-disarm-pin-arm-code` (1.0.7): `pin_use` option with 4 values (both / disarm_only / arm_only / none, the last two added on the user's request 2026-12-12), arm refuses an empty code, `arm_with_stored_pin` + `disarm_with_stored_pin`; 36 tests; disarm_only active on the panel since 2026-12-12 11:08, panel tests pending |
| E2 | **Debug capture helper**: a service or diagnostics switch that logs raw decoded ITv2 messages for N minutes (needed for B2) | troubleshooting | 🟡 one debug line per panel message (HA's "Enable debug logging") |
| E3 | **Setup guidance for v5.0x / Type 1** in the README and the flow (start the listener first, then enter/leave `[*][8]`) | first-time setup took two tries | 🟡 form + README + install guide |
| E4 | **Command outputs without the installer code**: check whether cached PGM types are still used for filtering once the installer code is removed from the entry (code paths use `installer_code` as the switch) | tidy-up after setup | ✅ verified: without the code still only outputs 1 + 4, Reload panel config unavailable |
| E5 | **Enable GitHub Actions on the fork** (CI: ruff, tests, hassfest, HACS) | every push checked | open (needs the fork pushed; Actions are off on forks by default) |
| E6 | Keep an eye on upstream (LawPaul) and the smarjancic fork; TL280 **5.63** compatibility (upstream issue #2) if the communicator is ever upgraded for Type 2 | future | ongoing |
| E7 | [Panel maintenance](e7-panel-maintenance.md) | Inspect settings from Home Assistant | Read-only sidebar delivered in 1.1.0. [Original investigation](#e7-investigation) |
| E8 | **Stay without entry delay from HA** (user, 2026-12-12): with the PIRs on Interior Stay/Away and the keypad Stay key on Instant Stay, HA's "Arm home" and the Face ID arming must also arm Stay with no entry delay | HA's Stay must match the keypad: in Stay nobody comes home without disarming first | 🔧 built on `feat/e1-disarm-pin-arm-code` (1.0.7): option `stay_arming` (`normal` / `no_entry_delay` → panel mode 7 `StayArmWithNoEntryDelay`), used by `arm_home` and `arm_with_stored_pin` mode stay; 11 tests; ⚠️ panel test pending (does the panel accept mode 7 over ITv2?) |

## Done in 1.0.5 (for reference)
smarjancic fixes (bypass inside User Bypass Programming, burglary via Alarm in memory, zone re-read after disarm), upstream PR #5 (disarm clears delays, command outputs, partitions from `[200]`, OpenSession trailing bytes), PR #10 (bypass lock, exit only if entered, empty code without PIN), latched-alarm disarm test. Verified on the panel: connect, zones, arm Away → disarm from ConnectAlarm without a stuck `arming`.


## E7 investigation

<details>
<summary>Original proposal and field notes from 12 December 2026</summary>

**Panel maintenance form** (user, 2026-12-12): a second menu next to Configure for installer settings, from a fixed list only (zone definitions `[001]`, keypad function keys `[861]`-`[876]`, later entry/exit delays `[005]`, zone labels). **Phase 1, read-only:** every screen and function present, values read from the panel with the installer code (existing `SectionRead`), dropdowns populated with named values (e.g. "005 Interior Stay/Away"), the change summary shown, but the **Save button disabled**: shows all functionality without writing anything. **Phase 2, write:** enable Save; `SectionWrite` (encoder exists, unused and untested), refused while armed or without installer code, confirm step "before → after", read back and compare after writing, log before/after. First write test on a harmless setting (a zone label) before any zone type or arming setting

zone types and keypad keys were changed at the keypad on 2026-12-12; later changes (entry delay after the keypad move) without standing at the keypad

🔧 **phase 1 built** 2026-12-12 on `feat/e1-disarm-pin-arm-code` (Configure menu → *Panel maintenance (read-only)*; `maintenance.py`, `coordinator.async_read_maintenance`, 29 tests); ✅ first panel read 13:30 (deployed `7af4fdc`): zone types match, `[861]` answers without a module number, function keys are binary (key 4 "22" = raw `16`), no beep; `[005][001]` returned 1 byte → fix `7fc40db`: also read with count 4 → panel returns 4 bytes `0f 14 14 0a` (read 13:38: entry 1 = 15 s, entry 2 = 20 s, exit = 20 s, settle = 10 s); layout **confirmed at the keypad** by the user 2026-12-12 (remove the ⚠️ for the order in the form texts with the next fork change; settle-delay meaning stays ⚠️).

**Probe** (read-only, maintenance action) for `[804]` wireless options (zones 6/8 `[003]`, `[016]`, whole device) and TL280 `[851][452]`/`[453]`/`[455]`/`[456]` (`[450]`/`[451]` never read): decides whether PIR and communicator settings can be shown. Probe result 14:12: `[804][zone][003]`/`[016]` ✅ readable (`03`/`01`), `[804][zone]` ❌, TL280 `[851][452]`=`14`, `[453]`=`04`, `[455]`=<HA address>, `[456]`=`0C00` ✅; block reads return following sections.

**Design: [docs/e7-panel-maintenance.md](e7-panel-maintenance.md)** (phase 1b menu tree + catalog, area order, phase 2 write rules, TL280 never writable) (reviewed).

**Phase 1b built** 2026-12-12: catalog `maintenance_catalog.py` (zones `[001]`/`[002]`, wireless `[804]` `[001]`/`[003]`/`[016]`, keypad `[861]`, times `[005]`), menu → area → item screens, review across screens, 26 tests; Panel check 14:45-15:00: wireless zone 6 `[003]` = 03 Yes – 5s Delay ✅, `[016]` = 001 ✅; `[002]` zone 6 raw `ad 00` = attributes 1, 3, 4, 6, 8 **confirmed at the keypad** (LSB first); `[804][006][001]` raw `09 24`: byte 1 = Alarm LED + Supervision, byte 2 layout unknown (as options 9-16 it would read 24hr/Night + Fire Alarm) → only options 1-8 decoded.

**Phase 1c planned** (user, 2026-12-12): the options-flow dialogs are too fiddly → own **DSC Panel sidebar page** (admin only, tabs with icons, zone cards with a side panel, changes bar with review/undo, Save disabled) over the same catalog via websocket commands; clickable mockup made, design [Section 9](e7-panel-maintenance.md#9-phase-1c-dsc-panel-sidebar-page). Configuration snapshot accepted (user, 2026-12-12): read-only JSON of all catalog areas in HA's config folder, so it is part of the daily HA backups.

**Phase 1c built** 2026-12-12: `panel.py` (websocket `dsc_neo_itv2/panel/info|start|read|end`, admin only, session ends with the connection, no write command; sidebar panel `dsc-panel`), `frontend/dsc-panel.js` (plain web component, HA theme + `ha-icon`), catalog area `communicator` (locked), 20 tests. First panel run 15:41: all tabs read correctly; all 8 zones answer `[804]`: doors 1-3 are **wireless contacts** (Reed Switch option on), zone 1 attributes raw `af 02`. Fix: door icon for wireless zones with Reed Switch, sticky tabs, side panel scrolls on its own. Loader (user, 2026-12-12; real run: code 0.7 s, zones 6.8 s, wireless 9.4 s, keypads 2.9 s, times 1.1 s, communicator 1.6 s = ~22 s): progress strip with 5 steps, card spinners until the wireless read decides the icon, tab spinners; fix: late answers of an ended/replaced run are discarded (run numbers).

**Old maintenance menu removed** (user, 2026-12-12): Configure is the settings form again; the zone-type cache refresh moved into `async_read_sections`; probe and fixed-screen code removed.

**Configuration snapshot built**: Snapshots tab, websocket `panel/snapshot` (session reads, missing areas read first) / `snapshots` / `snapshot_get` (name pattern only), files in `/config/dsc_neo_itv2/snapshots/`, 8 tests. First snapshot 16:19 checked (5 areas, no codes).

**Compare view** built: Before/After (snapshot or *Panel now*), only differing settings; diff tested against the real snapshot.

**Snapshot always reads fresh** (user): Save snapshot re-reads all areas first; backend re-reads any area older than 60 s.

**Hidden settings list** (user, 2026-12-12): `HIDDEN_SETTINGS` in the catalog (reason, evidence, date per entry; design doc Section 10); first entry: event counter hidden for wireless door contacts (door tests showed `[016]` is not an event setting there). Door "Open" after restarts was not a bug (doors stood open; controlled reload test).

**Phase 1d (user, 2026-12-12): every installer section, read-only**: 243 settings in 18 areas / 10 tabs (design doc Section 11), catalog split into `catalog_*.py`, page tabs from the area list, never-read list widened, safety test over every item; all new entries unverified, to be reviewed area by area on the panel. First full read 17:54: 229/243 answered; fixes: HH:MM binary, PGM [011] 2-byte values, 14 TL280 V05.03 sections and 6 camera/shock subsections moved to `NOT_READ_SETTINGS`, PIR external-input hidden.

**Codes tab (user, 2026-12-12)**: never-read sections shown on demand after the installer code (checked by the panel) and the master code (compared with `[006][002]`, 3 tries) are typed; refused with debug logging on; masked, cleared after 2 min, never in snapshots (design doc Section 10).

**Phase 1e (user, 2026-12-12): keypad user menus, read-only**, order: Users (built: names, code type, partitions, attributes; user codes on the Codes tab after both codes), event log, schedules and clock, labels and system info, troubles and alarm memory, enrolled modules and devices (design doc Section 12). Users tab needs the master code (the panel refuses user reads in an installer session, code 16).

**Secure snapshots** (Codes values encrypted with installer + master code, user choice) and deleting snapshots added. Secure snapshot no longer re-reads every area (60-second rule counts from the request). Freshness window 60 s → 5 min: a full read now takes ~2.5 min, so every snapshot read its first areas twice (seen 20:18).

**The DSC Panel page is optional** (user): checkbox in setup and Configure, on by default.

**Coverage check against the manual** (user, 2026-12-12): design doc Section 13 lists what is left (labels wider than planned; DLS window and door chime status new; actions for Phase 2; factory-reset and lockout sections `[989]`-`[999]` added to `FORBIDDEN_SECTIONS`).

**Phase 1f** (user: finish all menus before the release): labels, daylight saving, partition call directions, virtual inputs, PGM schedules, holidays, Modules (`[900]`), Status tab and a read-only probe for the event log, auto-arm/late-to-open, trouble detail, alarm memory and door chime (design doc Section 14).

Second snapshot (16:30) values identical to 16:19, but the fresh wireless read was refused with CommandResponse code 16 (NotInCorrectProgrammingMode: next installer session started right after the previous exit) and the page hid the error (a later area's success cleared it); the 26 s old wireless read from the session start was saved.

**Fix:** 1 s gap between installer sessions, one retry after a code-16 refusal (a wrong code has no code 16 and is not retried), and a snapshot is not saved when any area of its fresh read fails. Phase 2 (write) then on that page

</details>
