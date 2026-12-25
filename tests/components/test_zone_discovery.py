"""Registry behaviour when a configuration read changes zone eligibility."""

from unittest.mock import AsyncMock

from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dsc_neo_itv2.const import CONN_STATE_CONNECTED, DOMAIN
from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator
from custom_components.dsc_neo_itv2.dsc_itv2.messages import ModuleZoneStatus


def report(coord):
    coord._update_zones(ModuleZoneStatus(1, 1, 1, b"\x00"))


def entities(hass, entry):
    registry = er.async_get(hass)
    key = f"{entry.entry_id}_zone_1"
    return {
        label: registry.async_get(entity_id)
        for label, platform, suffix in (
            ("sensor", "binary_sensor", ""),
            ("bypass", "switch", "_bypass"),
            ("tamper", "binary_sensor", "_tamper"),
            ("battery", "binary_sensor", "_low_battery"),
        )
        if (entity_id := registry.async_get_entity_id(platform, DOMAIN, key + suffix))
    }


@pytest.fixture
def setup_panel(hass, monkeypatch, mock_config_entry):
    async def setup(definition, *, observed=True, wireless=False, shared=False, entry=None):
        async def start(coord):
            coord.connection_state = CONN_STATE_CONNECTED
            coord.has_panel_config = True
            coord.partition_enabled = {1: True, 2: True}
            coord.zone_partition_assignment = {1: [1], 2: [1] if shared else []}
            coord.zone_definitions = {1: definition}
            coord.zone_attributes_functional = {1: 8}
            coord.wireless_prefixes = {1: "101"} if wireless else {}
            coord._save_cache_now = AsyncMock(return_value=True)
            if observed:
                report(coord)

        monkeypatch.setattr(DscNeoCoordinator, "async_start", start)
        entry = entry or mock_config_entry
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return setup


async def publish(hass, entry, definition, *, wireless=False):
    coord = entry.runtime_data
    coord.zone_definitions = {1: definition}
    coord.wireless_prefixes = {1: "101"} if wireless else {}
    assert await coord._publish_panel_config() is None
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("initial", "wireless", "shared"),
    [
        (0, True, False),
        (66, False, False),
        (8, False, False),
        (3, True, False),
        (0, False, True),
    ],
    ids=["known-disabled", "keyswitch", "fire", "wired-to-wireless", "shared"],
)
async def test_refresh_discovers_missing_entities(hass, setup_panel, initial, wireless, shared):
    entry = await setup_panel(initial, shared=shared)
    before = entities(hass, entry)
    await publish(hass, entry, 3, wireless=wireless)
    current = entities(hass, entry)
    expected = {"sensor", "bypass"}
    if wireless:
        expected.update(("tamper", "battery"))
    assert current.keys() == expected
    assert len({entity.device_id for entity in current.values()}) == 1
    assert current["bypass"].disabled_by == er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get(current["sensor"].entity_id).state == "off"
    for key in before:
        assert current[key].id == before[key].id
    report(entry.runtime_data)
    await publish(hass, entry, 3, wireless=wireless)
    assert {k: v.id for k, v in entities(hass, entry).items()} == {
        k: v.id for k, v in current.items()
    }


async def test_unseen_zone_waits_for_status(hass, setup_panel):
    entry = await setup_panel(0, observed=False)
    await publish(hass, entry, 3)
    assert not entities(hass, entry)
    report(entry.runtime_data)
    await hass.async_block_till_done()
    assert entities(hass, entry).keys() == {"sensor", "bypass"}


async def test_reenable_restores_registry_preferences(hass, setup_panel):
    registry = er.async_get(hass)
    entry = await setup_panel(3, wireless=True)
    area = ar.async_get(hass).async_create("Fixture")
    original = entities(hass, entry)
    devices = dr.async_get(hass)
    device_id = original["sensor"].device_id
    devices.async_update_device(device_id, name_by_user="Custom device", area_id=area.id)
    registry.async_update_entity(original["sensor"].entity_id, name="Custom", area_id=area.id)
    registry.async_update_entity(
        original["tamper"].entity_id, disabled_by=er.RegistryEntryDisabler.USER
    )
    await hass.async_block_till_done()

    def preferences():
        return {
            key: (e.entity_id, e.id, e.name, e.area_id, e.disabled_by)
            for key, e in entities(hass, entry).items()
        }

    expected = preferences()
    for _ in range(2):
        await publish(hass, entry, 0)
        assert not entities(hass, entry)
        report(entry.runtime_data)
        await publish(hass, entry, 3, wireless=True)
        assert preferences() == expected
        assert entities(hass, entry)["sensor"].device_id == device_id
        device = devices.async_get(device_id)
        assert (device.name_by_user, device.area_id) == ("Custom device", area.id)
        assert hass.states.get(original["sensor"].entity_id).state == "off"


async def test_discovery_is_entry_scoped(hass, setup_panel):
    first = await setup_panel(0)
    second = await setup_panel(
        0,
        entry=MockConfigEntry(
            domain=DOMAIN,
            unique_id="other",
            data={**first.data, "port": 3073},
        ),
    )
    await publish(hass, first, 3)
    assert entities(hass, first).keys() == {"sensor", "bypass"}
    assert not entities(hass, second)
    await publish(hass, second, 3)
    await publish(hass, first, 0)
    assert not entities(hass, first)
    assert entities(hass, second).keys() == {"sensor", "bypass"}


async def test_targeted_definition_change_rechecks_discovery(hass, setup_panel):
    entry = await setup_panel(0)
    coord = entry.runtime_data
    await coord._cache_zone_reads([((1, 1), 1)], [b"\x03"])
    await hass.async_block_till_done()
    current = entities(hass, entry)
    assert current.keys() == {"sensor", "bypass"}
    # A targeted read does not prune entries, even if it reports a null zone.
    for value in (0, 3):
        await coord._cache_zone_reads([((1, 1), 1)], [bytes([value])])
        await hass.async_block_till_done()
        assert entities(hass, entry)["sensor"].id == current["sensor"].id


async def test_wireless_diagnostics_reuse_existing_entries(hass, setup_panel):
    entry = await setup_panel(3, wireless=True)
    original = entities(hass, entry)
    for wireless in (False, True):
        await publish(hass, entry, 3, wireless=wireless)
        current = entities(hass, entry)
        for key in ("tamper", "battery"):
            assert current[key].id == original[key].id
            state = hass.states.get(current[key].entity_id)
            assert state.state == ("off" if wireless else "unavailable")
