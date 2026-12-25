"""Eligibility for Home Assistant bypass controls."""

from .zone_attributes import ZoneFunctionalAttribute
from .zone_definitions import is_24_hour_zone, is_sensor_zone


def allows_bypass_control(definition: int | None, functional: int | None) -> bool:
    """Apply HA control policy. Missing attributes retain the type-based fallback."""
    if definition is not None and (
        not is_sensor_zone(definition) or is_24_hour_zone(definition)
    ):
        return False
    return functional is None or bool(functional & ZoneFunctionalAttribute.Bypassable)
