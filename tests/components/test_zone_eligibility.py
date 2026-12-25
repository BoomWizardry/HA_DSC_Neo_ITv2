"""Offline HA registry checks for configuration refreshes."""

from unittest.mock import AsyncMock, patch

from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.dsc_neo_itv2.const import CONN_STATE_CONNECTED, DOMAIN
from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator


@pytest.mark.parametrize(
    ("definition", "flags", "expected"),
    [
        (3, 8, (True, True)),
        (3, 0, (True, False)),
        (3, None, (True, True)),
        (8, 8, (True, False)),
        (8, 0, (True, False)),
        (66, 8, (False, False)),
    ],
    ids=["normal", "disabled-flag", "unknown", "fire-enabled", "fire-disabled", "keyswitch"],
)
async def test_refresh_matches_setup(
    hass, mock_config_entry, monkeypatch, definition, flags, expected
):
    config = (3, 8)

    def apply(coord):
        kind, options = config
        coord.zone_definitions = {1: kind}
        coord.zone_attributes_functional = {} if options is None else {1: options}

    async def start(coord):
        coord.connection_state = CONN_STATE_CONNECTED
        coord.has_panel_config = True
        coord.partition_enabled = {1: True}
        coord.zone_partition_assignment = {1: [1]}
        apply(coord)
        coord._touch_zone(1)

    monkeypatch.setattr(DscNeoCoordinator, "async_start", start)
    entry = mock_config_entry
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    key = f"{entry.entry_id}_zone_1"
    switch = registry.async_get_or_create(
        "switch",
        DOMAIN,
        key + "_bypass",
        config_entry=entry,
        suggested_object_id="fixture_switch",
    )
    registry.async_update_entity(switch.entity_id, name="Test switch")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    sensor = registry.async_get_entity_id("binary_sensor", DOMAIN, key)

    def available():
        return tuple(
            bool((state := hass.states.get(e)) and state.state != "unavailable")
            for e in (sensor, switch.entity_id)
        )

    assert available() == (True, True)
    config = (definition, flags)
    coord = entry.runtime_data
    apply(coord)
    with patch.object(coord, "_save_cache_now", AsyncMock(return_value=True)):
        await coord._publish_panel_config()
    await hass.async_block_till_done()
    live = available()
    if definition == 3 and flags == 0:
        with patch.object(coord, "_save_cache_now", AsyncMock(return_value=True)):
            for byte, enabled in ((8, True), (1, False)):
                await coord._cache_zone_reads([((2, 1), 1)], [bytes([byte])])
                await hass.async_block_till_done()
                assert available() == (True, enabled)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    restarted = available()
    assert registry.async_get(switch.entity_id).name == "Test switch"
    assert registry.async_get(switch.entity_id).disabled_by is None
    assert (live, restarted) == (expected, expected)
