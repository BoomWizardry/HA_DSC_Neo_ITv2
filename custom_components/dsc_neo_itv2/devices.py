"""One device per panel slot, independent of labels and partition membership."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import device_registry as dr

from .const import DOMAIN, MANUFACTURER
from .wireless_profiles import profile_from_dls_prefix

if TYPE_CHECKING:
    from .coordinator import DscNeoCoordinator


def _parent_link(coord: DscNeoCoordinator, entry_id: str) -> dict[str, object]:
    """Use the registry ID on HA versions that support it."""
    if "via_device_id" in getattr(dr.DeviceInfo, "__annotations__", {}):
        parent_id = getattr(coord, "parent_device_id", None)
        return {"via_device_id": parent_id} if parent_id else {}
    return {"via_device": (DOMAIN, entry_id)}


def zone_device(coord: DscNeoCoordinator, entry_id: str, number: int) -> dr.DeviceInfo:
    """Group a zone and its optional bypass switch, including shared zones."""
    zone = coord.zones.get(number)
    label = (zone.label if zone else None) or coord.zone_labels.get(number)
    profile = profile_from_dls_prefix(coord.wireless_prefixes.get(number))
    return dr.DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_zone_{number}")},
        **_parent_link(coord, entry_id),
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
        **_parent_link(coord, entry_id),
        name=f"DSC Neo · {label}",
        manufacturer=MANUFACTURER,
        model="Alarm partition",
    )


def refresh_child(coord: DscNeoCoordinator, info: dr.DeviceInfo) -> None:
    """Update integration metadata only. HA owns name_by_user and area_id."""
    registry = dr.async_get(coord.hass)
    data = info.as_dict() if hasattr(info, "as_dict") else info
    lookup = getattr(registry, "async_get_device_by_identifier", None)
    if lookup is not None:
        device = lookup(next(iter(data["identifiers"])), coord.entry_id)
    else:
        device = registry.async_get_device(identifiers=data["identifiers"])
        if device is not None and coord.entry_id not in device.config_entries:
            return
    if device and (
        device.name != data["name"] or device.model != data["model"]
    ):
        registry.async_update_device(device.id, name=data["name"], model=data["model"])
