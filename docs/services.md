# Services

Every service takes `entry_id`: the config entry to act on. In the UI this is a
config-entry picker; in YAML it is the entry id string. Field schemas live in
[`services.yaml`](../custom_components/dsc_neo_itv2/services.yaml).

An unknown or unloaded `entry_id` raises `ServiceValidationError`.
Most actions require an active connection and can raise `HomeAssistantError`.
A configuration reload can queue while disconnected.

## `dsc_neo_itv2.bypass_zone`

Bypass or unbypass a single zone.

The integration enters the normal user bypass menu (`[*][1]`) with the stored
user PIN before writing the bypass, then exits the menu. Configure a user PIN
when the panel requires one for bypassing. This does not enter installer
programming. Concurrent bypass requests are serialized so their menu sessions
do not interleave. The integration waits for panel confirmation.
Choose the partition assigned to the zone and check its reported bypass
state if a request times out.

| Field | Required | Type | Notes |
|---|---|---|---|
| `entry_id` | yes | config entry | |
| `partition` | yes | 1-8 | |
| `zone` | yes | 1-128 | |
| `bypass` | yes | bool | `true` bypasses, `false` clears |

```yaml
action: dsc_neo_itv2.bypass_zone
data:
  entry_id: 01HE5J3MTQB5R5MJDXXXXXX
  partition: 1
  zone: 5
  bypass: true
```

The switch and dashboard card exclude 24-hour and keyswitch zones and
respect an explicitly disabled Bypass Enabled attribute. This direct action
sends the request independently of those UI filters. Panel programming and
user permissions can restrict the operation. [DSC's reference manual](https://docs.johnsoncontrols.com/dsc/r/DSC/en-US/PowerSeries-Neo-HS2016/HS2016-4/HS3032/HS2064/HS2064-E/HS2128/HS2129-E-Alarm-Controller-Reference-Manual/1.2/Programming/Programming-Descriptions/Zone-Setup/Assign-zone-attributes/Bypass-Enabled)
says bypass must stay disabled for fire zones.

## `dsc_neo_itv2.quick_exit`

Re-arm with a temporary exit delay so someone can step out without disarming.

| Field | Required | Type | Default |
|---|---|---|---|
| `entry_id` | yes | config entry | |
| `partition` | no | 1-8 | `1` |

## `dsc_neo_itv2.activate_fap`

Trigger a Fire, Auxiliary (medical) or Panic (police) alarm. Equivalent to
holding the F/A/P keys on a keypad.

| Field | Required | Type | Default |
|---|---|---|---|
| `entry_id` | yes | config entry | |
| `partition` | no | 1-8 | `1` |
| `type` | yes | `fire` \| `auxiliary` \| `panic` | |

> **This reports to your central station if monitoring is configured.** Do not
> wire it to a test automation.

## `dsc_neo_itv2.command_output`

Fire a panel programmable output. Equivalent to `[*][7][N]`.

| Field | Required | Type | Default |
|---|---|---|---|
| `entry_id` | yes | config entry | |
| `partition` | no | 1-8 | `1` |
| `output` | yes | 1-4 | |

The stored user PIN is sent automatically. What physically happens depends on
how the PGM is programmed in `[009]`: door strike, garage pulse, chime, etc.
Output 2 has a dedicated `sensor_reset` service which is usually clearer.

## `dsc_neo_itv2.sensor_reset`

Reset latched alarm sensors (2-wire smoke detectors, glass-break). Equivalent to
`[*][7][2]`. Requires PGM2 to be programmed as "Sensor Reset" (type `103`) in
section `[009]`.

| Field | Required | Type | Default |
|---|---|---|---|
| `entry_id` | yes | config entry | |
| `partition` | no | 1-8 | `1` |

## `dsc_neo_itv2.set_date_time`

Write the panel clock. Omit `datetime` to use "now".

| Field | Required | Type |
|---|---|---|
| `entry_id` | yes | config entry |
| `datetime` | no | datetime |

Useful as a nightly automation: Neo panels drift and a wrong clock produces
wrong event-log timestamps.

```yaml
alias: Sync alarm panel clock
triggers:
  - trigger: time
    at: "03:15:00"
actions:
  - action: dsc_neo_itv2.set_date_time
    data:
      entry_id: 01HE5J3MTQB5R5MJDXXXXXX
mode: single
```

The panel's packed date/time format only encodes years 2000-2063.

## `dsc_neo_itv2.reload_panel_config`

Re-read installer-only programming (zone definitions, partition enables, labels,
PGM types) and refresh the cache.

The action returns when the request is accepted. Check the **Reload panel config**
button in Developer Tools → States for the latest manual request from either
the button or the action. Its `reload_status` starts at `idle` each time the
integration loads. Automatic discovery leaves it alone.

- `queued` waits for a connection and panel capabilities. A pending request
  can run on reconnect, but does not survive reloading the integration.
- `running` means the background read has been scheduled or is in progress.
- `completed` means the required configuration was read and cached. Optional
  data may still be missing.
- `failed` sets `reload_error` to `disconnected`, `incomplete_configuration`,
  `cancelled`, `missing_installer_code`, `read_failed` or `cache_save_failed`.
  A failed cache save can leave fresh data in memory only. The next accepted
  request clears the error.

A full refresh replaces optional zone attributes and event reporting settings
with the bytes received during that refresh. Missing bytes remain unknown,
even when the zone type is unchanged. A reported zero is a known value.
If required zone definitions or partition assignments are missing, the
integration keeps the previous configuration.

A targeted DSC Panel read only updates the requested zone settings and the
control read. A changed definition invalidates the old options for that zone.
Targeted reads and delayed label updates preserve the timestamp of the last
full configuration read. If that time is unknown, it stays unknown until a
full read succeeds.
Use a full refresh after replacing hardware, even with the same zone type.

| Field | Required | Type |
|---|---|---|
| `entry_id` | yes | config entry |

Raises `HomeAssistantError` if no installer code is configured for the entry.

> This read enters installer programming. A keypad may show no visible change.
> Follow the [configuration refresh precautions](configuration.md#stored-panel-configuration)
> and check the button’s status to confirm completion.

## `dsc_neo_itv2.arm_with_stored_pin`

Arm a partition with the user PIN stored under **Configure**, whatever
**PIN use** says (1.1.0+). Meant for automations that confirm the
request themselves, for example a phone notification whose action needs
Face ID. Anyone who can call actions can arm with it.

| Field | Required | Description |
|---|---|---|
| `entry_id` | yes | Config entry of the DSC Neo integration |
| `partition` | no (default `1`) | Partition 1-8 |
| `mode` | yes | `away`, `stay` or `night`; `stay` follows the **Stay arming** setting (with or without entry delay) |

Fails with a validation error when no user PIN is stored.

```yaml
action: dsc_neo_itv2.arm_with_stored_pin
data:
  entry_id: 01HE5J3MTQB5R5MJDXXXXXX
  mode: away
```

## `dsc_neo_itv2.disarm_with_stored_pin`

The counterpart of `arm_with_stored_pin` (1.1.0+): disarm with the stored user
PIN whatever **PIN use** says, for automations that confirmed the request
themselves. Fields `entry_id` (required) and `partition` (default `1`). Fails with
a validation error when no user PIN is stored.

## Automation examples

### Announce which zones are open when arming fails

```yaml
alias: Alarm not ready
triggers:
  - trigger: state
    entity_id: binary_sensor.dsc_neo_partition_1_ready
    to: "off"
actions:
  - action: notify.mobile_app
    data:
      message: >
        Cannot arm. Open zones:
        {{ state_attr('alarm_control_panel.dsc_neo_partition_1', 'open_zones')
           | map(attribute='label') | join(', ') }}
```

### Bypass the garage zone when arming at night

```yaml
alias: Night arm with garage bypassed
triggers:
  - trigger: state
    entity_id: alarm_control_panel.dsc_neo_partition_1
    to: armed_night
actions:
  - action: switch.turn_on
    target:
      entity_id: switch.garage_door_bypass
```

### Reset smoke detectors after a fire alarm clears

```yaml
alias: Reset smokes after fire alarm
triggers:
  - trigger: state
    entity_id: sensor.dsc_neo_partition_1_fire_status
    from: alarm
    to: ok
actions:
  - delay: "00:00:30"
  - action: dsc_neo_itv2.sensor_reset
    data:
      entry_id: 01HE5J3MTQB5R5MJDXXXXXX
      partition: 1
```

### React to panel troubles

```yaml
alias: Alarm panel trouble
triggers:
  - trigger: event
    event_type: dsc_neo_itv2_trouble_change
actions:
  - action: persistent_notification.create
    data:
      title: Alarm panel trouble
      message: "{{ trigger.event.data }}"
```
