"""Stay arming: "arm home" with or without the entry delay."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.dsc_neo_itv2.alarm_control_panel import DscNeoPartitionEntity
from custom_components.dsc_neo_itv2.const import (
    CONF_PIN_USE,
    CONF_STAY_ARMING,
    CONF_TYPE2_KEY,
    CONF_USER_PIN,
    DOMAIN,
    PIN_USE_DISARM_ONLY,
    STAY_ARMING_NO_ENTRY_DELAY,
    STAY_ARMING_NORMAL,
)
from custom_components.dsc_neo_itv2.dsc_itv2.enums import ArmingMode

STORED = "1234"


def _entity(data: dict) -> tuple[DscNeoPartitionEntity, MagicMock]:
    coordinator = MagicMock()
    coordinator.async_arm_partition = AsyncMock()
    entry = MagicMock()
    entry.entry_id = "test-entry"
    entry.data = data
    return DscNeoPartitionEntity(coordinator, entry, 1), coordinator


@pytest.mark.parametrize("data,expected", [
    ({}, ArmingMode.StayArm),
    ({CONF_STAY_ARMING: STAY_ARMING_NORMAL}, ArmingMode.StayArm),
    ({CONF_STAY_ARMING: STAY_ARMING_NO_ENTRY_DELAY}, ArmingMode.StayArmWithNoEntryDelay),
])
async def test_arm_home_follows_the_stay_arming_setting(data, expected):
    entity, coordinator = _entity({CONF_USER_PIN: STORED, **data})

    await entity.async_alarm_arm_home()

    coordinator.async_arm_partition.assert_awaited_once_with(1, expected, STORED)


@pytest.mark.parametrize("method,mode", [
    ("async_alarm_arm_away", ArmingMode.AwayArm),
    ("async_alarm_arm_night", ArmingMode.NightArm),
])
async def test_away_and_night_ignore_the_stay_arming_setting(method, mode):
    entity, coordinator = _entity(
        {CONF_USER_PIN: STORED, CONF_STAY_ARMING: STAY_ARMING_NO_ENTRY_DELAY},
    )

    await getattr(entity, method)()

    coordinator.async_arm_partition.assert_awaited_once_with(1, mode, STORED)


async def test_no_entry_delay_still_needs_a_typed_code_in_disarm_only_mode():
    entity, coordinator = _entity({
        CONF_USER_PIN: STORED, CONF_PIN_USE: PIN_USE_DISARM_ONLY,
        CONF_STAY_ARMING: STAY_ARMING_NO_ENTRY_DELAY,
    })

    await entity.async_alarm_arm_home("9876")

    coordinator.async_arm_partition.assert_awaited_once_with(
        1, ArmingMode.StayArmWithNoEntryDelay, "9876",
    )


# --------------------------------------------------------------------------
# Options flow
# --------------------------------------------------------------------------


@pytest.fixture
def mock_setup_entry():
    with patch(
        "custom_components.dsc_neo_itv2.async_setup_entry", return_value=True
    ) as mock:
        yield mock


def _default(result, field):
    for key in result["data_schema"].schema:
        if key == field:
            return key.default()
    raise KeyError(field)


async def test_the_options_form_defaults_to_normal_stay(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"},
    )

    assert _default(result, CONF_STAY_ARMING) == STAY_ARMING_NORMAL


async def test_options_store_stay_without_entry_delay(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"},
    )

    result = await hass.config_entries.options.async_configure(result["flow_id"], {
        CONF_TYPE2_KEY: mock_config_entry.data[CONF_TYPE2_KEY],
        CONF_USER_PIN: STORED,
        CONF_STAY_ARMING: STAY_ARMING_NO_ENTRY_DELAY,
    })
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.data[CONF_STAY_ARMING] == STAY_ARMING_NO_ENTRY_DELAY
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"},
    )
    assert _default(result, CONF_STAY_ARMING) == STAY_ARMING_NO_ENTRY_DELAY


# --------------------------------------------------------------------------
# arm_with_stored_pin
# --------------------------------------------------------------------------


@pytest.fixture
def stub_coordinator():
    instance = MagicMock()
    instance.async_start = AsyncMock()
    instance.async_stop = AsyncMock()
    instance.async_arm_partition = AsyncMock()
    instance.zones = {}
    instance.partitions = {}
    instance.zone_definitions = {}
    instance.trouble_groups = {}
    with patch(
        "custom_components.dsc_neo_itv2.DscNeoCoordinator", return_value=instance
    ) as factory:
        factory.instance = instance
        yield factory


@pytest.mark.parametrize("stay_arming,mode,expected", [
    (STAY_ARMING_NO_ENTRY_DELAY, "stay", ArmingMode.StayArmWithNoEntryDelay),
    (STAY_ARMING_NORMAL, "stay", ArmingMode.StayArm),
    (STAY_ARMING_NO_ENTRY_DELAY, "away", ArmingMode.AwayArm),
])
async def test_the_service_follows_the_stay_arming_setting(
    hass: HomeAssistant, mock_config_entry, stub_coordinator, stay_arming, mode, expected
):
    mock_config_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        mock_config_entry,
        data={**mock_config_entry.data, CONF_STAY_ARMING: stay_arming},
    )
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        DOMAIN, "arm_with_stored_pin",
        {"entry_id": mock_config_entry.entry_id, "mode": mode}, blocking=True,
    )

    stub_coordinator.instance.async_arm_partition.assert_awaited_once_with(
        1, expected, STORED,
    )
