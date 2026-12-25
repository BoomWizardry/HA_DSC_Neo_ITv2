"""Eligibility for Home Assistant bypass controls."""

from .zone_attributes import ZoneFunctionalAttribute
from .zone_definitions import is_24_hour_zone, is_keyswitch


def allows_bypass_control(definition: int | None, functional: int | None) -> bool:
    """Apply HA control policy. Missing attributes retain the type-based fallback."""
    if definition is not None and (
        definition == 0 or is_keyswitch(definition) or is_24_hour_zone(definition)
    ):
        return False
    return functional is None or bool(functional & ZoneFunctionalAttribute.Bypassable)
