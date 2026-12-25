"""Observed DLS settings for explicit zone device prefixes.

These profiles describe one HS2064 installation. Missing fields are unverified.
Never infer enrollment from a settings reply, zone definition or loop type.
"""

from dataclasses import dataclass, replace
import hashlib
import secrets
from typing import Literal


@dataclass(frozen=True)
class WirelessProfile:
    """Wireless capabilities and default classification observed for a device family."""

    enrollment: Literal["unknown", "none", "enrolled"]
    settings: frozenset[str] = frozenset()
    option_bits: frozenset[int] = frozenset()
    family: str = ""
    icon: str = "mdi:shield-outline"
    device_class: Literal["opening", "motion", "safety"] | None = None


_UNKNOWN = WirelessProfile("unknown")
_NONE = WirelessProfile("none")
_UNMAPPED = WirelessProfile("enrolled")
_SUPERVISION = WirelessProfile("enrolled", frozenset({"wl_device_options"}), frozenset({4}))
_CONTACT = WirelessProfile(
    "enrolled", frozenset({"wl_device_options", "wl_zone_eol"}), frozenset({1, 2, 3, 4}),
)
_MOTION = WirelessProfile(
    "enrolled", frozenset({"wl_device_options", "wl_disarm_activity", "wl_event_counter"}),
    frozenset({1, 4}), "Motion detector", "mdi:motion-sensor", "motion",
)
CAMERA_SETTINGS = frozenset({"wl_image_brightness", "wl_image_contrast", "wl_camera_toggles"})
_PROFILES = {
    "000": _NONE,
    "101": replace(_CONTACT, family="Magnetic contact", icon="mdi:door-closed", device_class="opening"),
    "104": replace(_SUPERVISION, family="Magnetic contact", icon="mdi:door-closed", device_class="opening"),
    "123": _MOTION,
    "126": _MOTION,
    "140": replace(_MOTION, settings=_MOTION.settings | CAMERA_SETTINGS, family="Camera PIR", icon="mdi:camera"),
    "150": _MOTION,
    "320": replace(_SUPERVISION, family="Panic button", icon="mdi:gesture-tap-button", device_class="safety"),
}


def profile_from_dls_prefix(prefix: str | None) -> WirelessProfile:
    """Accept only a separate three-digit DLS zone prefix, never a serial."""
    if not isinstance(prefix, str) or len(prefix) != 3 or not prefix.isascii() or not prefix.isdigit():
        return _UNKNOWN
    return _PROFILES.get(prefix, _UNMAPPED)


def decode_wireless_prefix(record: bytes | None) -> str | None:
    """Extract the DLS family from a matched [804][000][zone] reply.

    Only an entirely empty slot confirms no enrollment. The remaining bytes
    of a populated slot are opaque and are never retained by this decoder.
    """
    if not isinstance(record, bytes) or len(record) != 8:
        return None
    if record == bytes(8):
        return "000"
    prefix = int.from_bytes(record[:2], "little")
    if not 1 <= prefix <= 999:
        return None
    return f"{prefix:03d}"


def enrollment_fingerprint(record: bytes, previous: str | None) -> str:
    """Compare validated records only within one slot, including confirmed empty slots."""
    # A random salt per slot prevents linking identical records across caches.
    # Keep it with the digest so the next refresh can reproduce the comparison.
    salt = bytes.fromhex(previous[:32]) if previous else secrets.token_bytes(16)
    return salt.hex() + hashlib.sha256(salt + record).hexdigest()
