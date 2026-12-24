# Installation

## 1. Prerequisites

- A DSC PowerSeries **Neo** panel (HS2016 / HS2032 / HS2064 / HS2128).
- A TL280-family communicator (TL280, TL280R, TL280RE, TL2803G, 3G2080, LE2080)
  wired to the panel's Corbus and connected to your LAN.
- Home Assistant 2024.11+ reachable from the communicator on the same network.
- Installer access for keypad programming and optional full discovery.
- A **static IP address or DHCP reservation** for the Home Assistant host. The
  panel dials out to a fixed IP; if HA's address changes, the panel can no
  longer connect.

## 2. Install the integration

This fork uses the same `dsc_neo_itv2` domain as its parent projects. Back up
your installation before switching forks. Only one copy can be active at a time.

### HACS

Check [releases](https://github.com/BoomWizardry/HA_DSC_Neo_ITv2/releases)
for the version you want. If HACS does not offer that version, wait for
publication or use the manual instructions below.

1. HACS > **Integrations** > overflow menu > **Custom repositories**.
2. Repository: `https://github.com/BoomWizardry/HA_DSC_Neo_ITv2`, Category:
   **Integration**. Add.
3. Find **DSC PowerSeries Neo (ITv2)** in the list, click **Download**.
4. Restart Home Assistant.

### Manual

Download the source archive for the intended tag or branch. Extract it and
copy only `custom_components/dsc_neo_itv2/` into your Home Assistant
`config/custom_components/` directory. Check that the manifest is at
`config/custom_components/dsc_neo_itv2/manifest.json`.

Restart Home Assistant.

## 3. Program the panel

Everything below happens at a keypad in **installer programming**: press
`[*][8]` then enter the installer code. Navigate to a section by typing its
number. Start the Home Assistant listener before leaving installer mode.
Press `#` until the keypad returns to its normal display.

> Write down the values you enter: you need the Integration ID and access key
> in step 4.

### Pick an integration group

The panel supports four independent integration groups, so a monitoring service
such as Alarm.com or NEO Go can occupy one while you use another. **Check which
groups are free before you write anything.** Read each group's server-IP section
below; a non-zero address means that group is in use, and overwriting it will
break that service.

| Setting | Group 1 | Group 2 | Group 3 | Group 4 |
|---|---|---|---|---|
| Type 1 access code | `423` | `450` | `477` | `504` |
| Integration options | `425` | `452` | `479` | `506` |
| Polling / notification options | `426` | `453` | `480` | `507` |
| Integration server IP | `428` | `455` | `482` | `509` |
| Integration server port | `429` | `456` | `483` | `510` |
| Type 2 access key (firmware 5.5+ only) | `700` | `701` | `702` | `703` |

Group subsections are offset by 27. The steps below use group 1; substitute
from the table if you are using another group.

### Section [851]: integration programming

| Section | Meaning | Value |
|---|---|---|
| `[851][422]` | **Integration identification number** | Read-only, 12 digits, shared by all four groups. Scroll right to reveal the last 6. Record it |
| `[851][425]` | Integration 1 options | Firmware 5.5+ with Type 2: set options 3, 4 and 5 (`--345---`). **Firmware 5.0x:** option 4 is reserved, set 3 and 5 (`--3-5---`) and use Type 1 |
| `[851][426]` | Integration 1 polling / notification options | Set bit 3 only. The display should read `--3-----` |
| `[851][428]` | Integration 1 server IP | **The Home Assistant host IP**, entered 3 digits per octet (`192` `168` `001` `100`) |
| `[851][429]` | Integration 1 server port | **In hexadecimal.** `0C00` is 3072, the default |
| `[851][423]` | Integration access code (Type 1) | 8 digits, default `12345678`; the display shows 4 at a time. Needed for Type 1. Use digits only: the config flow accepts digits only |
| `[851][700]` | Integration access key (Type 2) | 32 hex digits, default `12345678123456781234567812345678`. Entered 8 characters at a time. **Only on firmware 5.5+**: on 5.0x the keypad beeps and refuses `[700]`/`[701]` |

> The port in `[851][429]` is hexadecimal, not decimal. If you change Home
> Assistant's listen port from 3072, convert it: 3072 is `0C00`, 3073 is `0C01`.

> These section numbers are for communicator firmware v5.0 and later. Boards
> running v4.1 or earlier use different subsections and a different procedure.
> Check your TL280 revision against its installation manual first.
>
> **Firmware 5.0x has no Type 2 encryption.** The v5.0 manual has no
> `[700]`-`[703]` and lists `[425]` option 4 as reserved; both arrive with v5.5.
> Verified on a TL280 V05.03: use Type 1 (Integration ID + 8-digit access code).

### Encryption type

- **Type 2** (recommended where available, firmware 5.5+) uses the
  32-hex-character key from `[851][700]` alone.
- **Type 1** (firmware 5.0x, or option 4 off) uses the Integration ID from
  `[851][422]` combined with the 8-digit access code from `[851][423]`. The
  Integration ID travels in clear in the handshake, so the 8-digit code is the
  only secret: pick a random one.

The panel announces which one it uses during the handshake, so you do not have
to tell the integration. The codes form then asks for the matching key only.

### Change the defaults

The factory defaults (`12345678...` / `5555`) are public knowledge. Change the
key you use (Type 2 in `[851][700]`, or the Type 1 code in `[851][423]`) and the
installer code before putting this into production.

## 4. Add the integration in Home Assistant

**Settings > Devices & Services > Add Integration > "DSC PowerSeries Neo (ITv2)"**

### Step 1: Listen address

| Field | Default | Notes |
|---|---|---|
| Host | `0.0.0.0` | Interface to bind. Use a specific IP on multi-homed hosts. |
| Port | `3072` | Must match `[851][429]`, which is written in hex (`0C00`). |

The flow performs a pre-flight `bind()` and reports `port_in_use`,
`host_unavailable`, `bind_denied` or `bind_failed` immediately rather than
failing silently later.

### Step 2 — Prepare the keypad and start listening

If the communicator is already configured, submit the listener settings
and wait for automatic detection. Otherwise, select **Show keypad instructions
before listening**. The preparation page shows the chosen port in hexadecimal.
Program a destination reachable from the communicator. A bind address of
`0.0.0.0` means all local interfaces and cannot serve as the destination.

Press **Submit** on the preparation page before leaving installer mode.
The listener waits up to four minutes. If it times out, check the destination
and port, then retry with the same settings or reopen the instructions.

### Step 3 — Confirm credentials

The first connection identifies the panel and encryption type. The wizard
closes this temporary connection and asks for the matching access credential.

| Field | When to enter it |
|---|---|
| Type 1 access code | Type 1 only, eight digits |
| Type 2 access key | Type 2 only, 32 hexadecimal characters |
| Stored user PIN | Optional. Leave blank for manual arm and disarm prompts. |
| Installer code | Optional. Enables configuration and wireless discovery. |
| Remember installer code | Select only to retain the code for future configuration reads. |

### Step 4 — Wait for discovery

Allow up to six minutes for the communicator to reconnect, authenticate
and report its configuration. The integration reuses this live connection.
If you provided an installer code and the configuration read fails, check
the [diagnostic guidance](troubleshooting.md) before retrying.

At **Name and assign**, choose areas or select **Skip and finish** to assign
them later. A shared zone has one device even if it belongs to several partitions.

## 5. Verify

1. `binary_sensor.<panel>_panel_connection` should be **Connected**.
2. `sensor.<panel>_communicator_firmware` should show a version string.
3. Open a door: the matching zone binary sensor should flip within a second.

If not, see [Troubleshooting](troubleshooting.md).

## Updating

HACS: update from the HACS UI, then restart Home Assistant.

Manual: replace `custom_components/dsc_neo_itv2/` with the new version and
restart.

Config entries survive updates. If a release changes the config-entry schema, a
migration runs automatically on startup.

### Upgrading to 1.2.0

Keep the existing entry. Check areas and device-based automations after the
device split. Existing registry preferences and cached settings are reused.
To populate missing wireless profiles, supply an installer code under
**Configure** and press **Reload panel config** once. After a successful
read, clear the stored code under **Configure** if desired.

### Checking zone assignments after an upgrade

Older caches contain lists of zone numbers without a record of how the
panel bytes were decoded. An unmarked list can be correct, including on
v1.1.1. Upgrading keeps that list unchanged. If it matches your panel,
no action is needed.

If membership differs from the panel, use **Reload panel config** when
installer programming is appropriate. This requires a configured installer
code. Without one, the existing map remains available. A complete read
sets `assignment_encoding` to `lsb-first-v1` in integration diagnostics.
This identifies the decoding method, not the age of the configuration.

A missing zone definition, partition enable bitmap or required assignment
byte prevents replacement of the map. Check the log for missing sections.
Labels can still update independently. On a first installation without a
complete map, check partition membership before relying on zone counts.

## Removal

1. **Settings > Devices & Services > DSC PowerSeries Neo (ITv2) > overflow menu > Delete.**
   This unloads the listener, removes all entities and devices, and clears the
   cached panel config from `.storage/`.
2. Remove the integration from HACS (or delete
   `config/custom_components/dsc_neo_itv2/`).
3. Restart Home Assistant.
4. At the keypad, clear the integration server IP in `[851][428]` so the panel
   stops dialling a host that no longer answers.
