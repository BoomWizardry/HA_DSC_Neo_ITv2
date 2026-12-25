# Entity reference

One DSC Neo device represents each panel. Its global entities include
connectivity, system trouble, firmware and configuration reload.

Each exposed zone and enabled partition has a separate device linked to
its panel. A shared zone appears once. Assign the zone to its physical
room in Home Assistant. Its optional bypass switch follows that device.
The zone model shows the wireless family when recognized, otherwise
`Alarm zone`. A slot is identified by its number within the panel, so
replacing the detector in that slot retains its device identity.

After enabling a zone or changing its type, use **Reload panel config**.
Home Assistant adds eligible sensors and bypass switches for zones already
reported by the panel. A new zone can take until its first status report
to appear. Bypass switches remain disabled by default.

Partition devices use the panel label, for example `DSC Neo · Maison`.
They group the alarm control, counts, status sensors and command outputs.
The primary entity inherits the device name. A Home Assistant device name
override takes precedence over the panel label.

### Upgrade checks

Existing entity unique IDs remain unchanged. Review device-based
automations and area assignments because entities now belong to child
devices. The panel's area is not automatically copied to every sensor.
Existing enabled and disabled preferences should remain intact. Newly
registered controls use numbered IDs such as
`alarm_control_panel.dsc_neo_partition_01`. Home Assistant resolves naming
collisions. Use the actual registered entity ID for dashboards.

The coordinator sends updates to entities through dispatcher signals.
It also requests status from the panel to reconcile missing reports.

Most controls require an active connection. The [reload button](#reload-panel-config)
can queue a request offline when an installer code is configured.

## Defaults for new entities

Existing registry entries retain their enabled or disabled setting. To enable
an optional entity, open the DSC device in Home Assistant and select the entity.

- Zone sensors and partition controls remain enabled. Bypass switches are
  optional. The `dsc_neo_itv2.bypass_zone` action accepts the config entry,
  partition, zone and desired bypass state independently of the switch.
- Fire, fire pre-alert, burglary, alarm memory, ready and trouble sensors
  remain enabled for each partition. The combined alarm, entry and exit
  delays, chime, programming mode, counts and status summaries are optional.
- Panel connection, firmware and system trouble remain enabled. Connection
  state, panel time and individual trouble groups are optional. System
  trouble lists the affected groups in `active_groups`.

## `alarm_control_panel`

One per enabled partition.

| Property | Value |
|---|---|
| Unique id | `{entry_id}_partition_{n}` |
| Supported features | `ARM_AWAY`, `ARM_HOME`, `ARM_NIGHT` |
| `code_arm_required` | `False` when a user PIN is stored, otherwise `True` |
| `code_format` | `None` when a user PIN is stored, otherwise `NUMBER` |

### State mapping

Evaluated in priority order:

| Condition | State |
|---|---|
| partition in alarm | `triggered` |
| entry delay running | `pending` |
| exit delay running | `arming` |
| armed, mode is StayArm, StayArmNoEntryDelay or InstantStayArm | `armed_home` |
| armed, mode is NightArm or NightArmNoEntryDelay | `armed_night` |
| armed, any other mode | `armed_away` |
| otherwise | `disarmed` |

### Attributes

The partition exposes `partition_number`, `label`, `is_ready`, `is_entry_delay`,
`is_exit_delay`, `is_in_alarm`, `is_burglary_alarm`, `is_fire_alarm`,
`is_fire_pre_alert`, `is_alarm_in_memory`, `is_trouble`, `is_programming_mode`
and `is_door_chime_enabled`. Missing status bytes can leave flags unknown.

The `readiness` attribute reports the panel’s most recent explicit arming readiness.
Both `ready` and `ready_to_force_arm` keep `is_ready` true and the Ready sensor on.
During `ready_to_force_arm`, the panel can begin arming with an eligible zone open.
This does not guarantee arming will complete. An explicit not-ready report gives
`not_ready`. The value is `unknown` before the first report of a session, after
an arm/disarm notification, or when the panel reports a mode without readiness
information. The integration never infers readiness from zone attributes.

The `is_programming_mode` attribute and optional Installer programming sensor
follow both the partition status bit and installer entry and exit notifications.
During remote programming, a fresh status report can still show the bit clear.
An installer entry keeps the indicator on for that partition until exit, even
when the bit is clear. Exit leaves the independent status bit in effect.
Bypass menu notifications do not count as installer activity.

If no exit arrives within 15 minutes of the latest entry, the integration
reports unknown unless the status bit is set. This local limit does not end
programming on the panel. Another installer notification or a new connection
resolves the expired notice. The raw partition status remains unchanged.

The partition attribute `is_door_chime_enabled` and optional Door chime
enabled sensor follow live one-byte chime maps (0x0819) and partition
snapshots. They remain unknown until either reports the state. Chime
updates require no additional reads and do not establish alarm status.

Use `open_zone_count` and `bypassed_zone_count` for totals. They remain
unknown until all assigned active zones report. Lists can be partial.

Other attributes include
`is_walk_test`, `is_audible_bell`, `is_quick_exit`, `is_bypassed`,
`exit_delay_seconds`, `entry_delay_seconds`, `last_user_id`,
`open_zones` (list of `{zone, label}`), `bypassed_zones` (list of
`{zone, label}`), `raw_status1` / `raw_status2` / `raw_status3` (hex).

## `binary_sensor`

### Zone

One primary sensor per enabled sensor zone. Enrolled wireless zones also
have two diagnostic binary sensors, Tamper and Low battery, enabled by
default. Each flag stays unknown until its own notification or a complete
zone record arrives in this connection. The same applies to the primary
sensor attributes for those flags. The battery flag indicates a warning,
not a percentage. Both diagnostics use existing coordinator updates.
The first configuration read with an installer code checks wireless enrollment
for defined zones. Cached reconnects skip this read. Use Reload panel config
to refresh enrollment or populate an older cache.
If enrollment is removed, existing diagnostics become unavailable.

| Property | Value |
|---|---|
| Unique id | `{entry_id}_zone_{n}` |
| `is_on` | zone open bit is set |
| Device class | specific definition → wireless profile → interior or opening fallback |
| Available | zone enabled and panel connected |

Device class resolution (`_resolve_device_class`):

1. `zone_definitions.device_class_for_definition()`: maps the panel's zone
   definition byte (`[001][N]`) to `smoke`, `gas`, `carbon_monoxide`,
   `moisture`, `heat`, `cold`, `safety`, `tamper`, `problem` or `sound`.
2. Known wireless profiles select `motion` for PIRs (including cameras),
   `opening` for contacts and `safety` for panic buttons.
3. Remaining interior zones use `motion`. Other zones use `opening`.

New zones suggest IDs such as `binary_sensor.dsc_neo_zone_012`. Existing
registry IDs stay in place. Panel labels supply the default display name.
Renaming a zone leaves its classification unchanged. After upgrading,
check automations that depend on classes previously inferred from labels.
Use **Show as** in Home Assistant for a specific purpose such as a window.

`wireless_enrollment` is `unknown`, `none` or `enrolled`. Enrolled slots
expose a three-digit `wireless_prefix`. The `wireless_family` attribute
is populated for recognised families. A manual **Reload panel config**
refreshes these attributes. Serial numbers are omitted.

After replacing or enrolling a detector, use **Reload panel config**.
The experimental `wireless_enrollment_changed` attribute compares the full
enrollment record with the last valid record for that zone, even when both
devices belong to the same family. No additional panel reads are scheduled.

- `true` means the record changed, including a confirmed empty slot becoming
  populated or the reverse. Check `wireless_enrollment` for the current state.
  A change alone cannot prove that a physical device was replaced.
- `false` means the two records match.
- `null` means there is no comparison. The first valid read establishes a
  baseline. A failed read, missing reply or invalid record leaves the last
  confirmed baseline intact. A timeout can leave later zones unobserved.

Only a salted fingerprint per enabled zone is saved for comparison in the
local configuration cache. The comparison result resets when the integration
loads. A cached reconnect does not perform a new comparison. If saving the
cache fails, the new baseline may only be available in memory.

A successful **Reload panel config** creates one warning per changed zone in
**Settings → System → Repairs**. Check the detector assignment and any related
automations, then choose **Ignore**. The notice survives restarts. An unchanged
read leaves it alone, and a later change in that zone opens a fresh warning.
Removing the integration entry clears its enrollment notices.

Attributes: `zone_number`, `label`, `zone_definition`, `zone_type`,
`is_fire_zone`, `is_24_hour_zone`, `is_tamper`, `is_trouble`, `is_low_battery`,
`is_alarm`, `is_bypassed`, `raw_status` (hex).

After reconnecting, a zone can report an opening or bypass change before
its first complete status record. Until that record arrives, `is_trouble`
(the zone fault flag) and `raw_status` are unknown. An alarm list can set
`is_alarm` to true immediately. Only a complete zone record can confirm
that the alarm has cleared. Treat missing or `null` values as unknown.

The zone attributes `is_delinquent` and `is_alarm_in_memory` reflect bits
0x10 and 0x40 of the zone status byte. Both are unknown until a complete
zone record arrives.

### Panel connection

| Property | Value |
|---|---|
| Unique id | `{entry_id}_connection` |
| Translation key | `panel_connection` |
| Device class | `connectivity` |
| Category | diagnostic |

Attributes: `connection_state`, `session_id`, `host`, `port`.

### Trouble (aggregate)

System trouble follows the system bitmap (0x0822). Any active byte sets
it on. Off requires all 12 documented groups in the latest report with
no active bytes. Otherwise the state is unknown. A new connection resets
coverage. Some communicators only report partition or zone trouble, so
the system bitmap sensors can remain unknown. Use partition Trouble and
individual zone diagnostics for those reports. No extra reads are sent.

| Property | Value |
|---|---|
| Unique id | `{entry_id}_trouble_any` |
| Device class | `problem` |
| Category | diagnostic |

The `active_groups` and `raw_groups` attributes describe the latest bitmap.
Two additional attributes track individual panel power notifications (0x0823)
on Type 2 sessions reporting firmware 5.63. The observed layouts come from
an HS2064 with a TL280.

| Attribute | What a true value means |
|---|---|
| `ac_failure` | The panel reported loss of its AC supply. |
| `battery_missing` | The panel reported its backup battery missing. A low battery is a different condition. |

Each starts as `null` on connection. A matching restoration sets only that
attribute to `false`. These are the last individual reports in this session.
An existing fault may go unreported after reconnect. The aggregate can remain
unknown even when a power attribute is true. Individual reports do not set or
clear group bits, generate group events, or change Repairs issues.

### Trouble group

One per documented group. An omitted byte leaves that group unknown with
null bitmap and bit list. Omission does not clear a Repairs issue.

| Property | Value |
|---|---|
| Unique id | `{entry_id}_trouble_group_{gg}` (2-digit, zero padded) |
| Name | `Trouble: <group label>` |
| Device class | `problem` |
| Category | diagnostic |

Attributes: `group_id`, `group_label`, `bitmap`, `bits_set`.

### Partition sub-states

Eleven per partition. Unique ID `{entry_id}_partition_{n}_{kind}`. The device
name supplies the partition label.

| Kind | Device class | Category |
|---|---|---|
| `alarm` | `safety` | - |
| `fire_alarm` | `smoke` | - |
| `burglary_alarm` | `safety` | - |
| `fire_pre_alert` | `smoke` | - |
| `alarm_in_memory` | `problem` | diagnostic |
| `trouble` | `problem` | diagnostic |
| `exit_delay` | `running` | diagnostic |
| `entry_delay` | `running` | diagnostic |
| `ready` | - | diagnostic |
| `chime_enabled` | - | diagnostic |
| `programming_mode` | - | diagnostic |

## `sensor`

### Panel-level

| Entity | Unique id | Notes |
|---|---|---|
| Communicator firmware | `{entry_id}_firmware` | diagnostic, **available offline** |
| Connection state | `{entry_id}_connection_state` | `enum`: `disconnected`, `handshaking`, `connected`, `failed`. **available offline**. Attributes `host`, `port`, `session_id` |
| Panel time | `{entry_id}_panel_time` | `timestamp`, **disabled by default**, **available offline** |

### Per partition

| Entity | Unique id | Notes |
|---|---|---|
| Open zones | `{entry_id}_partition_{n}_open_zones` | measurement; attribute `open_zones` |
| Bypassed zones | `{entry_id}_partition_{n}_bypassed_zones` | measurement; attribute `bypassed_zones` |
| Fire status | `{entry_id}_partition_{n}_fire_status` | enum `ok` \| `trouble` \| `pre_alert` \| `alarm` |
| Burglary status | `{entry_id}_partition_{n}_burglary_status` | enum `disarmed` \| `not_ready` \| `ready` \| `exit_delay` \| `armed` \| `entry_delay` \| `alarm` |
| System status | `{entry_id}_partition_{n}_system_status` | enum `ok` \| `armed` \| `trouble` \| `alarm` |

Enum sensors evaluate highest-severity-first, so `alarm` always wins.

## `switch`

### Zone bypass

Home Assistant excludes keyswitch and 24-hour zones, including fire zones,
from the bypass switch and dashboard card. This is an integration policy.
If zone attribute 4 (Bypass Enabled) is explicitly off, the switch becomes
unavailable and the card rejects the request. When that attribute is unknown,
the controls retain their existing zone type checks. A refresh preserves
existing entity IDs and preferences when a zone changes type.

| Property | Value |
|---|---|
| Unique id | `{entry_id}_zone_{n}_bypass` |
| Translation key | `zone_bypass` |
| Category | config |
| Name | Bypass (on the zone device) |
| `is_on` | zone is currently bypassed |

Attributes: `zone_number`, `label`.

After reconnecting, the switch shows `unknown` until the panel reports the
zone's bypass state. A toggle requires a known state. If the session or
bypass state changes while the toggle is queued, check the switch and retry.
Explicit turn-on and turn-off commands still specify their own target state.

The switch looks up the zone assignment on each use. It sends a request
only when exactly one enabled partition matches. For a shared zone, use
`dsc_neo_itv2.bypass_zone` with the intended partition. If assignments are
missing, check the panel configuration before using the switch.

The integration uses the stored user PIN if available. The switch reflects
the bypass flag reported by the panel. Sending a request alone does not
confirm a change.

The integration listens for bypass reports before sending a write. It
uses individual reports and recognized 128-zone bypass maps. A map that
arrives before the first zone report updates existing bypass switches.
The integration retains those bits for the current connection only. A map
alone cannot create a zone, establish whether it is open or count toward
zone synchronization.

A disarm without a map, an unresolved partition mismatch, or an
unconfirmed write can trigger a delayed zone read. Startup sync and periodic
partition checks remain enabled. A complete all-clear bypass map can
also satisfy the next disarm within 250 ms when it arrives first.
An intervening zone snapshot, bypass update or arming invalidates it.

On TL280 5.63, an entry delay with flags `0x01` and a positive duration
sets the partition to pending. Disarming clears the delay.

Recognized zone trouble notifications update tamper and low battery
independently. They do not establish the system trouble bitmap or
replace a complete zone record. Panel power reports are handled separately
under [Trouble (aggregate)](#trouble-aggregate).

## `button`

### Command outputs

The integration uses cached PGM programming to select command outputs
for each enabled partition (`[*][7][1..4]`). Clearing the installer code
preserves this filtering. With neither cached PGM types nor an installer
code, all four generic controls are available.

| Property | Value |
|---|---|
| Unique id | `{entry_id}_partition_{n}_command_output_{k}` |
| Category | config |

The name is resolved from the panel's PGM programming: the integration looks up
which PGMs are programmed with a type code that responds to `[*][7][k]`
(`COMMAND_OUTPUT_PGM_TYPES` in `const.py`) and are also assigned to this
partition.

- Exactly one match -> the button is named after `PGM_TYPE_NAMES[type_code]`
  (e.g. "Sensor reset", "Command output 1").
- Multiple matches -> generic `Command output k`.
- No matches -> no entity is created for that output.

Icon: `mdi:smoke-detector-variant` for Sensor Reset (PGM type 103), otherwise
`mdi:electric-switch`.

Attributes: `partition`, `output`, `matching_pgms` (list of
`{pgm, type_code, type_name}`).

### Reload panel config

| Property | Value |
|---|---|
| Unique id | `{entry_id}_reload_config` |
| Translation key | `reload_panel_config` |
| Category | config |
| Available | only when an installer code is configured |

Check `reload_status` and `reload_error` for the latest manual request.
The button also reports `last_fetched_at`, `enabled_zones` and
`enabled_partitions`. See [reload states and errors](services.md#dsc_neo_itv2reload_panel_config).

## Events

The integration fires these on the HA event bus:

| Event | Fired when |
|---|---|
| `dsc_neo_itv2_alarm` | any alarm condition |
| `dsc_neo_itv2_arm` | an arm notification arrives, including at exit start and completion |
| `dsc_neo_itv2_disarm` | a partition is disarmed |
| `dsc_neo_itv2_zone_change` | a zone changes state |
| `dsc_neo_itv2_trouble_change` | a trouble group toggles |
| `dsc_neo_itv2_partition_alarm` | a partition enters/exits alarm |
| `dsc_neo_itv2_fire_pre_alert` | fire-alarm verification window opens |
| `dsc_neo_itv2_user_activity` | per-user keypad activity |

### Partition alarm types

For alerts covering every partition alarm, filter `dsc_neo_itv2_partition_alarm`
on `active: true`. An automation filtering only on `kind: burglary` can miss
an alarm when its cause is unknown. A restoration still sends `active: false`
and `kind: restored`.

The integration infers fire and burglary from active zones explicitly assigned
to the alarming partition. A shared zone can contribute to each assigned
partition that reports an alarm. Both flags can be on. In that case the
single activation event uses `kind: fire`.

If neither type is supported by zone evidence, the partition stays triggered,
the event uses `kind: unknown` and both type-specific alarm sensors show
Unknown. This can happen when the assignment map is missing, a zone report
arrives later, or a keypad alarm has no reported zone.

While the partition is in alarm, a new zone alarm or a confirmed zone clear
updates the type sensors without waiting for another partition report. If all
supporting evidence clears, the type returns to Unknown while the partition
remains triggered. The original activation event keeps the type known at that
moment. To respond to a later classification, watch the fire and burglary
binary sensors. A type change sends no additional activation or restoration.

### Arm events

Arm events and user activity events with `action: arm` include `arm_phase`.
Both reports remain available because the panel can select a different final mode.
For example, a Stay request can finish as Night. The values are:

- `exit_start` when the next bundled message starts that partition's exit timer,
  or a separate active timer follows an initial arm within 250 ms. Only
  the two bus events for an ambiguous initial arm wait for this timer.
  The partition state updates immediately. A subsequent arm or disarm
  flushes the earlier report first. Disconnect or unload cancels pending events.
- `exit_complete` for the first arm report within 500 ms after that partition's
  explicit zero-duration exit end. A disarm or new timer clears this association.
- `unclassified` for other reports, including instant arming without timer evidence.

Filtering for `exit_complete` covers observed delayed cycles only. Use the
alarm entity's armed states to include instant arming.

## Repairs issues

| Issue id | Trouble group | Severity |
|---|---|---|
| `{entry_id}_trouble_group_01` | Service required | warning |
| `{entry_id}_trouble_group_02` | Battery | warning |
| `{entry_id}_trouble_group_04` | AC trouble | warning |
| `{entry_id}_trouble_group_11` | Communications | error |
| `{entry_id}_auth_failed` | - | error |

Issues are created and deleted idempotently as the panel's trouble bitmap
changes, and all are cleared on unload.

## Optional zone bypass card

The card ships with the integration. Only Home Assistant administrators
can use it. Enable the DSC Panel feature and register the following
dashboard resource once as a **JavaScript module**.

`/dsc_neo_itv2_frontend/dsc-bypass-card.js`

Add a manual card using the actual zone binary sensor ID and an assigned
partition. The bypass switch can remain disabled.

```yaml
type: custom:dsc-bypass-card
entity: binary_sensor.dsc_neo_zone_012
partition: 1
```

The card asks for a user PIN for each change. It uses a separate WebSocket
command outside the installer session. The integration does not save this
PIN to the configuration or fall back to a stored PIN. Keep debug logging
off for the integration and WebSocket API. Use a trusted connection.
The target partition must be disarmed. The card waits for the panel's
bypass report. If the change is unconfirmed, check the keypad before retrying.

### Optional bypass timing

For one test, set only `custom_components.dsc_neo_itv2.timing` to
`debug` with `logger.set_level`. Restore it to `warning` afterwards.
Leave DSC session and WebSocket debug logging off. The card's PIN guard
remains active. Timing lines show partition and zone numbers, bypass state,
menu phase (0 entry, 1 exit), access and mode, and response codes.
They omit credentials, user references and packet bodies.

Times are relative to the start of the latest bypass attempt on that panel.
TX marks a send attempt. RX marks decoded messages, including bundled ones.
For up to 15 seconds, unrelated reports can appear in the same window.
A response in that window alone does not establish command success.

For bypass writes, menu entry and exit reports must match the connection,
partition, interactive access and user bypass mode. A matching zone report
can end the post-write wait early. Each wait is capped at 500 ms. A panel
without menu notifications retains the original entry delay. Exit is still
sent on cleanup. A missing exit report does not negate a confirmed zone
state. Generic command responses alone cannot confirm a bypass.


## Partition refresh timing

The coordinator checks for work every minute after startup recovery. A complete
three-byte ready/disarmed report (first byte 02, second 00 or 20 for chime,
third 00 or 10) allows
the next two ordinary reads for that partition to be skipped. A report aged
150 seconds or more is due at the next pass (normally about three minutes
after receipt). The HS2064 reported third byte 10 while idle. Its precise
meaning is unknown and the raw byte is preserved. Any other nonzero
third byte keeps normal polling. Deferring a read can delay correction of a missed notification. Busy
sessions and transport failures can delay reads further.

Armed, incomplete and troubled partitions keep their usual cadence. Trouble,
programming and bypass notifications invalidate quiet periods across the
panel. Live events are processed immediately. The heartbeat, initial sync,
reconnect and missing-data retry are unchanged.


## Silent connection recovery

After authentication, 130 seconds without a complete incoming protocol
frame closes that session. Heartbeat acknowledgements count even though
they generate no Home Assistant events. Partial reads and outgoing commands
do not extend this deadline. The listener remains available while the
communicator retries. The reconnect delay depends on the communicator.
The next handshake starts normal state synchronization. No additional
polls are sent. Commands already transmitted cannot be recalled.
