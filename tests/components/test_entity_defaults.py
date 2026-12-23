"""Defaults for newly registered entities, independent of user overrides."""

import pytest

from custom_components.dsc_neo_itv2 import binary_sensor, sensor, switch


@pytest.mark.parametrize("entity_type", [
    binary_sensor.DscNeoTroubleGroupEntity,
    binary_sensor.DscNeoPartitionAlarmAny,
    binary_sensor.DscNeoPartitionExitDelay,
    binary_sensor.DscNeoPartitionEntryDelay,
    binary_sensor.DscNeoPartitionChimeEnabled,
    binary_sensor.DscNeoPartitionProgrammingMode,
    sensor.DscNeoConnectionStateSensor,
    sensor.DscNeoOpenZonesCountSensor,
    sensor.DscNeoBypassedZonesCountSensor,
    sensor.DscNeoPartitionFireStatusSensor,
    sensor.DscNeoPartitionBurglaryStatusSensor,
    sensor.DscNeoPartitionSystemStatusSensor,
    sensor.DscNeoPanelTimeSensor,
    switch.DscNeoZoneBypassSwitch,
])
def test_optional_entity_default(entity_type):
    entity = entity_type.__new__(entity_type)
    assert entity.entity_registry_enabled_default is False


@pytest.mark.parametrize("entity_type", [
    binary_sensor.DscNeoZoneEntity,
    binary_sensor.DscNeoConnectionSensor,
    binary_sensor.DscNeoTroubleAnyEntity,
    binary_sensor.DscNeoPartitionFireAlarm,
    binary_sensor.DscNeoPartitionBurglaryAlarm,
    binary_sensor.DscNeoPartitionFirePreAlert,
    binary_sensor.DscNeoPartitionAlarmInMemory,
    binary_sensor.DscNeoPartitionTrouble,
    binary_sensor.DscNeoPartitionReadyToArm,
    sensor.DscNeoFirmwareSensor,
])
def test_primary_entity_default(entity_type):
    entity = entity_type.__new__(entity_type)
    assert entity.entity_registry_enabled_default is True
