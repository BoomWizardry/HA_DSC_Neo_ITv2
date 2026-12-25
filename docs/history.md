# Earlier releases and hardware tests

These notes cover the parent projects through 1.1.0. For this fork, see the
[changelog](../CHANGELOG.md) and [current hardware notes](../README.md#hardware-testing-and-limitations).

## Inherited changes

- **1.1.0** added PIN use and stay arming options, stored-PIN actions and
  the optional read-only DSC Panel page with snapshots.
- **1.0.6** improved Type 1 setup, clearing saved codes, zone labels and
  counts, and command output filtering after clearing the installer code.
- **1.0.5** incorporated [pcanto’s changes](https://github.com/LawPaul/HA_DSC_Neo_ITv2/pull/5)
  for [disarm delays](https://github.com/LawPaul/HA_DSC_Neo_ITv2/issues/1),
  [command outputs](https://github.com/LawPaul/HA_DSC_Neo_ITv2/issues/6),
  partition discovery and [handshake extensions](https://github.com/LawPaul/HA_DSC_Neo_ITv2/issues/2).
  [greattypo’s changes](https://github.com/LawPaul/HA_DSC_Neo_ITv2/pull/10)
  improved bypass session handling.
- **1.0.4** updated the parent fork’s documentation and issue links.
- **1.0.3** refreshed zone status after disarming to clear stale bypasses.
- **1.0.2** added [burglary alarm handling](https://github.com/LawPaul/HA_DSC_Neo_ITv2/issues/9).
- **1.0.1** added [zone bypass](https://github.com/LawPaul/HA_DSC_Neo_ITv2/issues/7)
  through the authenticated user menu.

## Earlier hardware testing by lnikon84

This was a single-partition Type 1 test on 1.1.0. It did not cover Type 2,
other panel models, multiple partitions or fire, CO and other 24-hour zones.

| Part | Model | Firmware / version |
|---|---|---|
| Alarm panel | DSC PowerSeries Neo **HS2064 E** (board UA621 rev 03) | **V01.31.01.01** |
| Keypad | **HS2LCDRF** (LCD with built-in PowerG radio; enrols as HSM2HOST) | **V01.30.01.04** |
| IP communicator | **TL280** (Ethernet only, board UA685 rev 01) | **V05.03.04.04** (HA sensor shows `5.03`) |
| Sensors | 5 × wireless PowerG **PG4914** PIRs (pet immune); 3 door contacts | n/a |
| Home Assistant | Home Assistant OS in a KVM VM | **2026.12.2** |
| Tests | `pytest` in Docker, `python:3.13` | see `requirements-test.txt` |

The communicator used integration group 2. Group 1 was in use by the vendor
app. Firmware 5.03 on this installation used an eight-digit Type 1 access code.

On 11–12 December 2026, lnikon84 verified the following on this installation.

- Type 1 connection, zone and partition status and clean shutdown.
- Keypad Away arming reflected in Home Assistant, rejection of arming without
  a code under **Disarm only**, and disarming with the stored PIN.
- Read-only panel menus, including installer settings, users, codes,
  schedules and status. Selected zone attributes, partition times and
  function keys were compared with the keypad.
- Saving, opening and deleting standard and secure snapshots, and toggling
  the sidebar page.

Stay without entry delay, `arm_with_stored_pin` and zone bypass on 1.1.0 had
automated coverage only on this build.

The [parent backlog](backlog.md) and [panel maintenance design](e7-panel-maintenance.md)
preserve the original investigation notes.
