"""Panel labels can change without altering zone identity or classification."""

from types import SimpleNamespace

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
import pytest

from custom_components.dsc_neo_itv2.binary_sensor import DscNeoZoneEntity, _resolve_device_class
from custom_components.dsc_neo_itv2.coordinator import ZoneState
from custom_components.dsc_neo_itv2.devices import zone_device
from custom_components.dsc_neo_itv2.zone_definitions import ZoneDefinition


@pytest.mark.parametrize(("definition", "prefix", "expected"), [
    (8, "101", "smoke"), (ZoneDefinition.CO24Hour, "140", "carbon_monoxide"),
    (42, "101", "safety"), (1, "320", "safety"),
    (1, "123", "motion"), (3, "126", "motion"), (12, "140", "motion"),
    (5, "150", "motion"), (5, "101", "opening"), (4, "104", "opening"),
    (4, None, "motion"), (5, "000", "motion"), (10, "987", "motion"),
    (12, "000", "opening"), (None, None, "opening"), (3, "987", "opening"),
])
def test_zone_class_precedence(definition, prefix, expected):
    assert _resolve_device_class(definition, prefix) is BinarySensorDeviceClass(expected)


@pytest.fixture
def zone_entity():
    coordinator = SimpleNamespace(
        has_zone_snapshot=lambda number: False,
        zones={12: ZoneState(number=12, label="Front door")},
        zone_definitions={12: 1}, zone_labels={}, wireless_prefixes={}, enrollment_changed={}, panel_device_info={},
    )
    entity = DscNeoZoneEntity(coordinator, SimpleNamespace(entry_id="panel"), 12)
    return entity, coordinator


@pytest.mark.parametrize("label", ["Smoke", "Garage door", "Motion", "Détecteur", None])
def test_rename_only_changes_display_name(zone_entity, label):
    entity, coordinator = zone_entity
    info = entity.device_info
    assert (info.name if hasattr(info, "as_dict") else info["name"]) == "Front door"
    assert entity.name is None
    coordinator.zones[12].label = label
    assert zone_device(coordinator, "panel", 12)["name"] == (label or "Zone 12")
    assert entity.extra_state_attributes["label"] == label
    assert entity.unique_id == "panel_zone_12"
    assert entity.entity_id == "binary_sensor.dsc_neo_zone_012"
    assert entity.device_class is BinarySensorDeviceClass.OPENING


def test_profile_refresh_preserves_identity(zone_entity):
    entity, coordinator = zone_entity
    for prefix, enrollment, family, expected in (
        (None, "unknown", None, "opening"),
        ("000", "none", None, "opening"),
        ("987", "enrolled", None, "opening"),
        ("140", "enrolled", "Camera PIR", "motion"),
        ("101", "enrolled", "Magnetic contact", "opening"),
    ):
        coordinator.wireless_prefixes = {12: prefix} if prefix else {}
        attrs = entity.extra_state_attributes
        assert attrs["wireless_enrollment"] == enrollment
        assert attrs["wireless_family"] == family
        assert attrs["wireless_prefix"] == (prefix if enrollment == "enrolled" else None)
        assert entity.device_class is BinarySensorDeviceClass(expected)
        assert entity.unique_id == "panel_zone_12"


@pytest.mark.parametrize(("raw", "delinquent", "memory"), [
    (0, False, False), (0x10, True, False), (0x40, False, True), (0xFF, True, True),
])
def test_zone_status_attributes(zone_entity, raw, delinquent, memory):
    entity, coordinator = zone_entity
    coordinator.zones[12].raw_status = raw
    assert entity.extra_state_attributes["is_delinquent"] is None
    assert entity.extra_state_attributes["is_alarm_in_memory"] is None
    coordinator.has_zone_snapshot = lambda number: number == 12
    assert entity.extra_state_attributes["is_delinquent"] is delinquent
    assert entity.extra_state_attributes["is_alarm_in_memory"] is memory
