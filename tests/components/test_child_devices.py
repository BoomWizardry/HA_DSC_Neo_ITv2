"""HA registry upgrade and child-device isolation with no live sockets."""

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.dsc_neo_itv2.const import CONN_STATE_CONNECTED, DOMAIN
from custom_components.dsc_neo_itv2.coordinator import DscNeoCoordinator
from custom_components.dsc_neo_itv2.devices import partition_device, zone_device
from custom_components.dsc_neo_itv2.dsc_itv2.messages import (
    ModuleZoneStatus,
    NotificationLabelText,
    decode_message,
)
from custom_components.dsc_neo_itv2.dsc_itv2.session import Notification


async def _start(coord):
    coord.has_panel_config = True
    coord.zone_definitions = {12: 1}
    coord.wireless_prefixes = {12: "101"}
    coord.zone_labels = {12: "Front door"}
    coord.partition_enabled = {1: True, 2: True}
    coord.partition_labels = {1: "Home", 2: "Office"}
    coord.zone_partition_assignment = {1: [12], 2: [12]}
    coord._touch_zone(12)
    coord._touch_partition(1)
    coord._touch_partition(2)


async def test_existing_zone_moves_with_same_id(hass, mock_config_entry, monkeypatch):
    monkeypatch.setattr(DscNeoCoordinator, "async_start", _start)
    entry = mock_config_entry
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    entities = er.async_get(hass)
    parent = devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, entry.entry_id)}, name="DSC Neo",
    )
    old = entities.async_get_or_create(
        "binary_sensor", DOMAIN, f"{entry.entry_id}_zone_12",
        suggested_object_id="existing_contact", config_entry=entry, device_id=parent.id,
    )
    entities.async_update_entity(old.entity_id, name="Patio")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coord = entry.runtime_data
    assert coord.parent_device_id == parent.id
    info = zone_device(coord, entry.entry_id, 12)
    data = info.as_dict() if hasattr(info, "as_dict") else info
    if "via_device_id" in getattr(dr.DeviceInfo, "__annotations__", {}):
        assert data["via_device_id"] == parent.id
        assert not data.get("via_device")
    zone = devices.async_get_device(identifiers=data["identifiers"])
    assert zone.via_device_id == parent.id
    assert zone.name == "Front door"
    assert zone.model == "Magnetic contact"
    assert entities.async_get(old.entity_id).device_id == zone.id
    assert entities.async_get(old.entity_id).name == "Patio"
    bypass = entities.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_zone_12_bypass")
    assert entities.async_get(bypass).device_id == zone.id
    for number in (1, 2):
        info = partition_device(coord, entry.entry_id, number)
        data = info.as_dict() if hasattr(info, "as_dict") else info
        part = devices.async_get_device(identifiers=data["identifiers"])
        assert part.via_device_id == parent.id
        assert part.name == data["name"]
        uid = f"{entry.entry_id}_partition_{number}"
        for domain, suffix in (("alarm_control_panel", ""), ("binary_sensor", "_ready"),
                               ("sensor", "_open_zones")):
            key = entities.async_get_entity_id(domain, DOMAIN, uid + suffix)
            assert entities.async_get(key).device_id == part.id
    devices.async_update_device(zone.id, name_by_user="Bedroom contact")
    coord.has_panel_config = False  # Skip the delayed disk save in this test.
    coord._update_labels(NotificationLabelText(collection=0xD1, start=12, end=12, labels=("Door",)))
    updated = devices.async_get(zone.id)
    assert updated.name == "Door"
    assert updated.name_by_user == "Bedroom contact"
    assert entities.async_get(old.entity_id).device_id == zone.id


async def test_duplicate_slots_on_two_panels(hass, mock_config_entry, monkeypatch):
    monkeypatch.setattr(DscNeoCoordinator, "async_start", _start)
    other = MockConfigEntry(
        domain=DOMAIN, title=mock_config_entry.title, unique_id="987654321098",
        data={**mock_config_entry.data, "port": 3073, "integration_id": "987654321098"},
    )
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    ids = set()
    for entry in (mock_config_entry, other):
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        parent = devices.async_get_device(identifiers={(DOMAIN, entry.entry_id)})
        key = entities.async_get_entity_id("binary_sensor", DOMAIN, f"{entry.entry_id}_zone_12")
        child = devices.async_get(entities.async_get(key).device_id)
        assert child.via_device_id == parent.id
        assert len(dr.async_entries_for_config_entry(devices, entry.entry_id)) == 4
        ids.add(key)
    assert len(ids) == 2


async def test_zone_diagnostics_follow_reports(hass, mock_config_entry, monkeypatch):
    monkeypatch.setattr(DscNeoCoordinator, "async_start", _start)
    entry = mock_config_entry
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coord = entry.runtime_data
    registry = er.async_get(hass)

    def lookup(suffix):
        return registry.async_get_entity_id("binary_sensor", DOMAIN, f"{entry.entry_id}_zone_12{suffix}")

    primary = lookup("")
    tamper = lookup("_tamper")
    battery = lookup("_low_battery")
    for key in (tamper, battery):
        assert registry.async_get(key).device_id == registry.async_get(primary).device_id
        assert hass.states.get(key).state == "unavailable"
    coord._update_connection_state(CONN_STATE_CONNECTED)
    await hass.async_block_till_done()
    assert hass.states.get(tamper).state == hass.states.get(battery).state == "unknown"
    body = bytes.fromhex("01010103010c01")
    coord._handle_notification(Notification(
        command=0x0823, command_name="detail", body=body, decoded=decode_message(0x0823, body),
    ))
    await hass.async_block_till_done()
    assert hass.states.get(battery).state == "on"
    assert hass.states.get(tamper).state == "unknown"
    assert hass.states.get(primary).attributes["is_tamper"] is None
    coord._update_zones(ModuleZoneStatus(12, 1, 1, b"\x02"))
    await hass.async_block_till_done()
    assert hass.states.get(battery).state == "off"
    assert hass.states.get(tamper).state == "on"
    coord.wireless_prefixes[12] = "000"
    coord._send_zone_signal(12)
    await hass.async_block_till_done()
    assert hass.states.get(tamper).state == hass.states.get(battery).state == "unavailable"
