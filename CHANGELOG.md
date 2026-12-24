# Changelog

## 1.2.0 — Unreleased

### Upgrading from 1.1.3

Update in place and restart Home Assistant. Keep the existing integration
entry to preserve its identity, cached configuration and entity preferences.
Review device triggers, areas and dashboards after the upgrade. Each zone
and partition now has its own device linked to the panel. Existing entity
unique IDs stay the same. Newly registered entities use numbered IDs.

- Existing installer codes remain stored. Clear the code under **Configure**
  after a successful configuration read if you no longer want it retained.
- If an older cache lacks wireless information, use **Reload panel config**
  once with an installer code configured. Cached reconnects skip this read.
- Check automations that assume a clear system trouble state. An unreported
  group can leave the aggregate **Unknown** until the panel reports enough data.

### Setup and devices

- Prepare the keypad before the four-minute listener timer starts. Retry
  detection with the same address and port if the communicator takes longer.
- Setup detects the encryption type, authenticates the communicator and
  transfers the active connection to the integration after discovery.
- Use an installer code once by default, or opt in to keeping it. Discovery
  checks panel capacity before reading configuration. A failed installer
  read now stops onboarding instead of silently creating unused slots.
- Zone device classes now use panel programming and recognized wireless
  hardware. Renaming a zone no longer changes its sensor class.
- The sidebar identifies supported wireless device families and shows
  read-only settings for those devices, including camera PIRs.
- Enrolled wireless zones gain separate tamper and low-battery sensors.
  New installations enable the main controls and common status sensors.
  Additional diagnostics and bypass switches are optional.
- Select the target panel in the sidebar. Configuration snapshots are
  separated by panel. Removing an entry clears its discovery cache.

### Optional dashboard card

The [zone bypass card](docs/entities.md#optional-zone-bypass-card) ships
with the integration. Enable the DSC Panel feature, register the JavaScript
module once and add the card to your dashboard. Only Home Assistant
administrators can use it. Each bypass or unbypass request uses a PIN
entered for that request. The integration does not save that PIN.
The zone's bypass switch can remain disabled.

### Live state and recovery

- Process live zone bypass, tamper, battery and partition chime reports.
  Bypass writes require fresh panel confirmation.
- Distinguish arming start from completion, including separately delivered
  exit-delay notifications. Entry delays can now show **Pending**.
- Reduce periodic checks for quiet partitions and retain recovery reads
  when reports are missing. Close a silent session after 130 seconds so
  stale states become unavailable while the communicator reconnects.
- Use entry-specific device lookups where supported.

## 1.1.3 — 2026-12-23

Version 1.1.3 makes it easier to tell when the panel has reported enough
information to trust a zone count or partition summary.

### Status during reconnection

- Open and bypassed zone counts can show Unknown until all expected zones
  in that partition have reported. Automations should check for a numeric
  state before comparing counts. Avoid converting Unknown to zero.
- System and burglary summaries wait for enough partition data before
  reporting OK, Ready or Disarmed. The arm state may appear earlier.
- Fire status waits for reports from identified fire zones before showing OK.
  Fire pre-alert can remain Unknown if the panel omits the third status byte.

### Diagnostics and sidebar

- [Diagnostics](docs/troubleshooting.md) now separate listener setup, incoming
  connection, handshake and synchronization timing. The integration exports
  only selected troubleshooting fields. Review the full file before sharing.
- The Zones tab shows the configured zone type. Wired zones can also return
  wireless settings, so the sidebar no longer guesses enrollment or device
  type from those replies. Expand **Wireless data [804]** to see raw values.

### Upgrading and hardware testing

Restart Home Assistant after updating. If the old sidebar persists, refresh
the browser. This update requires no panel configuration refresh.

On one HS2064 with a TL280 running 5.63 (Type 2), all 15 configured zones
and four partitions reported after a restart. All 112 tracked entities were
available and the configuration cache was unchanged. In that run, coverage
completed 12.39 seconds after the listener became ready. Timing varies.

## 1.1.2 — 2026-12-23

Version 1.1.2 improves recovery after a Home Assistant restart or a lost panel connection.

### Reconnection and status

- Alarm, fire and burglary sensors can show Unknown while waiting for enough
  partition data to report Off. Partial updates no longer clear known alarm flags.
- An older connection closing or failing can no longer mark a newer active session offline.
- The integration retries missing zone and partition reports after startup.
  It also checks previously observed partitions when installer configuration is unavailable.
- Download [diagnostics](docs/troubleshooting.md) to see which zones and
  partitions have reported since connection. Complete coverage does not tell
  you how recently each zone reported.

### Configuration and upgrades

Incomplete or interrupted installer reads leave the previous zone mappings
in place. Existing caches remain usable without an automatic installer read.
If the assignments match the panel, no refresh is needed. If they differ,
follow the [installation guide](docs/installation.md) to use **Reload panel config**
with all partitions disarmed and the installer code available.

### Hardware testing

On one HS2064 with a TL280 running 5.63 (Type 2), all 15 zones and four
partitions reported after an integration reload. Reconnection took nearly
three minutes in that test. A manual configuration refresh preserved the
zone assignments and recorded the new encoding marker.

## 1.1.1 — 2026-12-22

First BoomWizardry stable release, based on [lnikon84's 1.1.0](https://github.com/lnikon84/HA_DSC_Neo_ITv2/tree/v1.1.0).

### Fixes

- Restore local connection on the tested TL280 with firmware 5.63 and Type 2.
  Other firmware and encryption selections retain the prior session response.
- Correct zone assignments by reading each group of eight zones least-significant bit first.
- Query partition status with a separate bit for each partition. This fixes
  cases where the third partition appeared disarmed after a restart.
- Refresh enabled partitions after connection and discover their sensors on
  the first valid status. Give startup and follow-up zone requests distinct sequences.
- Keep installer responses within their own read session. Prioritize the
  selected sidebar tab and show which sections failed to load.

### Testing and scope

The release candidate loaded promptly after a Home Assistant restart on one
HS2064 with a TL280 running 5.63. Other hardware combinations still need
independent testing. The local suite passed 1,082 tests with three skips.
GitHub Actions passed protocol tests on Python 3.12 and 3.13, the Home Assistant
suite, Ruff, Hassfest and HACS validation.

### Upgrading

Back up your current installation and follow the [installation guide](docs/installation.md).
This fork retains the `dsc_neo_itv2` domain. Keep a single installed copy.
After restarting, compare each partition with the keypad and check zone availability.

### Credits

Built on work by LawPaul, lnikon84 and earlier contributors. Thanks to pcanto
for extension handling and tests, Gusarg77 for investigating firmware 5.63
and contributing corrections, and parsifal71 for merging and testing the files
shared in [issue #2](https://github.com/LawPaul/HA_DSC_Neo_ITv2/issues/2).
