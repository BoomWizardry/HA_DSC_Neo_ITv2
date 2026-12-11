# Fork backlog (lnikon84/HA_DSC_Neo_ITv2)

Bugs and enhancements found while installing **1.0.5** on a real panel (2026-12-11):
HS2064 V1.31, TL280 communicator **V05.03** (Type 1 only), integration group 2, 5 wireless PowerG PG4914 PIRs + 3 wired door contacts.

Legend: 🟡 done on the branch, waiting for the panel test · 🔍 investigating · ✅ verified on the panel.

**Release rule:** fix → tests → copy the build into Home Assistant → test on the panel → only then tag and publish a release. v1.0.5 is tagged but **not released**; the next release carries these fixes.

## Bugs

| # | Problem | Seen | Where to look | Priority | Status (branch `fix/backlog-1.0.6`) |
|---|---|---|---|---|---|
| B1 | **`Open zones` counter lags one event**: shows 1 while every zone is closed, 0 while one is open | every zone change | the count is computed before the zone's new state is applied (coordinator zone-status handling → open-zones sensor) | high | ✅ verified 2026-12-11 21:06–21:09: 16 zone changes (3 doors closing, 7 PIR detections), the count changed in the same second every time (4→3→2→…→0, 0→1→0) |
| B2 | **Some zone openings never reach the zone entity**: about 1 in 3 PIR detections only shows as a 1 s `Ready to arm` off/on (and `burglary_status` ready→disarmed), the zone's binary sensor stays `off` | all evening, every PIR | probably a second message type/field for short openings (partition status vs zone status); needs a debug capture of the raw ITv2 messages during such a blip | high | 🔍 not seen on 1.0.6 so far (21:06–21:09: every Ready off came with a zone event, 7/7). Needs a capture if it comes back: E2 is in; with debug logging on, walk past a PIR until a Ready blip without a zone event, then read the log |
| B3 | **`armed_away` flickers before `arming`** in the same second when arming starts | arm Away from ConnectAlarm | order of the partition arming-mode vs exit-delay updates | low | 🟡 fixed + tests (assumed exit delay for 2 s after arming); panel test open |
| B4 | **Config flow probe drops the panel's session**: after the codes step the entry is `loaded` but `disconnected` until the panel dials in again (user had to enter/leave `[*][8]` once more) | setup | `_probe_first_panel` closes the connection; the coordinator's listener starts later. Hand the session over, or tell the panel to reconnect, or at least say so in the UI | medium | 🟡 explained in the form and docs (panel redials in about 2 min); handing the session over not done (risky for little gain) |
| B5 | **Config flow wait-step text is wrong for TL280 v5.0x and for groups 2–4**: it says `[851][425]` bits 3, 4, 5; `[428]`; `[429]`. On v5.0x option 4 is Reserved (Type 2 only from v5.5); group 2 is `[452]`/`[455]`/`[456]` | setup | `strings.json` / translations of the wait step | medium | 🟡 wait-step text for groups 1+2 and firmware 5.0x/5.5 |
| B6 | **Type 2 field is required even when the panel reports encryption type 1** (it must be left at the default, confusing) | setup | confirm step: when `encryption_type == 1`, hide the Type 2 field and require the Type 1 code | medium | 🟡 fixed + tests (encryption type stored in the entry) |
| B7 | **Zone labels keep the panel's padding**: `Zone 1        Agter Deur` | entity names | collapse whitespace when reading labels | low | 🟡 fixed + test |
| B8 | **Device and entity names contain the Integration ID** (`DSC Neo (<id>) …`, entity ids `…_<id>_zone_1…`) | entity ids | device name without the ID (keep the ID in identifiers / diagnostics only) | medium | 🟡 fixed + test (device "DSC Neo"; existing entity ids unchanged). Follow-up seen in HA: serial number (and firmware) stay empty in the device registry, because device info is registered before the panel connects; update the device entry on connect |
| B9 | **PIRs get device class `opening`**: class comes from labels only, Afrikaans labels (`Sitkamer`, `Gang`, `Study`) aren't recognised | entity setup | use what the panel knows (e.g. wireless device type for PowerG zones) before falling back to labels; or an option to pick per zone | low (overridable in HA) | 🟡 interior zone types → motion; this panel's PIRs are Instant/Delay 2 like the doors, so HA's "Show as" stays the override here |
| B11 | **Codes can't be removed in Configure**: clearing the installer code (or user PIN / Type 1 code) and saving keeps the old value. The options schema uses `vol.Optional(..., default=<current value>)`; HA's form omits a cleared field, so voluptuous puts the old value back | 2026-12-11, removing the installer code after setup (stored entry still had a 4-character code) | `DscNeoOptionsFlow.async_step_init`: use `description={"suggested_value": ...}` instead of `default=` for the optional secrets, and treat a missing key as "" (cleared); add a test | **high** (security: a stored PIN could never be taken out) | ✅ verified 2026-12-11: installer code cleared in Configure, stored length 0 (user PIN 0, Type 1 still 8) |
| B12 | **Unload hangs while the panel is connected**: after saving Configure the entry stayed `unload_in_progress` (2026-12-11, 20:55, with 1.0.6). `ITv2Server.stop()` awaited `Server.wait_closed()` before closing the panel's socket; since Python 3.12.1 that waits for all client connections, so it never returned. Pre-existing (upstream code); also slows HA shutdown | saving Configure on 1.0.6 | `dsc_itv2/server.py` `stop()` | **high** | 🟡 fixed + test (close connections first, `close_clients()`, 5 s timeout); panel test: save Configure again |
| B10 | **Docs: Type 2 sections `[700]`–`[703]` "for firmware v5.0 and later"** is wrong: v5.0 has no `[700]`/`[701]`; the v5.5 manual has `[700]`–`[701]` (sessions 1–2) and `[425]` option 4 | install | `docs/installation.md`: Type 1 path for v5.0x (8-digit `[423]`/`[450]`, digits only in the form), Type 2 from v5.5 | medium | 🟡 installation.md, README, configuration.md |

## Enhancements

| # | Idea | Why | Status |
|---|---|---|---|
| E1 | **Stored PIN + guarded disarm** (CarPlay / automation on approach): groundwork from PR #10 is in. Design in HA7 first: conditions (phone near home, WireGuard up, confirmation), audit, never on a dashboard | user wish | later (HA7 design first) |
| E2 | **Debug capture helper**: a service or diagnostics switch that logs raw decoded ITv2 messages for N minutes (needed for B2) | troubleshooting | 🟡 one debug line per panel message (HA's "Enable debug logging") |
| E3 | **Setup guidance for v5.0x / Type 1** in the README and the flow (start the listener first, then enter/leave `[*][8]`) | first-time setup took two tries | 🟡 form + README + install guide |
| E4 | **Command outputs without the installer code**: check whether cached PGM types are still used for filtering once the installer code is removed from the entry (code paths use `installer_code` as the switch) | tidy-up after setup | ✅ verified: without the code still only outputs 1 + 4, Reload panel config unavailable |
| E5 | **Enable GitHub Actions on the fork** (CI: ruff, tests, hassfest, HACS) | every push checked | open (needs the fork pushed; Actions are off on forks by default) |
| E6 | Keep an eye on upstream (LawPaul) and the smarjancic fork; TL280 **5.63** compatibility (upstream issue #2) if the communicator is ever upgraded for Type 2 | future | ongoing |

## Done in 1.0.5 (for reference)
smarjancic fixes (bypass inside User Bypass Programming, burglary via Alarm in memory, zone re-read after disarm), upstream PR #5 (disarm clears delays, command outputs, partitions from `[200]`, OpenSession trailing bytes), PR #10 (bypass lock, exit only if entered, empty code without PIN), latched-alarm disarm test. Verified on the panel: connect, zones, arm Away → disarm from ConnectAlarm without a stuck `arming`.
