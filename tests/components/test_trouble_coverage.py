"""Distinguish an explicit all-clear from absent trouble data."""

from unittest.mock import MagicMock, patch

from custom_components.dsc_neo_itv2.binary_sensor import (
    DscNeoTroubleAnyEntity,
    DscNeoTroubleGroupEntity,
)
from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator, TroubleState
from custom_components.dsc_neo_itv2.dsc_itv2.messages import ModuleStatusSystemTroubleStatusNew
from custom_components.dsc_neo_itv2.repairs import sync_trouble_issues


def test_group_activity_requires_a_report():
    trouble = TroubleState(groups={1: 0, 2: 0x80})
    assert trouble.is_group_active(1) is False
    assert trouble.is_group_active(2) is True
    assert trouble.is_group_active(3) is None


async def test_trouble_coverage(hass, mock_config_entry):
    entry = mock_config_entry
    coord = DscNeoCoordinator(hass, entry.entry_id, MagicMock(), "0.0.0.0", 3072)
    aggregate = DscNeoTroubleAnyEntity(coord, entry)
    battery = DscNeoTroubleGroupEntity(coord, entry, 2, "Battery Trouble")

    def report(*values):
        coord._update_system_trouble(ModuleStatusSystemTroubleStatusNew(group_bytes=values))

    assert aggregate.is_on is battery.is_on is None
    assert battery.extra_state_attributes["bitmap"] is None
    with patch.object(coord, "_send_trouble_signal") as signal, patch.object(coord, "_fire_event") as event:
        report(*bytes(12))
        signal.assert_called_once()
        assert aggregate.is_on is battery.is_on is False
        assert battery.extra_state_attributes["bitmap"] == "0x00"
        report(*bytes(12))
        signal.assert_called_once()
        event.assert_not_called()
        report(0, 1)
        assert aggregate.is_on is battery.is_on is True
        event.reset_mock()
        report(0)
        event.assert_not_called()
        assert aggregate.is_on is battery.is_on is None
        assert battery.extra_state_attributes["bits_set"] is None
        report(0, 0)
        assert battery.is_on is False
        assert aggregate.is_on is None


async def test_unreported_repairs_are_untouched(hass):
    with patch("custom_components.dsc_neo_itv2.repairs.ir.async_delete_issue") as delete:
        sync_trouble_issues(hass, "entry", set(), reported=set())
        delete.assert_not_called()
