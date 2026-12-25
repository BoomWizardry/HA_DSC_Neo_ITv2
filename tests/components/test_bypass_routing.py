"""Bypass switches must select the zone's assigned partition."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

from homeassistant.exceptions import HomeAssistantError
import pytest

from custom_components.dsc_neo_itv2.switch import DscNeoZoneBypassSwitch


@pytest.fixture
def coordinator():
    return SimpleNamespace(
        zones={}, zone_labels={}, wireless_prefixes={},
        is_zone_enabled=lambda number: True, zone_definitions={}, zone_attributes_functional={},
        zone_partition_assignment={1: [12], 2: [30], 3: [20, 21], 4: [40]},
        is_partition_enabled=lambda number: number != 5,
        async_bypass_zone=AsyncMock(),
    )


@pytest.mark.parametrize(("zone", "partition"), [(12, 1), (30, 2), (20, 3), (21, 3), (40, 4)])
async def test_switch_routes_both_directions(coordinator, zone, partition):
    switch = DscNeoZoneBypassSwitch(coordinator, SimpleNamespace(entry_id="test"), zone)
    await switch.async_turn_on()
    coordinator.async_bypass_zone.assert_awaited_once_with(
        partition=partition, zone=zone, bypass=True, from_switch=True, toggle=False,
    )
    coordinator.async_bypass_zone.reset_mock()
    await switch.async_turn_off()
    coordinator.async_bypass_zone.assert_awaited_once_with(
        partition=partition, zone=zone, bypass=False, from_switch=True, toggle=False,
    )


@pytest.mark.parametrize("mapping", [{}, {1: [12]}, {1: [40], 4: [40]}, {5: [40]}])
async def test_no_write_without_one_enabled_partition(coordinator, mapping):
    switch = DscNeoZoneBypassSwitch(coordinator, SimpleNamespace(entry_id="test"), 40)
    coordinator.zone_partition_assignment = mapping
    with pytest.raises(HomeAssistantError, match="explicit partition"):
        await switch.async_turn_on()
    coordinator.async_bypass_zone.assert_not_awaited()


async def test_switch_rechecks_assignment_after_reload(coordinator):
    switch = DscNeoZoneBypassSwitch(coordinator, SimpleNamespace(entry_id="test"), 40)
    coordinator.zone_partition_assignment = {2: [40], 5: [40]}
    await switch.async_turn_off()
    coordinator.async_bypass_zone.assert_awaited_once_with(
        partition=2, zone=40, bypass=False, from_switch=True, toggle=False,
    )


@pytest.mark.parametrize(("definition", "flags"), [(8, 8), (66, 8), (3, 0), (3, 0xF7)])
async def test_existing_switch_refuses_ineligible_zone(coordinator, definition, flags):
    switch = DscNeoZoneBypassSwitch(coordinator, SimpleNamespace(entry_id="test"), 12)
    coordinator.zone_definitions[12] = definition
    coordinator.zone_attributes_functional[12] = flags
    with pytest.raises(HomeAssistantError):
        await switch.async_turn_on()
    coordinator.async_bypass_zone.assert_not_awaited()
