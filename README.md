# DSC PowerSeries Neo (ITv2) for Home Assistant

[![CI][ci-badge]][ci]
[![Validate][validate-badge]][validate]
[![hacs][hacs-badge]][hacs]
[![License: GPL v3][license-badge]][license]

Monitor DSC PowerSeries Neo zones and partitions locally in Home Assistant
through a TL280-family communicator. The communicator initiates the TCP connection to Home Assistant and pushes status changes.

**[Releases](https://github.com/BoomWizardry/HA_DSC_Neo_ITv2/releases) · [Changelog](CHANGELOG.md) · [Installation](docs/installation.md) · [Report an issue](https://github.com/BoomWizardry/HA_DSC_Neo_ITv2/issues)**

The integration creates a device for each enabled partition and exposed zone.
You can monitor sensors, arm or disarm partitions and use programmed command
outputs. Zone bypass is optional. See the [entity reference](docs/entities.md)
and [available actions](docs/services.md).

## Requirements

- Home Assistant 2024.11 or newer
- A DSC PowerSeries Neo panel with a TL280-family communicator on your LAN
- Installer access for communicator programming and optional full discovery
- A static IP / reserved DHCP lease for the Home Assistant host
- `pycryptodome` (installed automatically by HA)

## Quick start

### 1. Install

In HACS, add `https://github.com/BoomWizardry/HA_DSC_Neo_ITv2` as a custom
repository in the **Integration** category. Install it and restart Home Assistant.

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

**Upgrading an existing installation?** Keep the integration entry. Review
[update instructions](docs/installation.md#updating) and the
[1.2.0 upgrade notes](CHANGELOG.md#upgrading-from-113) before changing devices
or automations.

## Documentation

| Doc | Contents |
|---|---|
| [Installation](docs/installation.md) | Panel programming sections, HACS + manual install, first run |
| [Configuration](docs/configuration.md) | Every config-flow field, options, reauth, reconfigure |
| [Entities](docs/entities.md) | Complete entity reference with unique-id patterns and attributes |
| [Services](docs/services.md) | Service schemas and automation examples |
| [Architecture](docs/architecture.md) | How the server, codec, coordinator and entities interact |
| [Protocol](docs/protocol.md) | ITv2 framing, handshake and messages |
| [Troubleshooting](docs/troubleshooting.md) | Diagnosis, debug logging and diagnostics |
| [Known limitations](docs/known-limitations.md) | What this integration deliberately does not do |
| [Development](docs/development.md) | Local setup, running the test suite, contributing |

The [optional bypass card](docs/entities.md#optional-zone-bypass-card) lets you
enter a PIN for one change.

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

Earlier testing covered an HS2032 with a TL280 and a separate
[HS2064 E with TL280 firmware 5.03 using Type 1](docs/history.md#earlier-hardware-testing-by-lnikon84).

## Supported hardware

| Component | Status |
|---|---|
| HS2016 / HS2032 / HS2064 / HS2128 panels | Supported |
| TL280(R)(E), TL2803G, 3G2080, LE2080 communicators | Supported (ITv2) |
| PowerSeries **Neo** only | The older PowerSeries (PC1616/1832/1864) speaks IT-100/serial, not supported |
| Up to 128 zones, 8 partitions | Supported |

## Security notes

Read the [security guidance](docs/troubleshooting.md#security) before filing issues.

- Home Assistant stores the communicator credential and integration ID in
  the config entry. A supplied user PIN is stored. New installations retain
  the installer code only when requested. Protect backups and keep raw
  protocol and WebSocket debug logging off when entering credentials.
- Keep port 3072 off the public internet. If the host has multiple network
  interfaces, bind the listener to the interface facing the panel.
- **PIN use** controls when the alarm entity prompts for a code. Anyone who
  can call `arm_with_stored_pin` or `disarm_with_stored_pin` can use a saved PIN
  regardless of that setting. Consider a separate panel user code for Home
  Assistant so you can identify its actions and revoke it independently.
- Never paste unredacted diagnostics, packet captures, or your Integration ID
  or access keys into a public issue.

## Attribution and licence

This fork builds on [lnikon84's v1.1.0](https://github.com/lnikon84/HA_DSC_Neo_ITv2/tree/v1.1.0)
and [LawPaul's original integration](https://github.com/LawPaul/HA_DSC_Neo_ITv2).
Thanks to smarjancic for earlier fixes, pcanto for firmware extension handling
and tests, Gusarg77 for the 5.63 investigation and corrections, and parsifal71
for merging and testing the shared files.

See [earlier releases and hardware tests](docs/history.md) for inherited changes.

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
