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
| `pin_use` | `CONF_PIN_USE` | str | `both` | Which actions the stored PIN does without a code: `both` (arm and disarm), `disarm_only`, `arm_only`, `none`. An action it doesn't cover needs a typed code; the alarm entity keeps its keypad whenever one does, and an action the PIN covers works with an empty code. Bypass, command outputs and the `*_with_stored_pin` services always use the stored PIN. Set under Configure |
| `stay_arming` | `CONF_STAY_ARMING` | str | `normal` | How "arm home" arms: `normal` = Stay with the entry delay; `no_entry_delay` = Stay arm with no entry delay (panel mode 7: delay zones alarm at once). Also used by `arm_with_stored_pin` mode `stay`. Set under Configure |
| `enable_panel` | `CONF_ENABLE_PANEL` | bool | True | Show the optional DSC Panel sidebar page for administrators. |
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

Open **Settings > Devices & services > DSC PowerSeries Neo > Configure**
to edit credentials, **PIN use**, **Stay arming** or the sidebar setting.
Saving reloads the integration and can briefly interrupt the connection.
Use **Reconfigure** for the host and port.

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

The integration can read the panel during initial discovery, when a stored
installer code is available and the configuration is missing, or when you
request a refresh. A normal reconnect reuses the saved configuration.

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

After changing panel programming or replacing a device, use **Reload panel
config** or the [reload action](services.md#dsc_neo_itv2reload_panel_config).
Check `reload_status` on the button for completion. An accepted request can
wait for the panel to reconnect.

> A full read enters installer programming. Keypad indications vary, and
> reporting may be interrupted. Choose a maintenance window with all partitions
> disarmed and no other programming session active.

## Without an installer code

After a successful read, the cached configuration survives restarts even
if you clear the installer code. To refresh it, enter the code under
**Configure**, wait for reconnection and press **Reload panel config** once.
Wait for `completed` before clearing the code again. If the read fails,
check `reload_error` before retrying.

With an empty cache and no code, unused zone slots may appear. Zones use
the generic `opening` class. Partition membership and wireless tamper and
battery sensors may be missing. Command outputs use generic labels.

## Debug logging

See [troubleshooting](troubleshooting.md#debug-logging) for logger settings
and redaction guidance. Turn off packet and WebSocket debug logging before
entering credentials.

## DSC Panel sidebar page (read-only)

Administrators can inspect settings without writing changes to the panel.
Use **Show the DSC Panel page in the sidebar** during setup or under
**Configure** to enable or disable the page. The alarm integration works
with the page disabled.

### Reading settings

Select the panel by name and TCP port. End the current session before
switching panels. For installer settings, enter the installer code or use
the stored one. The page can read zones, partitions, outputs, keypads,
wireless settings and communicator options. A full read can take several
minutes. A warning symbol marks settings awaiting keypad verification.

- **Users** requires the master code and shows user details and permissions.
- **Codes** requires both the installer and master codes. Values are masked
  until selected and clear after two minutes. Three incorrect master codes
  lock this tab for the session. Debug logging can prevent access.
- **Wireless data [804]** shows raw responses. A reply alone does not
  establish enrollment. See [wireless settings and snapshot compatibility](e7-panel-maintenance.md#10-wireless-settings-and-snapshot-compatibility).

### Snapshots

**Save snapshot** reads settings and saves a JSON file in
`<config>/dsc_neo_itv2/snapshots/<entry_id>/`. Wait for the progress indicator
to finish. If an area read fails, check the reported error before retrying.
User data can reflect the last user-menu read in the session.

A standard snapshot excludes the **Codes** values. **Include secure values**
adds those values in an encrypted section and requires both codes. Use
**Secure values** to open that section with the same codes. Other settings
remain readable. Keep snapshots, downloads and Home Assistant backups private.

Use **Compare** to check two saved snapshots or compare one with **Panel now**,
which uses the current session’s readings. Older snapshots can contain hidden
fields that the comparison skips. You can download or delete saved snapshots
from the list. Older files in the shared folder remain on disk. Verify which
panel a file belongs to before copying it into that panel’s folder.
