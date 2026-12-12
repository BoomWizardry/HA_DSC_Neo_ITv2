"""PIN use: which actions the stored PIN does without a code (backlog E1).

With ``pin_use: disarm_only`` arming must never happen without a typed
code, while disarming falls back to the stored PIN. The
``arm_with_stored_pin`` service lets an automation that did its own check
(a Face ID confirmed notification) arm with the stored PIN.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.components.alarm_control_panel import CodeFormat
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
import pytest

from custom_components.dsc_neo_itv2.alarm_control_panel import DscNeoPartitionEntity
from custom_components.dsc_neo_itv2.const import (
    CONF_PIN_USE,
    CONF_TYPE2_KEY,
    CONF_USER_PIN,
    DOMAIN,
    PIN_USE_ARM_ONLY,
    PIN_USE_BOTH,
    PIN_USE_DISARM_ONLY,
    PIN_USE_NONE,
)
from custom_components.dsc_neo_itv2.dsc_itv2.enums import ArmingMode

STORED = "1234"


def _entity(data: dict) -> tuple[DscNeoPartitionEntity, MagicMock]:
    coordinator = MagicMock()
    coordinator.async_arm_partition = AsyncMock()
    coordinator.async_disarm_partition = AsyncMock()
    entry = MagicMock()
    entry.entry_id = "test-entry"
    entry.data = data
    return DscNeoPartitionEntity(coordinator, entry, 1), coordinator


# --------------------------------------------------------------------------
# Entity
# --------------------------------------------------------------------------


@pytest.mark.parametrize("data", [
    {CONF_USER_PIN: STORED},
    {CONF_USER_PIN: STORED, CONF_PIN_USE: PIN_USE_BOTH},
])
async def test_pin_use_both_keeps_the_original_behaviour(data):
    entity, coordinator = _entity(data)

    assert entity.code_arm_required is False
    assert entity.code_format is None
    await entity.async_alarm_arm_away()
    await entity.async_alarm_disarm()

    coordinator.async_arm_partition.assert_awaited_once_with(1, ArmingMode.AwayArm, STORED)
    coordinator.async_disarm_partition.assert_awaited_once_with(1, STORED)


async def test_disarm_only_keeps_the_keypad_and_requires_an_arm_code():
    entity, _ = _entity({CONF_USER_PIN: STORED, CONF_PIN_USE: PIN_USE_DISARM_ONLY})

    assert entity.code_arm_required is True
    assert entity.code_format is CodeFormat.NUMBER


@pytest.mark.parametrize("method,mode", [
    ("async_alarm_arm_away", ArmingMode.AwayArm),
    ("async_alarm_arm_home", ArmingMode.StayArm),
    ("async_alarm_arm_night", ArmingMode.NightArm),
])
@pytest.mark.parametrize("empty", [None, "", "  "])
async def test_disarm_only_never_arms_without_a_typed_code(method, mode, empty):
    entity, coordinator = _entity({CONF_USER_PIN: STORED, CONF_PIN_USE: PIN_USE_DISARM_ONLY})

    with pytest.raises(ServiceValidationError):
        await getattr(entity, method)(empty)

    coordinator.async_arm_partition.assert_not_awaited()


async def test_disarm_only_arms_with_the_typed_code():
    entity, coordinator = _entity({CONF_USER_PIN: STORED, CONF_PIN_USE: PIN_USE_DISARM_ONLY})

    await entity.async_alarm_arm_away("9876")

    coordinator.async_arm_partition.assert_awaited_once_with(1, ArmingMode.AwayArm, "9876")


@pytest.mark.parametrize("empty", [None, ""])
async def test_disarm_only_disarms_with_the_stored_pin(empty):
    entity, coordinator = _entity({CONF_USER_PIN: STORED, CONF_PIN_USE: PIN_USE_DISARM_ONLY})

    await entity.async_alarm_disarm(empty)

    coordinator.async_disarm_partition.assert_awaited_once_with(1, STORED)


async def test_a_typed_disarm_code_wins_over_the_stored_pin():
    entity, coordinator = _entity({CONF_USER_PIN: STORED, CONF_PIN_USE: PIN_USE_DISARM_ONLY})

    await entity.async_alarm_disarm("9876")

    coordinator.async_disarm_partition.assert_awaited_once_with(1, "9876")


async def test_arm_only_arms_with_the_stored_pin_but_disarm_needs_a_code():
    entity, coordinator = _entity({CONF_USER_PIN: STORED, CONF_PIN_USE: PIN_USE_ARM_ONLY})

    assert entity.code_arm_required is False
    assert entity.code_format is CodeFormat.NUMBER
    await entity.async_alarm_arm_home()
    with pytest.raises(ServiceValidationError):
        await entity.async_alarm_disarm("")
    coordinator.async_disarm_partition.assert_not_awaited()
    await entity.async_alarm_disarm("9876")

    coordinator.async_arm_partition.assert_awaited_once_with(1, ArmingMode.StayArm, STORED)
    coordinator.async_disarm_partition.assert_awaited_once_with(1, "9876")


async def test_none_needs_a_typed_code_for_both():
    entity, coordinator = _entity({CONF_USER_PIN: STORED, CONF_PIN_USE: PIN_USE_NONE})

    assert entity.code_arm_required is True
    assert entity.code_format is CodeFormat.NUMBER
    with pytest.raises(ServiceValidationError):
        await entity.async_alarm_arm_away()
    with pytest.raises(ServiceValidationError):
        await entity.async_alarm_disarm()
    coordinator.async_arm_partition.assert_not_awaited()
    coordinator.async_disarm_partition.assert_not_awaited()

    await entity.async_alarm_arm_away("9876")
    await entity.async_alarm_disarm("9876")
    coordinator.async_arm_partition.assert_awaited_once_with(1, ArmingMode.AwayArm, "9876")
    coordinator.async_disarm_partition.assert_awaited_once_with(1, "9876")


@pytest.mark.parametrize(
    "pin_use", [PIN_USE_BOTH, PIN_USE_DISARM_ONLY, PIN_USE_ARM_ONLY, PIN_USE_NONE],
)
async def test_without_a_stored_pin_nothing_happens_without_a_code(pin_use):
    entity, coordinator = _entity({CONF_USER_PIN: "", CONF_PIN_USE: pin_use})

    assert entity.code_arm_required is True
    assert entity.code_format is CodeFormat.NUMBER
    with pytest.raises(ServiceValidationError):
        await entity.async_alarm_arm_away()
    with pytest.raises(ServiceValidationError):
        await entity.async_alarm_disarm()

    coordinator.async_arm_partition.assert_not_awaited()
    coordinator.async_disarm_partition.assert_not_awaited()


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


async def test_the_options_form_defaults_to_both(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"},
    )

    assert _default(result, CONF_PIN_USE) == PIN_USE_BOTH


@pytest.mark.parametrize(
    "pin_use", [PIN_USE_DISARM_ONLY, PIN_USE_ARM_ONLY, PIN_USE_NONE, PIN_USE_BOTH],
)
async def test_options_store_each_pin_use(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry, pin_use
):
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"},
    )

    result = await hass.config_entries.options.async_configure(result["flow_id"], {
        CONF_TYPE2_KEY: mock_config_entry.data[CONF_TYPE2_KEY],
        CONF_USER_PIN: STORED,
        CONF_PIN_USE: pin_use,
    })
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.data[CONF_PIN_USE] == pin_use
    assert mock_config_entry.data[CONF_USER_PIN] == STORED

    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)

    result = await hass.config_entries.options.async_configure(

        result["flow_id"], {"next_step_id": "settings"},

    )
    assert _default(result, CONF_PIN_USE) == pin_use


@pytest.mark.parametrize("pin_use", [PIN_USE_DISARM_ONLY, PIN_USE_ARM_ONLY, PIN_USE_NONE])
async def test_a_limited_pin_use_without_a_stored_pin_is_refused(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry, pin_use
):
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "settings"},
    )

    result = await hass.config_entries.options.async_configure(result["flow_id"], {
        CONF_TYPE2_KEY: mock_config_entry.data[CONF_TYPE2_KEY],
        CONF_PIN_USE: pin_use,
    })

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_PIN_USE: "pin_use_needs_pin"}
    assert CONF_PIN_USE not in mock_config_entry.data
    assert mock_config_entry.data[CONF_USER_PIN] == STORED


# --------------------------------------------------------------------------
# arm_with_stored_pin service
# --------------------------------------------------------------------------


@pytest.fixture
def stub_coordinator():
    instance = MagicMock()
    instance.async_start = AsyncMock()
    instance.async_stop = AsyncMock()
    instance.async_arm_partition = AsyncMock()
    instance.async_disarm_partition = AsyncMock()
    instance.zones = {}
    instance.partitions = {}
    instance.zone_definitions = {}
    instance.trouble_groups = {}
    with patch(
        "custom_components.dsc_neo_itv2.DscNeoCoordinator", return_value=instance
    ) as factory:
        factory.instance = instance
        yield factory


async def _setup(hass: HomeAssistant, entry, **data):
    entry.add_to_hass(hass)
    if data:
        hass.config_entries.async_update_entry(entry, data={**entry.data, **data})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.parametrize("mode,expected", [
    ("away", ArmingMode.AwayArm),
    ("stay", ArmingMode.StayArm),
    ("night", ArmingMode.NightArm),
])
async def test_the_service_arms_with_the_stored_pin_in_disarm_only_mode(
    hass: HomeAssistant, mock_config_entry, stub_coordinator, mode, expected
):
    await _setup(hass, mock_config_entry, **{CONF_PIN_USE: PIN_USE_DISARM_ONLY})

    await hass.services.async_call(
        DOMAIN, "arm_with_stored_pin",
        {"entry_id": mock_config_entry.entry_id, "mode": mode}, blocking=True,
    )

    stub_coordinator.instance.async_arm_partition.assert_awaited_once_with(
        1, expected, STORED,
    )


async def test_the_service_refuses_without_a_stored_pin(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    await _setup(hass, mock_config_entry, **{CONF_USER_PIN: ""})

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "arm_with_stored_pin",
            {"entry_id": mock_config_entry.entry_id, "mode": "away"}, blocking=True,
        )

    stub_coordinator.instance.async_arm_partition.assert_not_awaited()


async def test_the_disarm_service_disarms_with_the_stored_pin_in_arm_only_mode(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    await _setup(hass, mock_config_entry, **{CONF_PIN_USE: PIN_USE_ARM_ONLY})

    await hass.services.async_call(
        DOMAIN, "disarm_with_stored_pin",
        {"entry_id": mock_config_entry.entry_id, "partition": 1}, blocking=True,
    )

    stub_coordinator.instance.async_disarm_partition.assert_awaited_once_with(1, STORED)


async def test_the_disarm_service_refuses_without_a_stored_pin(
    hass: HomeAssistant, mock_config_entry, stub_coordinator
):
    await _setup(hass, mock_config_entry, **{CONF_USER_PIN: ""})

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "disarm_with_stored_pin",
            {"entry_id": mock_config_entry.entry_id}, blocking=True,
        )

    stub_coordinator.instance.async_disarm_partition.assert_not_awaited()
