# DSC PowerSeries Neo (ITv2) for Home Assistant

[![CI][ci-badge]][ci]
[![Validate][validate-badge]][validate]
[![hacs][hacs-badge]][hacs]
[![License: GPL v3][license-badge]][license]

Monitor DSC PowerSeries Neo zones and partitions locally in Home Assistant
through a TL280-family communicator. The panel connects directly to Home Assistant.

**1.2.0 · [Changelog](CHANGELOG.md) · [Installation](docs/installation.md) · [Report an issue](https://github.com/BoomWizardry/HA_DSC_Neo_ITv2/issues)**

## What's new in 1.2.0

- Assign each zone to its room and manage each partition as a separate device.
- Discover the installation with a one-time installer code. Home Assistant
  keeps the configuration across restarts.
- Track wireless tamper and low battery separately. Follow live chime,
  bypass, arming and entry-delay changes.
- Use the [optional bypass card](docs/entities.md#optional-zone-bypass-card)
  to enter a user PIN for one change.

**Upgrading from 1.1.3?** Update in place and restart. Keep your existing
entry. Check device triggers and areas after entities move to child devices.
See the [upgrade notes](CHANGELOG.md) for wireless discovery and trouble states.

## Hardware testing and limitations

On one HS2064 with a TL280 running firmware 5.63 (Type 2), a clean installation
discovered 15 enabled zones and four partitions. After a restart without
a stored installer code, all 15 zones and four partitions reported again.
The cache checksum remained unchanged. Connection times vary by installation.

The firmware adjustment is specific to 5.63 Type 2. Other firmware versions
retain the previous response behavior and have synthetic regression coverage.

If you see a different result, include your panel model, communicator model,
firmware and Home Assistant version in the issue. Omit access codes, keys
and device identifiers.

## Credits and inherited release history

This fork builds on [lnikon84's v1.1.0](https://github.com/lnikon84/HA_DSC_Neo_ITv2/tree/v1.1.0)
and [LawPaul's original integration](https://github.com/LawPaul/HA_DSC_Neo_ITv2).
Thanks to smarjancic for earlier fixes, pcanto for firmware extension handling
and tests, Gusarg77 for the 5.63 investigation and corrections, and parsifal71
for merging and testing the shared files.

The following notes describe earlier releases in the parent projects.

> - **1.1.0** **PIN use** option under Configure: which actions the stored user PIN does without a code: *Arm and disarm* (default), *Disarm only* (nothing arms by accident), *Arm only*, *Neither*. New actions `arm_with_stored_pin` / `disarm_with_stored_pin` for automations that confirm the request themselves (e.g. a Face ID confirmed phone notification). **Stay arming** option: "Arm home" can arm Stay without the entry delay (the entry door alarms at once), like the keypad's `[*][9]`. Arming never sends an empty code. The panel link is now closed cleanly when HA stops. **DSC Panel** sidebar page (admin only, **read-only**, optional: a checkbox at setup and under Configure): shows the panel's installer settings like the keypad's menus, read with the installer code (never stored). Every installer section from a settings catalog (zones with wireless settings, partitions, system, PGM outputs and schedules, holidays, keypads, wireless system, communicator, reporting, receivers, labels, daylight saving); **Users** and **auto-arm / late-to-open times** with the master code; a **Codes** tab that shows the never-read code sections on demand after both codes; a **Status** tab (panel clock, partitions, troubles, door chime, alarm memory). Each menu is read when it is opened, with a strip showing what has been read. **Snapshots**: every setting to a JSON file in HA's config folder (part of HA backups), downloadable, comparable, optionally **secure** (codes encrypted with a key from the installer and master codes). Factory-reset and lockout sections are never read; nothing is ever written to the panel (saving comes in a later phase).
> - **1.0.6** Fixes from the first install on an HS2064 + TL280 V05.03: codes can be removed under Configure (an emptied field used to come back); Type 1 panels get a Type 1 form; open/bypassed zone counts no longer lag one event; no "armed" flash before "arming"; zone labels without LCD padding; device name without the Integration ID (it moved to the serial number); interior zones default to motion; command outputs stay filtered after removing the installer code; debug log line per panel message; setup text and docs for firmware 5.0x (no Type 2), group 2 sections and the dial-in order.
> - **1.0.5** Upstream PR [#5](https://github.com/LawPaul/HA_DSC_Neo_ITv2/pull/5) (pcanto): disarm clears entry/exit delays ([#1](https://github.com/LawPaul/HA_DSC_Neo_ITv2/issues/1)), command outputs send the activation byte ([#6](https://github.com/LawPaul/HA_DSC_Neo_ITv2/issues/6)), partition discovery from `[200]`, OpenSession trailing bytes kept in the handshake echo (part of [#2](https://github.com/LawPaul/HA_DSC_Neo_ITv2/issues/2)). Zone bypass now combines 1.0.1 with upstream PR [#10](https://github.com/LawPaul/HA_DSC_Neo_ITv2/pull/10) (greattypo): sessions serialized by a lock, the user menu is always exited if entered, an empty code is tried when no PIN is stored. Test for a disarm after a latched alarm.
> - **1.0.4** Same code as 1.0.3; manifest documentation and issue tracker updated for lnikon84's fork.
> - **1.0.3** Stale zone bypass cleared: the panel clears zone bypasses on disarm without a per-zone update, so a zone bypassed while armed stayed "bypassed" in HA until the next reconnect. Zone status is now re-read from the panel a few seconds after a disarm, a partition bypass change and a bypass write.
> - **1.0.2** Burglary alarms are reported (upstream [#9](https://github.com/LawPaul/HA_DSC_Neo_ITv2/issues/9)): this panel never sets the partition's in-alarm bit, only Alarm in memory. A fresh off -> on of Alarm in memory while connected now sets the partition to `triggered` (Alarm / Burglary alarm sensors on, `partition_alarm` event) until disarm; the first value after startup is treated as a restore. `ModuleStatus_Zone_Alarm_Status` (0x0840) payloads are logged as warnings to verify their format; the `[count][zones]` reading from #9 is applied to zone alarm flags only when the body has exactly that shape.
> - **1.0.1** Zone bypass works: the bypass write is sent inside User Bypass Programming with the stored user PIN (upstream [#7](https://github.com/LawPaul/HA_DSC_Neo_ITv2/issues/7) / [#10](https://github.com/LawPaul/HA_DSC_Neo_ITv2/pull/10)). Panel rejections (non-zero `CommandResponse`) are logged as warnings.

### Earlier hardware testing by lnikon84

<details>
<summary>Single-partition HS2064 E with TL280 firmware 5.03 on version 1.1.0</summary>

| Part | Model | Firmware / version |
|---|---|---|
| Alarm panel | DSC PowerSeries Neo **HS2064 E** (board UA621 rev 03) | **V01.31.01.01** |
| Keypad | **HS2LCDRF** (LCD with built-in PowerG radio; enrols as HSM2HOST) | **V01.30.01.04** |
| IP communicator | **TL280** (Ethernet only, board UA685 rev 01) | **V05.03.04.04** (HA sensor shows `5.03`) |
| Sensors | 5 × wireless PowerG **PG4914** PIRs (pet immune); 3 door contacts | n/a |
| Home Assistant | Home Assistant OS in a KVM VM | **2026.12.2** |
| Tests | `pytest` in Docker, `python:3.13` | see `requirements-test.txt` |

Setup on that system: **one partition**, 8 zones, TL280 **integration group 2** (group 1 is used
by the vendor app), **Type 1 encryption** (8-digit access code). TL280 V05.03 has **no Type 2**
(`[851][700]`/`[701]` do not exist; they were added in V5.5).

**Verified on the real panel** (2026-12-11/12): connection with Type 1; zone and partition
status; arm Away from the keypad seen in HA; arm refused in HA without a code (PIN use
*Disarm only*); disarm from HA with the stored PIN; clean shutdown when HA stops (B13);
DSC Panel page read-only reads (zone types `[001]` and attributes `[002]`, wireless `[804]`,
keypad function keys `[861]`, partition times `[005][001]`, TL280 `[851]`; zone 6 attributes,
times and function keys confirmed at the keypad); every DSC Panel menu read on the panel
(installer sections, Users, Codes, auto-arm / late-to-open, Status), normal and secure
snapshots saved, opened and deleted, the page on/off option.

**Built and unit-tested, not yet verified on the panel:** Stay without entry delay (panel mode 7),
`arm_with_stored_pin`, zone bypass with 1.1.0.

**Never tested here:** Type 2 encryption; TL280 V5.5 or later (⚠️ V5.63 is reported to change
the integration protocol and break unpatched integrations); TL2803G, 3G2080, TL280LE; other
panels (HS2016, HS2032, HS2128); more than one partition; fire, CO or other 24-hour zones; other
keypads (HS2ICN, HS2LED, HS2TCHP).

</details>

Home Assistant acts as the integration receiver: it listens on TCP, the panel's
TL280/TL2803G/3G2080 communicator dials in, and zone, partition, alarm and
trouble changes arrive as encrypted push events.

```
DSC HS2xxx panel                     Home Assistant
  \- TL280 communicator  --TCP-->    dsc_neo_itv2 listener :3072
     (ITv2, AES-128)                   |- alarm_control_panel.<partition>
                                       |- binary_sensor.<zone>  (push)
                                       |- switch.<zone>_bypass
                                       |- sensor.<partition>_open_zones
                                       \- Repairs issues for AC loss, battery, comms
```

## Features

The panel initiates the connection and pushes state changes. The coordinator
also requests initial state, checks partitions periodically and recovers
missing reports. It supports both Type 1 and Type 2 sessions.

Setup needs little input. The config flow waits for the panel to dial in and
reads the Integration ID and encryption type from the handshake itself. Supply
the installer code as well and it reads zone definitions, partition
assignments, zone attributes and PGM types from the panel, so entities are
created with the correct device classes and disabled zones are skipped.

Entities cover alarm panels, zone binary sensors, bypass switches,
command-output buttons, per-partition status sensors and trouble sensors. AC
loss, low battery, service required and communications failures raise Repairs
issues, and there is a redacted diagnostics download for bug reports. Codes and
the listen address can be changed later through the reauth and reconfigure
flows without removing the integration. See
[known limitations](docs/known-limitations.md) for what is not implemented, in
particular the virtual keypad, access-code management and event-log retrieval.

## Supported hardware

| Component | Status |
|---|---|
| HS2016 / HS2032 / HS2064 / HS2128 panels | Supported |
| TL280(R)(E), TL2803G, 3G2080, LE2080 communicators | Supported (ITv2) |
| PowerSeries **Neo** only | The older PowerSeries (PC1616/1832/1864) speaks IT-100/serial, not supported |
| Up to 128 zones, 8 partitions | Supported |

> The integration has been developed and live-tested against an HS2032 with a
> TL280 communicator. Other Neo panels use the same ITv2 protocol and are
> expected to work. Reports welcome.

## Requirements

- Home Assistant 2024.11 or newer
- A DSC PowerSeries Neo panel with a TL280-family communicator on your LAN
- Installer access to the panel keypad (to enable the integration session and
  read the Integration ID)
- A static IP / reserved DHCP lease for the Home Assistant host
- `pycryptodome` (installed automatically by HA)

## Quick start

### 1. Install

Under HACS, add this repository as a custom repository (category
"Integration"), install it, then restart Home Assistant.

To install by hand, copy `custom_components/dsc_neo_itv2/` into your HA
`config/custom_components/` directory and restart.

### 2. Connect and discover

1. Under **Settings > Devices & services**, add **DSC PowerSeries Neo (ITv2)**.
   Choose the listening address and port. The default TCP port is 3072.
2. If the communicator needs programming, select **Show keypad instructions
   before listening**. Finish programming, start the listener, then leave
   installer mode. Already configured communicators can reconnect on their own.
3. Enter the access credential for the detected encryption type. Leave
   **Stored user PIN** blank to enter a PIN when arming or disarming.
4. For full discovery, enter the installer code. Leave **Remember installer
   code** unchecked to use it once. Without configuration data, unused slots
   may appear and automatic partition assignment is unavailable.
5. Keep the wizard open during discovery. Assign the resulting devices to
   areas when Home Assistant shows **Name and assign**.

See [installation](docs/installation.md) for keypad sections, timeouts and
upgrade checks.

## Entities

| Platform | Entity | Per |
|---|---|---|
| `alarm_control_panel` | Partition arm/disarm with away / home / night | partition |
| `binary_sensor` | Zone state based on definition and wireless profile | zone |
| `binary_sensor` | Tamper and low battery | enrolled wireless zone |
| `binary_sensor` | Panel connectivity | panel |
| `binary_sensor` | Trouble (aggregate) + one per trouble group | panel |
| `binary_sensor` | Alarm, fire alarm, burglary alarm, fire pre-alert, alarm in memory, trouble, exit delay, entry delay, ready, chime, programming mode | partition |
| `sensor` | Communicator firmware, connection state, panel time | panel |
| `sensor` | Open-zone count, bypassed-zone count | partition |
| `sensor` | Fire status, burglary status, system status (enums) | partition |
| `switch` | Optional zone bypass | zone |
| `button` | Command outputs, filtered and labelled from PGM programming when available | partition |
| `button` | Reload panel config | panel |

Full reference: [docs/entities.md](docs/entities.md).

## Services

| Service | What it does |
|---|---|
| `dsc_neo_itv2.bypass_zone` | Bypass / unbypass a single zone |
| `dsc_neo_itv2.quick_exit` | Trigger Quick Exit on a partition |
| `dsc_neo_itv2.activate_fap` | Fire / Auxiliary / Panic keypad alarm |
| `dsc_neo_itv2.command_output` | Fire PGM command output 1-4 (`[*][7][N]`) |
| `dsc_neo_itv2.sensor_reset` | Reset latched smoke / glass-break sensors (`[*][7][2]`) |
| `dsc_neo_itv2.set_date_time` | Write the panel clock |
| `dsc_neo_itv2.reload_panel_config` | Re-read installer programming from the panel |
| `dsc_neo_itv2.arm_with_stored_pin` | Arm with the stored user PIN, whatever PIN use says (for automations) |
| `dsc_neo_itv2.disarm_with_stored_pin` | Disarm with the stored user PIN, whatever PIN use says (for automations) |

Full reference with examples: [docs/services.md](docs/services.md).

## Documentation

| Doc | Contents |
|---|---|
| [Installation](docs/installation.md) | Panel programming sections, HACS + manual install, first run |
| [Configuration](docs/configuration.md) | Every config-flow field, options, reauth, reconfigure |
| [Entities](docs/entities.md) | Complete entity reference with unique-id patterns and attributes |
| [Services](docs/services.md) | Service schemas and automation examples |
| [Architecture](docs/architecture.md) | How the integration is wired: server -> codec -> coordinator -> entities |
| [Protocol](docs/protocol.md) | The ITv2 wire format: TLink framing, CRC, AES handshake, message layer |
| [Troubleshooting](docs/troubleshooting.md) | Symptom -> cause -> fix table, debug logging, diagnostics |
| [Known limitations](docs/known-limitations.md) | What this integration deliberately does not do |
| [Development](docs/development.md) | Local setup, running the test suite, contributing |

## Security notes

This integration handles alarm-system credentials. Please read
[docs/troubleshooting.md#security](docs/troubleshooting.md#security) before
filing issues.

- Home Assistant stores the communicator credential and integration ID in
  the config entry. A supplied user PIN is stored. New installations retain
  the installer code only when requested. Protect backups and keep raw
  protocol and WebSocket debug logging off when entering credentials.

- The integration binds a listening TCP socket. Bind to a specific interface
  rather than `0.0.0.0` if your HA host is multi-homed, and do not expose port
  3072 to the internet.
- A stored user PIN removes the code prompt in the UI for the actions **PIN use**
  allows: *Arm and disarm* (default, no code in HA), *Disarm only*, *Arm only* or
  *Neither* (the PIN then only serves bypass, outputs and the services). Leave the
  PIN blank if you want Home Assistant to require the code on every action (bypass
  and outputs then need a panel that allows them without a code). Anyone who can
  call actions can use `arm_with_stored_pin` and `disarm_with_stored_pin`. Consider a separate panel user code for HA so the
  panel's event log tells HA's actions apart and you can delete that code alone.
- Never paste unredacted diagnostics, packet captures, or your Integration ID
  or access keys into a public issue.

## Attribution and licence

Licensed under GPL-3.0-or-later. See [LICENSE](LICENSE).

The `dsc_itv2/` protocol layer was written in Python for this project. It draws
on Brian Humlicek's [NeoHub](https://github.com/BrianHumlicek/NeoHub) and
[DSC-TLink](https://github.com/BrianHumlicek/DSC-TLink), both GPL-3.0, and on
analysis of the ITv2 protocol as implemented by DSC's own tooling, undertaken
solely to make the panel interoperate with Home Assistant. Parts of the framing
and handshake logic derive from GPL-3.0 sources, so this repository is GPL-3.0.

No DSC or Johnson Controls source code, binaries or keys are included or
redistributed here. What this layer encodes is the wire format itself: command
numbers, field layouts and framing rules. Individual modules cite where each
detail came from.

DSC, PowerSeries and Neo are trademarks of Johnson Controls / Tyco. This project
is not affiliated with, endorsed by, or supported by them. See
[docs/brand-images.md](docs/brand-images.md)
for the brand-asset trademark notice.

## Disclaimer

This software talks to a life-safety device. It is provided without warranty
of any kind. Do not rely on it as your only means of monitoring or controlling
your alarm system, and do not use it to replace a professionally monitored
central station connection.

[ci]: https://github.com/BoomWizardry/HA_DSC_Neo_ITv2/actions/workflows/ci.yaml
[ci-badge]: https://github.com/BoomWizardry/HA_DSC_Neo_ITv2/actions/workflows/ci.yaml/badge.svg
[validate]: https://github.com/BoomWizardry/HA_DSC_Neo_ITv2/actions/workflows/validate.yaml
[validate-badge]: https://github.com/BoomWizardry/HA_DSC_Neo_ITv2/actions/workflows/validate.yaml/badge.svg
[hacs]: https://github.com/hacs/integration
[hacs-badge]: https://img.shields.io/badge/HACS-Custom-41BDF5.svg
[license]: LICENSE
[license-badge]: https://img.shields.io/badge/License-GPLv3-blue.svg
