# Configuration

All configuration is via the UI. There is **no YAML configuration**. The
integration is config-entry only.

## Config-entry data

| Key | Const | Type | Default | Purpose |
|---|---|---|---|---|
| `host` | `CONF_HOST` | str | `0.0.0.0` | Interface the ITv2 listener binds to |
| `port` | `CONF_PORT` | int | `3072` | TCP port the panel dials |
| `integration_id` | `CONF_INTEGRATION_ID` | str | *(learned)* | 12-digit ID from `[851][422]`; also the entry's unique id |
| `type2_key` | `CONF_TYPE2_KEY` | str | `12345678...` (32 hex) | Type 2 access key from `[851][700]` |
| `type1_key` | `CONF_TYPE1_KEY` | str | *(empty)* | Type 1 8-digit access code from `[851][423]`; required when `encryption_type` is 1 |
| `encryption_type` | `CONF_ENCRYPTION_TYPE` | int | *(learned)* | 1 or 2, as announced by the panel at setup; picks which key the forms ask for. Entries created before 1.0.6 lack it (the live session's type is used) |
| `user_pin` | `CONF_USER_PIN` | str | *(empty)* | Stored arm/disarm code |
| `pin_use` | `CONF_PIN_USE` | str | `both` | Which actions the stored PIN does without a code: `both` (arm and disarm), `disarm_only`, `arm_only`, `none`. An action it doesn't cover needs a typed code; the alarm entity keeps its keypad whenever one does, and an action the PIN covers works with an empty code. Bypass, command outputs and the `*_with_stored_pin` services always use the stored PIN. Set under Configure (1.0.7+) |
| `stay_arming` | `CONF_STAY_ARMING` | str | `normal` | How "arm home" arms: `normal` = Stay with the entry delay; `no_entry_delay` = Stay arm with no entry delay (panel mode 7: delay zones alarm at once). Also used by `arm_with_stored_pin` mode `stay`. Set under Configure (1.0.7+) |
| `installer_code` | `CONF_INSTALLER_CODE` | str | Empty | Used once at setup unless **Remember installer code** is selected. Codes entered under **Configure** are saved. |

Optional codes are pre-filled as *suggested values*: emptying a field in
**Configure** removes the stored code.

## Validation rules

Enforced by `_validate_secrets()` in `config_flow.py` on every flow that accepts
codes (initial confirm, options, reauth):

| Field | Rule | Error key |
|---|---|---|
| Type 2 key | exactly 32 hexadecimal characters, if non-empty | `invalid_type2_key` |
| Type 1 key | exactly 8 digits, if non-empty | `invalid_type1_key` |
| User PIN | 4-6 digits, if non-empty | `invalid_user_pin` |
| Installer code | 4-6 digits, if non-empty | `invalid_installer_code` |
| PIN use | anything but `both` needs a stored user PIN (options form only) | `pin_use_needs_pin` |

Bind errors from step 1 use `port_in_use`, `host_unavailable`, `bind_denied`,
`bind_failed`. A listener timeout opens a retry screen.

## Flows

### Initial setup

The optional keypad preparation page precedes the four-minute listener.
Detection advances automatically to confirmation with the matching access
code field. Allow up to six minutes for authentication and discovery.
If you supply an installer code, setup requires panel capabilities and a
successful configuration read before creating the entry.

See [installation.md](installation.md) for the full walkthrough.

### Options: `init`

**Settings > Devices & Services > DSC PowerSeries Neo > Configure** re-collects the code fields,
**PIN use** and **Stay arming**. Host and port are not editable here. Use Reconfigure for those.
Saving triggers a reload of the config entry via the entry update listener.

Panel maintenance moved to the **DSC Panel** sidebar page (see the last section). The earlier
read-only maintenance menu under Configure (1.0.7 test builds) was removed once the page worked
on the panel.

### Reconfigure: `async_step_reconfigure`

Open the entry's overflow menu and choose **Reconfigure**. This re-runs the full
`user` -> `wait` -> `confirm` sequence against the existing entry, so you can
move Home Assistant to a new IP or change the port.

Safety check: if the panel that dials in during the `wait` step reports a
different Integration ID from the one the entry already has, the flow aborts
with `reconfigure_panel_changed` rather than silently re-pointing the entry at
another panel.

### Reauth: `reauth_confirm`

Started automatically by the coordinator when the panel rejects our
credentials. `repairs.is_auth_failure_reason()` classifies a disconnect reason
as an auth failure when it contains any of:

- `decryption failed`
- `panel rejected opensession`
- `panel rejected our requestaccess`

A Repairs issue (`<entry_id>_auth_failed`, severity **error**) is raised
alongside the reauth flow. Both clear once a session establishes successfully.

## Stored panel configuration

When an installer code is configured, the coordinator briefly enters installer
programming mode and reads:

| Section | Cached as | Used for |
|---|---|---|
| `[001][N]` | `zone_definitions` | Zone device classes; hiding disabled zones (definition `0`) |
| `[002][N]` | `zone_attributes_functional` / `zone_attributes_physical` | Bypassable / chime / EOL attributes |
| `[007][N]` | `pgm_partition_assignment` | Which partition a PGM belongs to |
| `[009][N]` | `pgm_types` | Discovering and naming command-output buttons |
| `[200][1]` | `partition_enabled` | Enabled partitions |
| `[201]`-`[208]` | `zone_partition_assignment` | Grouping zones under partitions |
| `[307][N]` | `zone_event_reporting` | Diagnostic attributes |

The cache includes wireless device information when available.
Home Assistant saves the configuration in `.storage/dsc_neo_itv2.<entry_id>`.
Removing the integration entry deletes its cache.

Refresh it on demand with the **Reload panel config** button or the
`dsc_neo_itv2.reload_panel_config` service after changing panel programming.

> Entering installer programming makes keypads display "Installer Programming"
> for a few seconds and, on some configurations, suspends alarm reporting for
> that window. The integration only does this on demand, never on a timer.

## Without an installer code

After a successful read, the cached configuration survives restarts even
if you clear the installer code. To refresh it, enter the code under
**Configure**, reload the panel configuration and clear the code again.

With an empty cache and no code, unused zone slots may appear. Zones use
the generic `opening` class. Partition membership and wireless tamper and
battery sensors may be missing. Command outputs use generic labels.

## Debug logging

```yaml
logger:
  default: info
  logs:
    custom_components.dsc_neo_itv2: debug
    custom_components.dsc_neo_itv2.dsc_itv2: debug
```

The protocol logger is very chatty on a live panel. Enable it only while
diagnosing, and remember packet dumps may contain key material. Scrub before
sharing.

## DSC Panel sidebar page (read-only)

The page is optional: **Show the DSC Panel page in the sidebar** is a checkbox in the setup's
last step and under **Configure**. On by default (also for entries made before the option). Off:
no sidebar entry and none of the page's commands; the alarm integration works as before.

Since phase 1d the page shows every stored installer setting of the panel (zones, partitions,
system options and times, main bell, PGM outputs, keypads, wireless system, TL280 communicator,
reporting, receivers, zone reporting), all read-only; see
[e7-panel-maintenance.md Section 11](e7-panel-maintenance.md#11-phase-1d-every-installer-section-read-only).
Settings marked ⚠️ are not yet compared with the keypad. A full read takes a few minutes.

The **Codes** tab shows the sections that are never read otherwise (access codes, phone numbers,
account codes, DLS/SA codes, TL280 integration ID and keys). It asks for the installer code and the master code (three wrong master codes lock it until a new session),
refuses while debug logging is on, keeps values masked until tapped and clears them after
2 minutes. They never go into a snapshot.

The **Users** tab shows the programmed users of the keypad's user menu (`[*][5]`): name, PIN or
proximity tag, partitions and attributes (supervisor, duress, bypass, ...). It asks for the master
code (the panel shows its user menu only with it) and does not keep it. The codes themselves
appear only on the Codes tab.

**Snapshots** can include the secure values (option on the Snapshots tab, needs the installer code
and the master code): they are stored encrypted with a key made from both codes, so a backup copy
is unreadable without them; "Secure values" on a saved snapshot opens them with the same codes.
Snapshots can be deleted from the list.

An admin-only **DSC Panel** entry in HA's sidebar (shield icon), added when the integration
loads. Start a read-only session with the installer code (empty = the stored code; the code is
kept only for that page visit and never stored or logged). Tabs: **Zones** (cards; a click opens
type `[001]`, attributes `[002]` and, for wireless zones, `[804]` settings), **Keypads**
(`[861]`), **System times** (`[005]`), **Communicator** (TL280 `[851]`, shown only, never
writable). Changes are kept in the page and listed under *Review changes* (undo per change);
**Save stays disabled** (phase 2). Reading is refused while armed or in exit delay. Access-code
sections are never read (checked in the backend as well).

Reading uses one short read-only installer session per area (zone 1 type first as a control
read); the keypad stays silent. On the reference system a full read takes about 20 s (zones 7 s,
wireless 9 s, the rest 6 s); a progress strip shows the steps. Fresh zone types also refresh
HA's cached zone details (no stored installer code needed).

With multiple panels, select the panel by name and TCP port before starting a session.
End that session to switch panels. Each panel has its own snapshot folder. Older files
in the shared folder remain on disk. To make one visible, verify its origin and copy
it into that panel's folder without overwriting an existing file.

**Snapshots** tab: *Save snapshot* first reads every area fresh from the panel (about 20 s, with
the progress strip, whatever tabs were opened), then writes them to `/config/dsc_neo_itv2/snapshots/<entry_id>/snapshot-YYYYMMDD-HHMMSS.json`
(format `dsc_neo_itv2.snapshot/1`: per area the read time, per item the title, per setting the
value, text, raw bytes, source and `verified`). The folder is in HA's config, so snapshots are
part of HA backups. No access codes are read, so none are in a snapshot. The tab lists the saved
files (newest first) with a download button. The backend also never stores a read older than 5 minutes: such an
area is read again before the file is written (a full read takes about 2.5 minutes). If any area fails during that fresh read, nothing is saved and
the page says which area failed. Installer sessions are spaced 1 s apart (the panel refuses a
session that starts right after the previous exit with code 16, which is retried once). **Compare** picks a *Before* snapshot and an
*After* (another snapshot, or *Panel now* = this session's read) and lists only the settings
whose value differs ("before → after"), plus items present on one side only; read times and
other metadata are ignored. Typical use: snapshot, change settings at the keypad, *Read from
panel*, compare the snapshot with *Panel now*.

**Hidden settings:** a few settings are hidden for some device kinds (for example the event
counter on wireless door contacts); see
[e7-panel-maintenance.md Section 10](e7-panel-maintenance.md#10-hidden-settings) for the list.
