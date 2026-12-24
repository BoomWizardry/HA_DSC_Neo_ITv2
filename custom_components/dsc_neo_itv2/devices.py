"""One device per panel slot, independent of labels and partition membership."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import device_registry as dr

from .const import DOMAIN, MANUFACTURER
from .wireless_profiles import profile_from_dls_prefix

if TYPE_CHECKING:
    from .coordinator import DscNeoCoordinator


def zone_device(coord: DscNeoCoordinator, entry_id: str, number: int) -> dr.DeviceInfo:
    """Group a zone and its optional bypass switch, including shared zones."""
    zone = coord.zones.get(number)
    label = (zone.label if zone else None) or coord.zone_labels.get(number)
    profile = profile_from_dls_prefix(coord.wireless_prefixes.get(number))
    return dr.DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_zone_{number}")},
        via_device=(DOMAIN, entry_id),
        name=label or f"Zone {number}",
        model=profile.family or "Alarm zone",
    )


def partition_device(coord: DscNeoCoordinator, entry_id: str, number: int) -> dr.DeviceInfo:
    """Group arming, status, counts and command outputs for one partition."""
    part = coord.partitions.get(number)
    label = (part.label if part else None) or coord.partition_labels.get(number)
    label = label or f"Partition {number}"
    return dr.DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_partition_{number}")},
        via_device=(DOMAIN, entry_id),
        name=f"DSC Neo · {label}",
        manufacturer=MANUFACTURER,
        model="Alarm partition",
    )


def refresh_child(coord: DscNeoCoordinator, info: dr.DeviceInfo) -> None:
    """Update integration metadata only. HA owns name_by_user and area_id."""
    registry = dr.async_get(coord.hass)
    device = registry.async_get_device(identifiers=info["identifiers"])
    if device and coord.entry_id in device.config_entries and (
        device.name != info["name"] or device.model != info["model"]
    ):
        registry.async_update_device(device.id, name=info["name"], model=info["model"])
