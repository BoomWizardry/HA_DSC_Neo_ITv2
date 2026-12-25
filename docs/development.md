# Development

## Layout

```
HA_DSC_Neo_ITv2/
├── custom_components/dsc_neo_itv2/
│   ├── __init__.py            setup/unload + service registration
│   ├── coordinator.py         panel state + ITv2Server lifecycle
│   ├── config_flow.py         user -> wait -> confirm, options, reauth, reconfigure
│   ├── entity.py              shared entity base
│   ├── alarm_control_panel.py binary_sensor.py sensor.py switch.py button.py
│   ├── storage.py             cached panel config
│   ├── repairs.py             trouble + auth Repairs issues
│   ├── diagnostics.py         redacted diagnostics
│   ├── zone_definitions.py    zone-definition byte -> device class / category
│   ├── zone_attributes.py     section [002] / [307] bit decoders
│   ├── wireless_profiles.py   wireless capabilities and device classes
│   ├── const.py  manifest.json  services.yaml  strings.json  icons.json
│   ├── translations/          strings.json mirrors
│   ├── brand/                 local brand images
│   └── dsc_itv2/              pure-Python protocol library (no HA imports)
│       ├── crc.py  tlink_framing.py  itv2_framing.py  packet.py
│       ├── encryption.py  serdes.py  commands.py  messages.py  enums.py
│       └── session.py  server.py
├── docs/
├── tests/
│   ├── protocol/              no Home Assistant needed
│   └── components/            needs pytest-homeassistant-custom-component
├── hacs.json  pytest.ini  ruff.toml
├── requirements-protocol.txt  requirements-test.txt
└── .github/workflows/
```

**Rule: nothing under `dsc_itv2/` may import `homeassistant`.** That boundary is
what makes the protocol layer testable without an HA installation,
and what would let it be split out to PyPI later. The same rule applies to
`zone_definitions.py`, `zone_attributes.py` and `wireless_profiles.py`, which are pure
lookup tables. `tests/protocol/test_layering.py` enforces all of it.

The protocol CI job installs no Home Assistant at all and runs
`tests/protocol` plus `tests/test_metadata.py`, so neither of those may import
`homeassistant` either.

## Setup

```bash
git clone https://github.com/BoomWizardry/HA_DSC_Neo_ITv2.git
cd HA_DSC_Neo_ITv2
```

Choose one environment. Run the commands from the repository root in a fresh
shell. The full suite includes the protocol tests.

### Full suite (Python 3.13)

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-test.txt
python -c "import homeassistant, pytest_homeassistant_custom_component"
python -m pytest -q
```

The pinned test harness installs Home Assistant 2026.2.3. The minimum HA version
in `hacs.json` is a separate runtime compatibility setting. Without the harness,
pytest can omit the entire component directory. Check component collection with
`python -m pytest --collect-only -q tests/components` before relying on a full run.

### Protocol and metadata only (Python 3.12 or 3.13)

```bash
python3.13 -m venv .venv-protocol
source .venv-protocol/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-protocol.txt
python -m pytest tests/protocol tests/test_metadata.py -q
```

Use `python3.12` in the first command for the other CI version. This environment
includes `pytest-cov` for coverage and `pytest-socket` for the `socket_enabled`
fixture. The server tests use a temporary loopback listener.

## Running focused checks

```bash
python -m pytest -m protocol
python -m pytest -m ha  # full environment only
python -m pytest --cov=custom_components/dsc_neo_itv2 --cov-report=term-missing
```

For release validation, record the commit, `python --version` and
`python -m pip list --format=freeze` for each environment alongside the test
results outside the checkout. The harness pin alone does not freeze all packages.

## Linting and formatting

Install the same Ruff version as CI in the active environment. CI lints
the whole repository.

```bash
python -m pip install ruff==0.17.8
ruff check .
```

CI checks formatting for Python files added by a pull request or a push to
`main`. Edits to existing files and Git-detected renames are excluded.
Manual runs and first pushes check Python files added since `v1.2.0`.
The check never rewrites files.

Use Ruff's formatter on new Python files. The repository's `ruff.toml`
sets a 100-character target and Python 3.12 syntax. For existing files,
keep unrelated formatting out of functional changes. If a file needs a
full formatting pass, submit it in a separate commit.

Pass explicit Python paths to avoid rewriting unrelated files or Markdown
examples. For example, to format and check one file locally, run

```bash
ruff format custom_components/dsc_neo_itv2/bypass_policy.py
ruff format --check custom_components/dsc_neo_itv2/bypass_policy.py
```

## Working on the protocol layer

`SessionCodec` is a synchronous, I/O-free state machine. You test it by feeding
byte strings:

```python
codec = SessionCodec(ConnectionSettings(type2_access_code_hex="00" * 16))
events = codec.feed(wire_bytes_from_panel)
```

Everything below it is pure functions over `bytes`, so round-trip tests are the
natural style:

```python
out = bytearray()
write_compact_int(out, 0x1234)
assert read_compact_int(bytes(out), 0) == (0x1234, len(out))
```

To build realistic panel frames, compose the layers in order:

```python
packet   = build_packet(sender_seq, receiver_seq, Command.Simple_Ack)
framed   = add_framing(packet)          # length + CRC
payload  = cipher.encrypt(framed)       # AES-128-ECB, zero-padded
wire     = pack(integration_id, payload)  # TLink stuffing + delimiters
```

## Working on the Home Assistant layer

Integration tests use `pytest-homeassistant-custom-component`. The shared
fixtures in `tests/components/conftest.py` provide:

| Fixture | Purpose |
|---|---|
| `enable_custom_integrations` | required by the harness (autouse) |
| `mock_config_entry` | a `MockConfigEntry` with plausible credentials |
| `mock_coordinator` | a coordinator double with zones/partitions/trouble populated |

Keep tests offline. Use mocks for panel traffic and loopback for local socket tests.

## Adding a message type

1. Add the command to `Command` in `commands.py` if it isn't there.
2. Add a frozen dataclass in `messages.py` with a class-level `COMMAND`.
3. Write `encode_x(msg) -> bytes` and `decode_x(body) -> X` using `serdes`
   helpers.
4. Register both in `ENCODERS` / `DECODERS`.
5. Add a round-trip test in `tests/protocol/test_messages.py`.

Unknown commands must keep decoding to `DefaultMessage` rather than raising. A
panel firmware we've never seen must not be able to kill the session.

## Adding an entity

1. Add the state to `ZoneState` / `PartitionState` / the coordinator.
2. Update the notification handler that populates it and make sure it fires the
   right `SIGNAL_*`.
3. Add the entity class in the relevant platform module; subclass
   `DscNeoEntity`, set a stable `_attr_unique_id` and list your signals in
   `_signals()`.
4. Add the `translation_key` to both `strings.json` and `translations/en.json`,
   plus an icon in `icons.json` if needed. Both are looked up by
   `translation_key`, so an entity without one gets neither the name nor the
   icon. Setting `_attr_name` also silently defeats the `strings.json` name.
   `tests/test_metadata.py` fails on any unreachable entry.
5. Add a test.

## Conventions

- `from __future__ import annotations` at the top of every module.
- Modern type hints (`str | None`, `dict[int, ZoneState]`).
- Stable unique ids: `{entry_id}_<scope>_<n>[_<kind>]`. Never change an existing
  pattern without a migration.
- `_attr_has_entity_name = True` and a `translation_key` on every entity.
- Never log key material, PINs or the Integration ID.
- Cite the panel manual section (`[851][422]`, `[009][N]`, ...) in comments when
  encoding panel behaviour.

## Maintaining diagnostic recordings

The coordinator uses one opt-in `DiagnosticRecorder` per entry. The current
implementation, `AlarmTrace`, defines the versioned export format and selects
the fields needed for [diagnostic analysis](troubleshooting.md#capture-a-diagnostic-timeline).
The shared recorder handles timing, aliases, limits and disposal.

For a new investigation, define the question and the minimum evidence first.
Use a dedicated projector with an explicit field allowlist. Observe existing
updates after processing, without issuing panel commands. Keep the UI description
and offline reader aligned with the format. Test with synthetic data, including
privacy checks. Once the question is resolved, review temporary fields and
capture calls for removal and keep regression tests for the behaviour.

## Design references

The [panel maintenance design](e7-panel-maintenance.md) and original catalog
notes document assumptions and open questions. Check the current implementation
before using a proposed setting. The notes cover [communications](catalog-notes/comms.md),
[keypads and wireless devices](catalog-notes/keypads-wireless.md),
[partitions](catalog-notes/partitions.md), [outputs](catalog-notes/pgm.md)
and [system settings](catalog-notes/system.md).

## Releasing

1. Bump `version` in `custom_components/dsc_neo_itv2/manifest.json`.
2. Tag `vX.Y.Z` and push the tag.
3. **Publish a GitHub release** for that tag, with the release notes as the
   body. HACS serves published releases, not bare tags, and shows the release
   body as the changelog. A tag on its own is invisible to HACS.

## Contributing

For this fork, [report issues](https://github.com/BoomWizardry/HA_DSC_Neo_ITv2/issues)
and [submit pull requests](https://github.com/BoomWizardry/HA_DSC_Neo_ITv2/pulls)
to BoomWizardry. See the [original projects and credits](../README.md#attribution-and-licence).

Please run `pytest` and `ruff check .` before opening a PR, and **never include
real Integration IDs, access keys, PINs or unredacted captures** in code,
tests, issues or commits.
