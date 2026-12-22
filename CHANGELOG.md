# Changelog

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
