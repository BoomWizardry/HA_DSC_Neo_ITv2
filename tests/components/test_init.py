"""Config-entry setup, unload and service registration."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dsc_neo_itv2.const import (
    CONF_ENABLE_PANEL,
    CONF_HOST,
    CONF_INSTALLER_CODE,
    CONF_INTEGRATION_ID,
    CONF_PORT,
    CONF_TYPE1_KEY,
    CONF_TYPE2_KEY,
    DOMAIN,
)
from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator

SERVICES = {
    "bypass_zone",
    "quick_exit",
    "activate_fap",
    "reload_panel_config",
    "sensor_reset",
    "command_output",
    "set_date_time",
    "arm_with_stored_pin",
    "disarm_with_stored_pin",
}


@pytest.fixture
def stub_coordinator():
    """Replace the coordinator with a stub that never opens a socket."""
    instance = MagicMock()
    instance.async_start = AsyncMock()
    instance.async_stop = AsyncMock()
    instance.zones = {}
    instance.partitions = {}
    instance.zone_definitions = {}
    instance.trouble_groups = {}
    instance.data = {}
    instance.last_update_success = True

    with patch(
        "custom_components.dsc_neo_itv2.DscNeoCoordinator", return_value=instance
    ) as factory:
        factory.instance = instance
        yield factory


async def setup_entry(hass: HomeAssistant, entry) -> bool:
    entry.add_to_hass(hass)
    result = await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return result


# --------------------------------------------------------------------------
# Setup
# --------------------------------------------------------------------------


async def test_the_entry_loads(hass: HomeAssistant, mock_config_entry, stub_coordinator):
    assert await setup_entry(hass, mock_config_entry)
    assert mock_config_entry.state is ConfigEntryState.LOADED


async def test_the_listener_is_started_once(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    await setup_entry(hass, mock_config_entry)
    stub_coordinator.instance.async_start.assert_awaited_once()


async def test_the_coordinator_is_built_from_the_entry_data(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    await setup_entry(hass, mock_config_entry)

    kwargs = stub_coordinator.call_args.kwargs
    assert kwargs["host"] == mock_config_entry.data[CONF_HOST]
    assert kwargs["port"] == mock_config_entry.data[CONF_PORT]
    assert kwargs["entry_id"] == mock_config_entry.entry_id
    assert kwargs["installer_code"] == mock_config_entry.data[CONF_INSTALLER_CODE]


async def test_the_session_settings_carry_the_panel_credentials(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    await setup_entry(hass, mock_config_entry)

    settings = stub_coordinator.call_args.kwargs["settings"]
    assert settings.integration_id == mock_config_entry.data[CONF_INTEGRATION_ID]
    assert settings.type2_access_code_hex == mock_config_entry.data[CONF_TYPE2_KEY]
    assert settings.type1_access_code == mock_config_entry.data[CONF_TYPE1_KEY]


async def test_the_coordinator_is_exposed_as_runtime_data(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    await setup_entry(hass, mock_config_entry)
    assert mock_config_entry.runtime_data is stub_coordinator.instance


async def test_an_empty_installer_code_is_normalised_to_none(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={**mock_config_entry.data, CONF_INSTALLER_CODE: ""},
    )
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert stub_coordinator.call_args.kwargs["installer_code"] is None


# --------------------------------------------------------------------------
# Setup failure
# --------------------------------------------------------------------------


async def test_a_bind_failure_leaves_the_entry_unloaded(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    stub_coordinator.instance.async_start.side_effect = OSError(
        "[Errno 98] address already in use"
    )
    assert not await setup_entry(hass, mock_config_entry)
    assert mock_config_entry.state is not ConfigEntryState.LOADED


# --------------------------------------------------------------------------
# Services
# --------------------------------------------------------------------------


@pytest.mark.parametrize("service", sorted(SERVICES))
async def test_services_are_registered_on_setup(
    hass: HomeAssistant, mock_config_entry, stub_coordinator, service
):
    assert not hass.services.has_service(DOMAIN, service)
    await setup_entry(hass, mock_config_entry)
    assert hass.services.has_service(DOMAIN, service)


async def test_no_services_are_registered_when_setup_fails(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    stub_coordinator.instance.async_start.side_effect = OSError("nope")
    await setup_entry(hass, mock_config_entry)
    assert not any(hass.services.has_service(DOMAIN, s) for s in SERVICES)


# --------------------------------------------------------------------------
# Unload
# --------------------------------------------------------------------------


@pytest.fixture
def offline_listener(monkeypatch):
    """Use real platforms and coordinators without opening any sockets."""
    async def start(coord):
        coord.async_stop = AsyncMock(wraps=coord.async_stop)
        coord._touch_zone(1)

    monkeypatch.setattr(DscNeoCoordinator, "async_start", start)


async def test_partial_unload_preserves_entry_resources(
    hass: HomeAssistant, mock_config_entry, offline_listener
):
    """One failed platform must not tear down the remaining listener and controls."""
    entry = mock_config_entry
    assert await setup_entry(hass, entry)
    original = entry.runtime_data
    forward = hass.config_entries.async_forward_entry_unload

    async def unload_except_switch(target, platform):
        if platform == Platform.SWITCH:
            return False
        return await forward(target, platform)

    with (
        patch.object(hass.config_entries, "async_forward_entry_unload", unload_except_switch),
        patch("custom_components.dsc_neo_itv2.async_remove_panel") as remove,
    ):
        assert not await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.FAILED_UNLOAD
    original.async_stop.assert_not_awaited()
    assert entry.runtime_data is original
    assert all(hass.services.has_service(DOMAIN, name) for name in SERVICES)
    remove.assert_not_called()


async def test_other_entry_cannot_remove_failed_unload_resources(
    hass: HomeAssistant, mock_config_entry, offline_listener
):
    """A later entry without a sidebar must leave the first entry's resources alone."""
    first = mock_config_entry
    assert await setup_entry(hass, first)
    original = first.runtime_data
    with patch.object(hass.config_entries, "async_unload_platforms", return_value=False):
        assert not await hass.config_entries.async_unload(first.entry_id)
    second = MockConfigEntry(
        domain=DOMAIN, unique_id="other",
        data={**first.data, CONF_INTEGRATION_ID: "987654321098", CONF_PORT: 3073, CONF_ENABLE_PANEL: False},
    )
    with patch("custom_components.dsc_neo_itv2.async_remove_panel") as remove:
        assert await setup_entry(hass, second)
        other = second.runtime_data
        assert await hass.config_entries.async_unload(second.entry_id)
        await hass.async_block_till_done()
    other.async_stop.assert_awaited_once()
    remove.assert_not_called()
    assert all(hass.services.has_service(DOMAIN, name) for name in SERVICES)
    assert first.runtime_data is original
    original.async_stop.assert_not_awaited()


@pytest.mark.parametrize("succeeds", [True, False])
async def test_overlapping_unloads_wait_for_last_coordinator(
    hass: HomeAssistant, mock_config_entry, offline_listener, succeeds
):
    first = mock_config_entry
    second = MockConfigEntry(
        domain=DOMAIN, unique_id="other",
        data={**first.data, CONF_INTEGRATION_ID: "987654321098", CONF_PORT: 3073},
    )
    assert await setup_entry(hass, first)
    assert await setup_entry(hass, second)
    unload = hass.config_entries.async_unload_platforms
    waiting = asyncio.Event()
    release = asyncio.Event()

    async def delay_first(entry, platforms):
        if entry is first:
            waiting.set()
            await release.wait()
            if not succeeds:
                return False
        return await unload(entry, platforms)

    with (
        patch.object(hass.config_entries, "async_unload_platforms", delay_first),
        patch("custom_components.dsc_neo_itv2.async_remove_panel") as remove,
    ):
        pending = asyncio.create_task(hass.config_entries.async_unload(first.entry_id))
        try:
            await asyncio.wait_for(waiting.wait(), timeout=3)
            assert await hass.config_entries.async_unload(second.entry_id)
            assert all(hass.services.has_service(DOMAIN, name) for name in SERVICES)
            remove.assert_not_called()
        finally:
            release.set()
            result = await pending
        assert result is succeeds
        assert remove.call_count == int(succeeds)
        assert all(hass.services.has_service(DOMAIN, name) != succeeds for name in SERVICES)


@pytest.mark.parametrize("failed", [False, True])
async def test_permanent_removal_stops_coordinator_once(
    hass: HomeAssistant, mock_config_entry, offline_listener, failed
):
    entry = mock_config_entry
    assert await setup_entry(hass, entry)
    original = entry.runtime_data
    if failed:
        with patch.object(hass.config_entries, "async_unload_platforms", return_value=False):
            assert not await hass.config_entries.async_unload(entry.entry_id)
        original.async_stop.assert_not_awaited()

    with patch("custom_components.dsc_neo_itv2.async_remove_panel") as remove:
        result = await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
    assert result["require_restart"] is failed
    original.async_stop.assert_awaited_once()
    remove.assert_called_once_with(hass)
    assert not any(hass.services.has_service(DOMAIN, name) for name in SERVICES)


async def test_the_entry_unloads_cleanly(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    await setup_entry(hass, mock_config_entry)

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


async def test_unloading_stops_the_listener(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    await setup_entry(hass, mock_config_entry)
    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    stub_coordinator.instance.async_stop.assert_awaited_once()


async def test_unloading_the_last_entry_removes_the_services(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    await setup_entry(hass, mock_config_entry)
    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert not any(hass.services.has_service(DOMAIN, s) for s in SERVICES)


async def test_the_entry_can_be_reloaded(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    await setup_entry(hass, mock_config_entry)

    assert await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert stub_coordinator.instance.async_stop.await_count == 1
    assert stub_coordinator.instance.async_start.await_count == 2



# --------------------------------------------------------------------------
# DSC Panel page: optional
# --------------------------------------------------------------------------


@pytest.mark.parametrize(("data", "registered"), [
    ({}, True),                            # entries from before the option
    ({CONF_ENABLE_PANEL: True}, True),
    ({CONF_ENABLE_PANEL: False}, False),
])
async def test_the_dsc_panel_page_follows_the_option(
    hass: HomeAssistant, mock_config_entry, stub_coordinator, data, registered,
):
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry, data={**mock_config_entry.data, **data})
    with patch("custom_components.dsc_neo_itv2.async_register_panel",
               new=AsyncMock()) as register, \
         patch("custom_components.dsc_neo_itv2.async_register_websocket") as websocket, \
         patch("custom_components.dsc_neo_itv2.async_remove_panel") as remove:
        assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

    assert register.await_count == (1 if registered else 0)
    assert websocket.call_count == (1 if registered else 0)
    assert remove.call_count == (0 if registered else 1)
