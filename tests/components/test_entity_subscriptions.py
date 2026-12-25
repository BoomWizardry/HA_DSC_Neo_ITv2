"""Check entity subscriptions, isolation and teardown across HA platforms."""

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
import pytest

from custom_components.dsc_neo_itv2 import (
    alarm_control_panel,
    binary_sensor,
    button,
    sensor,
    switch,
)
from custom_components.dsc_neo_itv2.const import (
    SIGNAL_CONNECTION_UPDATE,
    SIGNAL_PARTITION_UPDATE,
    SIGNAL_RELOAD_UPDATE,
    SIGNAL_TROUBLE_UPDATE,
    SIGNAL_ZONE_UPDATE,
    SIGNAL_ZONES_CHANGED,
)


@pytest.mark.parametrize(
    ("factory", "args", "extra"),
    [
        (alarm_control_panel.DscNeoPartitionEntity, (1,), ("partition", "aggregate")),
        (sensor.DscNeoOpenZonesCountSensor, (1,), ("partition", "aggregate")),
        (binary_sensor.DscNeoPartitionReadyToArm, (1,), ("partition",)),
        (binary_sensor.DscNeoZoneEntity, (2,), ("zone",)),
        (switch.DscNeoZoneBypassSwitch, (2,), ("zone",)),
        (binary_sensor.DscNeoConnectionSensor, (), ()),
        (binary_sensor.DscNeoTroubleAnyEntity, (), ("trouble",)),
        (button.DscNeoReloadConfigButton, (), ("reload",)),
        (button.DscNeoCommandOutputButton, (1, 1), ()),
    ],
)
async def test_entity_subscriptions(
    hass,
    mock_config_entry,
    mock_coordinator,
    monkeypatch,
    factory,
    args,
    extra,
):
    mock_coordinator.wireless_prefixes = {}
    mock_coordinator.command_output_pgms.return_value = []
    entity = factory(mock_coordinator, mock_config_entry, *args)
    entity.hass = hass
    key = mock_config_entry.entry_id
    signals = {
        "connection": f"{SIGNAL_CONNECTION_UPDATE}_{key}",
        "partition": f"{SIGNAL_PARTITION_UPDATE}_{key}_1",
        "aggregate": f"{SIGNAL_ZONES_CHANGED}_{key}",
        "zone": f"{SIGNAL_ZONE_UPDATE}_{key}_2",
        "trouble": f"{SIGNAL_TROUBLE_UPDATE}_{key}",
        "reload": f"{SIGNAL_RELOAD_UPDATE}_{key}",
        "other_entry": f"{SIGNAL_CONNECTION_UPDATE}_other",
        "other_partition": f"{SIGNAL_PARTITION_UPDATE}_{key}_3",
        "other_zone": f"{SIGNAL_ZONE_UPDATE}_{key}_4",
    }
    writes = []

    @callback
    def record():
        writes.append(current)

    monkeypatch.setattr(entity, "async_write_ha_state", record)
    await entity.async_added_to_hass()
    for current in signals:
        async_dispatcher_send(hass, signals[current])
    assert writes == ["connection", *extra]

    entity._call_on_remove_callbacks()
    writes.clear()
    for current in signals:
        async_dispatcher_send(hass, signals[current])
    assert writes == []
