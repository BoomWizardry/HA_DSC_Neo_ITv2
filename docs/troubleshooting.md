# Troubleshooting

## Quick diagnosis

Check `binary_sensor.<panel>_panel_connection` first. For more detail,
enable the optional `sensor.<panel>_connection_state` diagnostic.

| Value | Meaning |
|---|---|
| `disconnected` | Listener is up, panel has not dialled in |
| `handshaking` | Panel connected, handshake in progress |
| `connected` | Session established, notifications flowing |
| `failed` | Handshake or session failed. Check the log and Repairs |

## Symptom -> cause -> fix

| Symptom | Likely cause | Fix |
|---|---|---|
| Listener timed out | No communicator connected within four minutes | Check the destination IP and port, then retry. Prepare the keypad before starting the timer. |
| `discovery_dimensions` | Missing panel capacity information | Wait for a stable connection and retry discovery. |
| `discovery_config` | Configuration read incomplete | Verify the installer code and check logs for missing replies. An incomplete read alone cannot identify a wrong code. |
| System trouble shows **Unknown** | Some trouble groups have yet to report | Check the keypad for current trouble information. |
| `port_in_use` | Another process owns the port | `ss -ltnp \| grep 3072`; pick another port and update `[851]` to match |
| `bind_denied` | Port < 1024, or container lacks the capability | Use a port >= 1024 |
| `host_unavailable` | The bind address isn't on this machine | Use `0.0.0.0` or a real interface IP |
| Stuck in `handshaking`, then `failed` | Wrong Type 2 key or Type 1 ID/code | Re-check `[851][700]` (Type 2) or `[851][422]`+`[851][423]` (Type 1). A Type 1 check-byte mismatch is logged explicitly |
| Reauth prompt keeps returning | Credentials still wrong | Compare against the keypad values character by character; the Type 2 key is 32 hex characters, not 32 decimal digits |
| Connects, then drops every few minutes | Poll interval / another integration session already in use | Check `[851][429]`; make sure DLS, Alarm.com or another ITv2 client isn't holding the same session slot |
| Zones missing | No installer code, or those zones have definition `0` | Add the installer code in Configure, then press **Reload panel config** |
| Zones exist but are `unavailable` | Zone disabled in `[001][N]`, or panel disconnected | Reload panel config; check connection state |
| Wrong zone device classes | Missing profile or generic zone definition | Reload panel config to refresh wireless profiles or set **Show as** in Home Assistant |
| Zone labels are blank or wrong | Labels not programmed at the keypad | Program them in `[000][001]`, then reload panel config |
| Arming does nothing | No user PIN stored and no code supplied | Enter the code in the UI prompt, or store a user PIN in Configure |
| `Invalid access code` in the log | Stored user PIN is not valid on the panel | Verify the PIN at the keypad; check its partition permissions |
| Bypass switch missing or unavailable | 24-hour or keyswitch zone, or bypass disabled | Check the zone type and attribute 4 in [002]. Use **Reload panel config** after programming changes. |
| Bypass change unconfirmed and no user PIN sent | The panel may require a user PIN for bypassing | Check the keypad before retrying. If the panel requires a PIN, set **Stored user PIN** in the integration options. |
| Command-output button missing | Installer-code discovery found no matching PGM | Program the PGM in `[009]`, then reload panel config |
| Command output does nothing | PGM programmed but not wired, or wrong partition | Check `[009][N]` type and `[007][N]` partition |
| **Reload panel config** is unavailable | No installer code is stored | Check [configuration without a stored code](configuration.md#without-an-installer-code). |
| Unsure whether a manual refresh finished | The keypad may stay quiet | Check [reload status and errors](services.md#dsc_neo_itv2reload_panel_config) in Developer Tools → States. |
| Panel time drifts | Neo panels drift | Automate `dsc_neo_itv2.set_date_time` nightly |
| Entities orphaned after re-programming | Stale registry entries | Reload panel config. Pruning runs automatically afterwards |

## Repairs issues

| Issue | Meaning | Action |
|---|---|---|
| Service required | Panel `[*][2]` service trouble | Check the keypad trouble menu |
| Battery | Low or missing battery at the panel or an auxiliary supply | Check `[*][2]` group 02 for the affected supply |
| AC trouble | AC power fault at the panel or a connected device | Check `[*][2]` group 04 for the affected equipment |
| Communications | Panel cannot reach its receiver | Check network/cellular path |
| Authentication failed | Wrong integration credentials | Follow the reauth prompt |

Trouble issues clear themselves when the panel clears the underlying trouble.

## Debug logging

```yaml
logger:
  default: info
  logs:
    custom_components.dsc_neo_itv2: debug
    custom_components.dsc_neo_itv2.coordinator: debug
    custom_components.dsc_neo_itv2.dsc_itv2: debug
```

Reload the `logger` integration (or restart) to apply. The `dsc_itv2` logger
emits per-packet detail and will fill your log quickly on a busy panel. Turn it
off once you have what you need.

The packet logs omit the session ID and show only metadata for installer
section replies, enrollment messages, zone alarm reports (`0x0840`) and
bundled packets. Zone alarm warnings include the payload length only.
Other messages can still include raw data and decoded values. Review logs
before sharing.

## Diagnostics

**Settings > Devices & Services > DSC PowerSeries Neo > overflow menu > Download
diagnostics.**

The integration exports a summary of the connection, firmware, timing,
synchronization, capacities, counts and cache format. Missing zone and
partition numbers are included to help identify gaps. When the integration
is unloaded, only the entry schema version is available.

For startup issues, download diagnostics before reloading again. The listener
automatically keeps up to 16 incoming attempts from its first five minutes in
memory. Each row in `coordinator.startup_attempts` gives the arrival time in
milliseconds since listener startup and the handshake outcome. A
`repeated_open` means another session opening arrived while the listener
was waiting for the echo acknowledgement. The cause remains unknown.
`connected` confirms the handshake only. Check synchronization separately.
Unloading or restarting clears the history.

The summary omits entry titles and IDs, configuration data and options,
network addresses, labels, zone assignments, user slots, raw status bytes
and live alarm states. Older downloads may contain the Integration ID in
the title even if its own field says it was redacted.

## Network checks

```bash
# Is the listener up?
ss -ltnp | grep 3072

# Is the panel reaching it?
sudo tcpdump -ni any tcp port 3072
```

If you run Home Assistant in Docker, the port must be published
(`-p 3072:3072`) or the container must use host networking. In a VM, check the
hypervisor's NAT/bridge configuration.

## Security

- **Never paste unredacted diagnostics, packet captures, `[851][422]`,
  `[851][700]`, your installer code or user PINs into a GitHub issue.** Anyone
  with the Integration ID and access key can arm, disarm and reprogram your
  panel.
- Do not port-forward the ITv2 port from the internet. If you need remote
  access, use a VPN.
- Share only the fields needed to reproduce the issue. Review missing slot
  numbers and counts before posting. The surrounding Home Assistant report,
  filenames, debug logs and older downloads can contain identifying details.
- On a multi-homed host, bind to the specific LAN interface rather than
  `0.0.0.0`.
- Change the factory defaults: Type 2 key `12345678...`, Type 1 access code
  `12345678`, installer code `5555`. All are published values.
- Storing a user PIN in the config entry means anyone who can call
  `alarm_control_panel.alarm_disarm` in Home Assistant can disarm your alarm.
  Leave it blank if you want HA to require the code every time.

## Reporting a bug

Include:

1. Home Assistant version, integration version, installation method
2. Panel model and communicator model + firmware (from the firmware sensor)
3. What you expected vs. what happened
4. Relevant `custom_components.dsc_neo_itv2` debug log lines, scrubbed
5. The relevant diagnostic summary after review

<https://github.com/BoomWizardry/HA_DSC_Neo_ITv2/issues>

## Checking status after a reconnect

In a diagnostics download, inspect `coordinator.synchronization`. This is a
snapshot of coverage since the current connection began. It includes later
replies and cannot tell whether the first request succeeded or how recently
a device reported. It sends no requests.

- `complete` means all configured zones supplied a full status record and
  all configured partitions supplied at least the arm and alarm status bytes.
- `incomplete` means at least one configured item is missing. Check the
  numbered lists in `zones.missing` and `partitions.missing`. A short reply or
  an individual change notification alone does not count as a full record.
- `unknown` means the expected membership of at least one group is unavailable
  and no known item is missing. For a group without configuration, `received`
  counts distinct reported slots and both `expected` and `missing` are null.
- `offline` omits prior counts until the next connection.

Counts depend on the cached configuration. A complete result does not verify
zone assignments or the current physical state. Share only the summary if
reporting a synchronization issue. Older exports can contain zone names.

## Timing a slow reconnect

After reloading the integration, download diagnostics and look under
`coordinator.connection_timing`. Durations use a monotonic clock in milliseconds.

| Field | Measurement |
| --- | --- |
| `listener_setup_ms` | Coordinator startup through cache loading and listener startup. Excludes earlier Home Assistant startup and teardown. |
| `incoming_count` | Connections handled since listener startup, including unsuccessful attempts. |
| `first_incoming_ms` | Listener ready to the first incoming connection handler, including any scheduling delay. |
| `session_start_ms` | Listener ready to the current session's incoming handler. Includes earlier sessions if the listener stayed up. |
| `handshake_ms` | Current handler start to the coordinator receiving the connected event. |
| `coverage_ms` | Connected event to the first zone or partition status report after which configured coverage was complete. |

The two incoming offsets share a starting point. Do not add them together.
A long first wait locates the delay before the coordinator handles a connection.
It cannot distinguish a communicator retry interval from a network delay.
A null value means the milestone has not been measured. Session fields are
null while offline. Coverage can remain null without known membership.
Check `synchronization` separately for current coverage.

## Open and bypassed zone counts after reconnecting

Each partition waits for a complete zone status record for every enabled
member. Until then its counts show Unknown and omit the zone lists. A
confirmed empty assignment reads zero. Shared zones count in each assigned
partition. Automations should check for a numeric state before comparing
counts. Converting Unknown to zero defeats this check.

Without assignments, partition 1 uses the enabled zones or, if definitions
are unavailable, the panel capacity (128 slots if unreported). This fallback
can include other partitions. Counts remain unknown if the panel never
reports the full expected range. Other partitions need an assignment map.

## Zone alarm confirmation

The scope of a zone alarm list (`0x0840`) is unverified. If a previously
active zone disappears from a list, the integration keeps its alarm flag
and requests zone status after a short delay. A complete status record for
that zone can confirm or clear the alarm. A repeated positive listing also
confirms it. Incomplete zone records are ignored.

If the panel stays silent, the last alarm indication may persist. The
integration retries during normal minute polling while connected and
outside programming sessions. Check the panel directly for current status.
Partition alarm events and alarm memory are handled separately.

## Partition summaries during reconnection

System and burglary summaries wait for the partition's second status byte
before showing OK, Ready or Disarmed. The alarm control panel can already
display the arm state from the first byte. Active alarms, trouble and
delays can appear as soon as the relevant evidence arrives.

Fire pre-alert needs the third status byte. If the panel only sends two
bytes, pre-alert can stay Unknown even when synchronization is complete.
The fire summary also waits for status from assigned, identified fire zones
before showing OK. An active fire-zone alarm flag blocks OK while the
partition alarm classification is pending. Without zone definitions the
integration cannot identify fire zones. Check the panel for confirmation.

## Capture a diagnostic timeline

An administrator can open **DSC Panel**, select the panel and choose **Start
recording** under **Diagnostic trace**. Leave the installer code blank to start recording. Recording
observes updates already arriving at Home Assistant and sends no panel commands.
The DSC Panel page must be enabled. Recording continues if you leave the page.

Choose **Stop recording**, then **Download JSON** and **Clear**. Each integration
entry holds one trace in memory, shared by its administrators. It stops after
five minutes, 256 events or 512 KiB of event data, whichever comes first.
It clears 15 minutes after stopping, on integration unload or on restart.
Clearing leaves any downloaded copies on your device.

The file contains relative times, connection changes, alarm flags, active zone
categories and their partition memberships under fresh random aliases. It omits
codes, labels, user IDs, addresses, real zone and partition numbers and raw
packets. Activity patterns and relationships can still be sensitive. Keep files
private and outside the checkout.

For maintenance checks, start recording before an authorised read-only session.
Return to the landing page after ending the session to stop and download.
The trace includes recovery and programming steps without request contents,
session identifiers, responses or error text. It can show a discarded stale
notification, cancellation of a delayed refresh, or a recovery send. A send
records local transmission only. Confirm actual panel state separately.

Trace version 3 separates programming notifications from the programming and
ready flags in partition reports. It also shows early bypass maps, individual
bypass and opening reports, and how many complete zone records arrived.
`snapshot=no` means the zone lacks a full report for this connection.
Treat unknown flags as unresolved. Recording starts manually and cannot
recover earlier events.

Version 4 adds trouble reports. Start recording before a planned maintenance
check and note what the keypad shows under `[*][2]` when trouble appears and
when it clears. The recorder observes incoming reports without polling.

- `partition_trouble` is a separate notification. The `trouble` field on a
  partition status row is unknown if the report omitted the flag.
- `system_trouble` lists the groups received, up to 12. For example, `G04=0,3`
  means bits 0 and 3 were set in group 4, counting from the least significant
  bit. Compare these with the keypad before assigning meanings. `clear` means
  the group reported zero. An absent group is unknown. Extra groups are counted only.
- `zone_trouble` shows recognized tamper and low-battery changes under zone
  aliases. For unsupported detail notifications, only the length is recorded.

Version 5 follows the most recent HA bypass request made during recording.
Start recording before using the switch or action. The trace gives the
requested zone a temporary alias such as `Z1`. A `bypass_request` marks
the attempt, before transmission. The integration records `bypass_confirmed`
when it sees a matching report or `bypass_timeout` when the wait expires.

On subsequent `zones` and `bypass_map` rows, `Z1 reported=no` means that
report showed the zone clear. `reported=unknown` means the report lacked
a complete, usable value for that zone. A delayed update can appear after a
timeout. Its timing alone cannot establish what caused it. Tracking ends
with the next request, a connection change or the end of recording.

Version 6 adds `power_detail` for recognized panel AC failure and missing
battery reports. Each row describes one condition only.

Version 7 adds `state=open`, `state=closed` or `state=unknown` to `opening` rows.
These describe the individual report, even when the last known state differs.
The `ready` and `partition` rows show `readiness` alongside the existing
`ready` flag. Both `ready` and `ready_to_force_arm` give `ready=yes`.
An explicit negative report gives `not_ready`. Other modes and missing
readiness data give `unknown`. Adjacent rows alone cannot tell you which
zone caused a partition to change readiness.

The reader accepts trace versions 1 through 7. Earlier traces omit fields
that were unavailable when they were recorded.
`read_body_returned` means the read routine returned, even if some answers were
missing. `session_cleanup` reports whether local captures were released.
`waiters_pending` covers all registered reply handlers, including legitimate
replacements. A pending handler alone does not establish a leak. Interruptions
and timeouts are marked for status, configuration and installer control requests.
Individual section reads are omitted to avoid filling the buffer.

From the repository root, run the offline reader with Python 3. Use a private
trace file for the event timeline or a diagnostics download for startup attempts.
Keep both files outside the checkout.

```sh
python3 tools/replay_alarm_trace.py /path/to/private/dsc-alarm-trace.json
```

For traces, the tool compares the recorded classification with what active assigned zones
suggest after each update. P1, P2 and so on follow encounter order. A difference
can show where evidence arrived late or went stale. It cannot establish the
physical cause of an alarm. The tool replays snapshots without contacting Home
Assistant or decoding packets. A short report without a known alarm bit stays
unconfirmed unless a memory transition latched the alarm.
