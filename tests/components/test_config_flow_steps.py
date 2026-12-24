"""End-to-end config, options, reconfigure and reauth flows."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, Mock, patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
import pytest

from custom_components.dsc_neo_itv2 import PENDING_DISCOVERY, config_flow
from custom_components.dsc_neo_itv2.const import (
    CONF_ENABLE_PANEL,
    CONF_ENCRYPTION_TYPE,
    CONF_HOST,
    CONF_INSTALLER_CODE,
    CONF_INTEGRATION_ID,
    CONF_PORT,
    CONF_TYPE1_KEY,
    CONF_TYPE2_KEY,
    CONF_USER_PIN,
    DOMAIN,
)

INTEGRATION_ID = "123456789012"
GOOD_SECRETS = {
    CONF_TYPE2_KEY: "00112233445566778899aabbccddeeff",
    CONF_USER_PIN: "1234",
    CONF_INSTALLER_CODE: "5555",
}
LISTENER = {CONF_HOST: "0.0.0.0", CONF_PORT: 3072}


@pytest.fixture
def mock_setup_entry():
    """Stop the flow from actually binding a listener on entry creation."""
    async def completed(flow):
        # Credential-form tests skip the network wait. Exercise finish and
        # consume the handoff here because setup_entry itself is mocked.
        flow._candidate = discovery_panel()
        flow._discovery_task = asyncio.get_running_loop().create_future()
        flow._discovery_task.set_result(None)
        result = await flow.async_step_finish()
        flow.hass.data[PENDING_DISCOVERY].pop(flow._integration_id)[2].cancel()
        return result

    with (
        patch.object(config_flow.DscNeoItV2ConfigFlow, "async_step_discover", completed),
        patch("custom_components.dsc_neo_itv2.async_setup_entry", return_value=True) as mock,
    ):
        yield mock


@pytest.fixture
def mock_preflight():
    with patch(
        "custom_components.dsc_neo_itv2.config_flow._preflight_bind",
        AsyncMock(return_value=None),
    ) as mock:
        yield mock


@pytest.fixture
def mock_probe():
    with patch(
        "custom_components.dsc_neo_itv2.config_flow._probe_first_panel",
        AsyncMock(
            return_value={"integration_id": INTEGRATION_ID, "encryption_type": 2}
        ),
    ) as mock:
        yield mock


async def start_flow(hass: HomeAssistant, source: str = config_entries.SOURCE_USER):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": source}
    )


async def advance_to_confirm(hass: HomeAssistant, flow_id: str, **listener):
    """Submit the listener form and return the resulting step.

    The wait step is transparent when the probe resolves immediately:
    HA starts the probe task eagerly, so the flow falls straight through
    to ``confirm``.
    """
    result = await hass.config_entries.flow.async_configure(
        flow_id, {**LISTENER, **listener}
    )
    return await finish_probe(hass, flow_id, result)


async def finish_probe(hass, flow_id, result):
    if result["type"] is FlowResultType.SHOW_PROGRESS:
        await hass.async_block_till_done()
        result = await hass.config_entries.flow.async_configure(flow_id)
        if result["type"] is FlowResultType.SHOW_PROGRESS_DONE:
            result = await hass.config_entries.flow.async_configure(flow_id)
    return result


# --------------------------------------------------------------------------
# Happy path
# --------------------------------------------------------------------------


async def test_the_flow_opens_on_the_listener_form(hass: HomeAssistant):
    result = await start_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert not result["errors"]


async def test_a_full_install_creates_an_entry(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe
):
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])
    assert result["step_id"] == "confirm"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], dict(GOOD_SECRETS)
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"DSC Neo {INTEGRATION_ID}"
    assert result["data"] == {
        **LISTENER,
        CONF_INTEGRATION_ID: INTEGRATION_ID,
        CONF_ENCRYPTION_TYPE: 2,
        **GOOD_SECRETS,
        CONF_INSTALLER_CODE: "",
        CONF_TYPE1_KEY: "",
        CONF_ENABLE_PANEL: True,
    }
    assert len(mock_setup_entry.mock_calls) == 1


async def test_installer_retention_requires_opt_in(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe
):
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])
    assert not _suggested(result, CONF_INSTALLER_CODE)
    assert "remember_installer" in _schema_keys(result)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**GOOD_SECRETS, "remember_installer": True}
    )
    assert result["data"][CONF_INSTALLER_CODE] == GOOD_SECRETS[CONF_INSTALLER_CODE]
    assert "remember_installer" not in result["data"]


async def test_the_dsc_panel_page_can_be_left_off_at_setup(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe
):
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])
    assert CONF_ENABLE_PANEL in [str(k) for k in result["data_schema"].schema]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**GOOD_SECRETS, CONF_ENABLE_PANEL: False}
    )
    await hass.async_block_till_done()

    assert result["data"][CONF_ENABLE_PANEL] is False


async def test_the_dsc_panel_page_can_be_switched_off_in_options(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    defaults = {str(k): k.default() for k in result["data_schema"].schema
                if str(k) == CONF_ENABLE_PANEL}
    assert defaults == {CONF_ENABLE_PANEL: True}   # older entries keep the page

    result = await hass.config_entries.options.async_configure(result["flow_id"], {
        CONF_TYPE2_KEY: mock_config_entry.data[CONF_TYPE2_KEY],
        CONF_USER_PIN: "1234", CONF_INSTALLER_CODE: "5555", CONF_ENABLE_PANEL: False,
    })
    await hass.async_block_till_done()

    assert mock_config_entry.data[CONF_ENABLE_PANEL] is False


async def test_the_probe_is_given_the_configured_listener_address(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe
):
    result = await start_flow(hass)
    await advance_to_confirm(hass, result["flow_id"], **{CONF_PORT: 4000})
    assert mock_probe.await_args.args == ("0.0.0.0", 4000)


async def test_the_confirm_step_reports_what_the_panel_announced(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe
):
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])
    assert CONF_TYPE1_KEY not in _schema_keys(result)
    assert CONF_TYPE2_KEY in _schema_keys(result)
    assert result["description_placeholders"] == {
        "integration_id": INTEGRATION_ID,
        "encryption_type": "2",
    }


async def test_the_entry_is_keyed_on_the_panel_integration_id(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe
):
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])
    await hass.config_entries.flow.async_configure(result["flow_id"], dict(GOOD_SECRETS))
    await hass.async_block_till_done()

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.unique_id == INTEGRATION_ID


# --------------------------------------------------------------------------
# Listener step validation
# --------------------------------------------------------------------------


@pytest.mark.parametrize("port", [0, -1, 65536, 99999])
async def test_out_of_range_ports_are_rejected_by_the_form_schema(
    hass: HomeAssistant, port
):
    """The number selector clamps the range before the handler ever runs."""
    result = await start_flow(hass)
    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(
            result["flow_id"], {**LISTENER, CONF_PORT: port}
        )


@pytest.mark.parametrize("port", [1, 3072, 65535])
async def test_in_range_ports_are_accepted(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe, port
):
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"], **{CONF_PORT: port})
    assert result["step_id"] == "confirm"


@pytest.mark.parametrize(
    ("bind_error", "field", "shown"),
    [
        ("port_in_use", CONF_PORT, "port_in_use"),
        ("host_unavailable", CONF_HOST, "host_unavailable"),
        ("bind_denied", CONF_PORT, "bind_denied"),
        ("bind_failed", "base", "bind_failed"),
    ],
)
async def test_bind_problems_are_reported_on_the_listener_form(
    hass: HomeAssistant, bind_error, field, shown
):
    with patch(
        "custom_components.dsc_neo_itv2.config_flow._preflight_bind",
        AsyncMock(return_value=bind_error),
    ):
        result = await start_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], dict(LISTENER)
        )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {field: shown}


async def test_a_recoverable_bind_error_lets_the_user_retry(
    hass: HomeAssistant, mock_setup_entry, mock_probe
):
    result = await start_flow(hass)
    with patch(
        "custom_components.dsc_neo_itv2.config_flow._preflight_bind",
        AsyncMock(return_value="port_in_use"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], dict(LISTENER)
        )
    with patch(
        "custom_components.dsc_neo_itv2.config_flow._preflight_bind",
        AsyncMock(return_value=None),
    ):
        result = await advance_to_confirm(hass, result["flow_id"], **{CONF_PORT: 3073})
    assert result["step_id"] == "confirm"


# --------------------------------------------------------------------------
# Probe failures
# --------------------------------------------------------------------------


async def test_keypad_preparation_precedes_listener(hass, mock_preflight, mock_probe):
    result = await start_flow(hass)
    flow_id = result["flow_id"]
    result = await hass.config_entries.flow.async_configure(
        flow_id, {**LISTENER, CONF_PORT: 4000, "show_instructions": True}
    )
    assert result["step_id"] == "prepare"
    assert result["description_placeholders"] == {"port": "4000", "hex_port": "0FA0"}
    mock_probe.assert_not_called()
    result = await hass.config_entries.flow.async_configure(flow_id, {})
    result = await finish_probe(hass, flow_id, result)
    assert result["step_id"] == "confirm"
    mock_probe.assert_awaited_once_with("0.0.0.0", 4000)


async def test_timeout_keeps_listener_settings_for_retry(hass, mock_preflight, mock_probe):
    mock_probe.side_effect = [
        TimeoutError(), {"integration_id": INTEGRATION_ID, "encryption_type": 2},
    ]
    result = await start_flow(hass)
    flow_id = result["flow_id"]
    result = await advance_to_confirm(hass, flow_id, **{CONF_PORT: 4000})
    assert result["step_id"] == "retry"
    assert mock_probe.await_count == 1
    result = await hass.config_entries.flow.async_configure(flow_id, {})
    result = await finish_probe(hass, flow_id, result)
    assert result["step_id"] == "confirm"
    assert mock_probe.await_count == 2
    mock_probe.assert_awaited_with("0.0.0.0", 4000)


@pytest.mark.parametrize(
    ("exception", "reason"),
    [
        (OSError("address already in use"), "bind_failed"),
        (RuntimeError("boom"), "probe_failed"),
    ],
)
async def test_probe_failures_abort_with_a_specific_reason(
    hass: HomeAssistant, mock_preflight, exception, reason
):
    with patch(
        "custom_components.dsc_neo_itv2.config_flow._probe_first_panel",
        AsyncMock(side_effect=exception),
    ):
        result = await start_flow(hass)
        result = await advance_to_confirm(hass, result["flow_id"])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


@pytest.mark.parametrize("value", [None, 0, 3])
async def test_probe_does_not_guess_type_two(
    hass: HomeAssistant, mock_preflight, mock_probe, value
):
    mock_probe.return_value = {"integration_id": INTEGRATION_ID, "encryption_type": value}
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unknown_encryption_type"


async def test_delayed_probe_advances_after_one_connection(hass, mock_preflight, mock_probe):
    async def delayed(host, port):
        await asyncio.sleep(0)
        return {"integration_id": INTEGRATION_ID, "encryption_type": 2}

    mock_probe.side_effect = delayed
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])
    assert result["step_id"] == "confirm"
    mock_probe.assert_awaited_once()


async def test_the_wait_step_holds_while_the_probe_is_still_running(
    hass: HomeAssistant, mock_preflight
):
    async def never(host: str, port: int) -> dict:
        await asyncio.Event().wait()

    with patch(
        "custom_components.dsc_neo_itv2.config_flow._probe_first_panel", never
    ):
        result = await start_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], dict(LISTENER)
        )
        assert result["type"] is FlowResultType.SHOW_PROGRESS
        assert result["progress_action"] == "listen"
        assert result["description_placeholders"] == {"host": "0.0.0.0", "port": "3072"}

        result = await hass.config_entries.flow.async_configure(result["flow_id"])
        assert result["type"] is FlowResultType.SHOW_PROGRESS
        assert result["progress_action"] == "listen"

        hass.config_entries.flow.async_abort(result["flow_id"])


# --------------------------------------------------------------------------
# Secret validation in the confirm step
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        (CONF_TYPE2_KEY, "nope", "invalid_type2_key"),
        (CONF_USER_PIN, "12", "invalid_user_pin"),
        (CONF_INSTALLER_CODE, "12", "invalid_installer_code"),
    ],
)
async def test_bad_secrets_keep_the_user_on_the_confirm_form(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe, field, value, error
):
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**GOOD_SECRETS, field: value}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm"
    assert result["errors"] == {field: error}


async def test_the_user_can_correct_a_bad_secret_and_continue(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe
):
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**GOOD_SECRETS, CONF_TYPE2_KEY: "nope"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], dict(GOOD_SECRETS)
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY


# --------------------------------------------------------------------------
# Duplicates
# --------------------------------------------------------------------------


async def test_the_same_panel_cannot_be_added_twice(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry, mock_preflight, mock_probe
):
    mock_config_entry.add_to_hass(hass)

    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


# --------------------------------------------------------------------------
# Reauth
# --------------------------------------------------------------------------


async def test_reauth_shows_a_form_prefilled_with_the_current_codes(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reauth_flow(hass)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"


async def test_reauth_updates_the_entry_in_place(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reauth_flow(hass)

    new_key = "ffeeddccbbaa99887766554433221100"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**GOOD_SECRETS, CONF_TYPE2_KEY: new_key}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data[CONF_TYPE2_KEY] == new_key
    assert mock_config_entry.data[CONF_INTEGRATION_ID] == INTEGRATION_ID


async def test_reauth_rejects_a_malformed_key(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    mock_config_entry.add_to_hass(hass)
    original = mock_config_entry.data[CONF_TYPE2_KEY]
    result = await mock_config_entry.start_reauth_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**GOOD_SECRETS, CONF_TYPE2_KEY: "nope"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_TYPE2_KEY: "invalid_type2_key"}
    assert mock_config_entry.data[CONF_TYPE2_KEY] == original


# --------------------------------------------------------------------------
# Reconfigure
# --------------------------------------------------------------------------


async def test_reconfigure_updates_the_listener_in_place(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry, mock_preflight, mock_probe
):
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "user"

    result = await advance_to_confirm(hass, result["flow_id"], **{CONF_PORT: 4000})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], dict(GOOD_SECRETS)
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    assert mock_config_entry.data[CONF_PORT] == 4000


async def test_reconfigure_refuses_a_different_panel(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry, mock_preflight
):
    mock_config_entry.add_to_hass(hass)

    with patch(
        "custom_components.dsc_neo_itv2.config_flow._probe_first_panel",
        AsyncMock(
            return_value={"integration_id": "999999999999", "encryption_type": 2}
        ),
    ):
        result = await mock_config_entry.start_reconfigure_flow(hass)
        result = await advance_to_confirm(hass, result["flow_id"])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_panel_changed"
    assert mock_config_entry.data[CONF_INTEGRATION_ID] == INTEGRATION_ID


# --------------------------------------------------------------------------
# Options: codes can be changed and removed (B11)
# --------------------------------------------------------------------------


def _schema_keys(result) -> list[str]:
    return [str(key) for key in result["data_schema"].schema]


def _suggested(result, field: str):
    for key in result["data_schema"].schema:
        if str(key) == field:
            return (key.description or {}).get("suggested_value")
    raise KeyError(field)


async def test_the_options_form_suggests_the_current_codes(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)

    assert result["type"] is FlowResultType.FORM
    assert _suggested(result, CONF_USER_PIN) == "1234"
    assert _suggested(result, CONF_INSTALLER_CODE) == "5555"


async def test_clearing_the_installer_code_in_options_removes_it(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    """The frontend leaves an emptied field out of the submission."""
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)

    submitted = {
        CONF_TYPE2_KEY: mock_config_entry.data[CONF_TYPE2_KEY],
        CONF_USER_PIN: "1234",
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], submitted
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.data[CONF_INSTALLER_CODE] == ""
    assert mock_config_entry.data[CONF_USER_PIN] == "1234"
    assert mock_config_entry.data[CONF_INTEGRATION_ID] == INTEGRATION_ID


async def test_clearing_the_user_pin_in_options_removes_it(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_TYPE2_KEY: mock_config_entry.data[CONF_TYPE2_KEY], CONF_INSTALLER_CODE: "5555"},
    )
    await hass.async_block_till_done()

    assert mock_config_entry.data[CONF_USER_PIN] == ""
    assert mock_config_entry.data[CONF_INSTALLER_CODE] == "5555"


async def test_options_still_rejects_a_malformed_code(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_TYPE2_KEY: mock_config_entry.data[CONF_TYPE2_KEY], CONF_INSTALLER_CODE: "12"},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_INSTALLER_CODE: "invalid_installer_code"}
    assert mock_config_entry.data[CONF_INSTALLER_CODE] == "5555"


async def test_clearing_the_installer_code_in_reauth_removes_it(
    hass: HomeAssistant, mock_config_entry, mock_setup_entry
):
    mock_config_entry.add_to_hass(hass)
    result = await mock_config_entry.start_reauth_flow(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_TYPE2_KEY: mock_config_entry.data[CONF_TYPE2_KEY], CONF_USER_PIN: "1234"},
    )
    await hass.async_block_till_done()

    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data[CONF_INSTALLER_CODE] == ""


# --------------------------------------------------------------------------
# Type 1 panels (B6)
# --------------------------------------------------------------------------


@pytest.fixture
def mock_probe_type1():
    with patch(
        "custom_components.dsc_neo_itv2.config_flow._probe_first_panel",
        AsyncMock(
            return_value={"integration_id": INTEGRATION_ID, "encryption_type": 1}
        ),
    ) as mock:
        yield mock


async def test_a_type1_panel_is_asked_for_the_type1_code_only(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe_type1
):
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])

    assert result["step_id"] == "confirm"
    assert CONF_TYPE2_KEY not in _schema_keys(result)
    assert CONF_TYPE1_KEY in _schema_keys(result)


@pytest.mark.parametrize("code", ["", "abc"])
async def test_a_type1_panel_needs_a_type1_code(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe_type1, code
):
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TYPE1_KEY: code, CONF_INSTALLER_CODE: "5555"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_TYPE1_KEY: "invalid_type1_key"}


async def test_a_type1_install_stores_the_code_and_the_encryption_type(
    hass: HomeAssistant, mock_setup_entry, mock_preflight, mock_probe_type1
):
    result = await start_flow(hass)
    result = await advance_to_confirm(hass, result["flow_id"])
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TYPE1_KEY: "12345678"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TYPE1_KEY] == "12345678"
    assert result["data"][CONF_ENCRYPTION_TYPE] == 1
    assert result["data"][CONF_INSTALLER_CODE] == ""


async def test_options_on_a_type1_entry_hide_the_type2_key(
    hass: HomeAssistant, mock_setup_entry
):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=INTEGRATION_ID,
        data={
            CONF_HOST: "0.0.0.0", CONF_PORT: 3072, CONF_INTEGRATION_ID: INTEGRATION_ID,
            CONF_ENCRYPTION_TYPE: 1, CONF_TYPE1_KEY: "12345678",
            CONF_USER_PIN: "", CONF_INSTALLER_CODE: "5555",
        },
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert CONF_TYPE2_KEY not in _schema_keys(result)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_TYPE1_KEY: "12345678"}
    )
    await hass.async_block_till_done()
    assert entry.data[CONF_INSTALLER_CODE] == ""
    assert entry.data[CONF_TYPE1_KEY] == "12345678"


def discovery_panel():
    panel = Mock(discovery_auth_failed=False, has_panel_config=True)
    panel.async_start = AsyncMock()
    panel.async_stop = AsyncMock()
    panel.discovery_ready = asyncio.Event()
    panel.zone_definitions = {9: 1}
    panel.zone_labels = {9: "Door"}
    panel.partition_enabled = {1: True}
    panel.partition_labels = {1: "Home"}
    panel.synchronization_summary.return_value = {"status": "complete"}
    return panel


async def test_discovery_waits_and_reuses_listener(hass, mock_preflight, mock_probe):
    panel = discovery_panel()
    with patch.object(config_flow, "make_coordinator", return_value=panel):
        result = await start_flow(hass)
        flow_id = result["flow_id"]
        await advance_to_confirm(hass, flow_id)
        result = await hass.config_entries.flow.async_configure(flow_id, dict(GOOD_SECRETS))
        assert result["type"] is FlowResultType.SHOW_PROGRESS
        assert not hass.config_entries.async_entries(DOMAIN)
        await asyncio.sleep(0)
        panel.async_start.assert_awaited_once()
        hass.config_entries.flow.async_abort(flow_id)
        await hass.async_block_till_done()
        panel.async_stop.assert_awaited_once()
        assert not hass.data.get(PENDING_DISCOVERY)


@pytest.mark.parametrize("error", [None, "discovery_auth", "discovery_lost", "bind_failed"])
async def test_discovery_result(hass, error):
    panel = discovery_panel()
    panel.discovery_ready.set()
    if error == "discovery_auth":
        panel.discovery_auth_failed = True
    if error == "discovery_lost":
        panel.synchronization_summary.return_value = {"status": "offline"}
    if error == "bind_failed":
        panel.async_start.side_effect = OSError()
    flow = config_flow.DscNeoItV2ConfigFlow()
    flow.hass = hass
    flow.flow_id = "test-flow"
    with patch.object(config_flow, "make_coordinator", return_value=panel):
        assert await flow._discover() == error
    flow.async_remove()
    await hass.async_block_till_done()
    panel.async_stop.assert_awaited_once()


@pytest.mark.parametrize("zones", [0, 64])
async def test_incomplete_installer_read_stops_setup(hass, zones):
    panel = discovery_panel()
    panel.installer_code = "1234"
    panel.has_panel_config = False
    panel.max_zones = zones
    panel.max_partitions = 8
    panel.discovery_ready.set()
    flow = config_flow.DscNeoItV2ConfigFlow()
    flow.hass = hass
    flow.flow_id = "test-incomplete"
    with patch.object(config_flow, "make_coordinator", return_value=panel):
        assert await flow._discover() == ("discovery_config" if zones else "discovery_dimensions")
    panel.async_stop.assert_awaited_once()
    assert not hass.data.get(PENDING_DISCOVERY)


async def test_setup_adopts_live_session_without_binding_again(hass, mock_config_entry):
    from custom_components.dsc_neo_itv2 import async_setup_entry

    panel = discovery_panel()
    panel.async_adopt = AsyncMock()
    timer = Mock()
    data = mock_config_entry.data
    key = data[CONF_INTEGRATION_ID]
    hass.data[PENDING_DISCOVERY] = {key: (dict(data), panel, timer)}
    mock_config_entry.add_to_hass(hass)
    with (
        patch.object(hass.config_entries, "async_forward_entry_setups", new_callable=AsyncMock),
        patch("custom_components.dsc_neo_itv2.async_register_websocket"),
        patch("custom_components.dsc_neo_itv2.async_register_panel", new_callable=AsyncMock),
        patch("custom_components.dsc_neo_itv2.async_remove_panel"),
    ):
        assert await async_setup_entry(hass, mock_config_entry)
    assert mock_config_entry.runtime_data is panel
    panel.async_adopt.assert_awaited_once_with(mock_config_entry.entry_id)
    panel.async_start.assert_not_awaited()
    timer.cancel.assert_called_once()
    assert not hass.data[PENDING_DISCOVERY]
