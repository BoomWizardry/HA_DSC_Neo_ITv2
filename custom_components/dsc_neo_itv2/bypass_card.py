"""One-request user PIN for the optional zone bypass dashboard card."""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import voluptuous as vol

from .bypass_policy import allows_bypass_control
from .const import CONF_ENABLE_PANEL, DEFAULT_ENABLE_PANEL, DOMAIN
from .panel import _debug_logging_on


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/zone_bypass",
    vol.Required("entity_id"): str,
    vol.Required("partition"): vol.All(int, vol.Range(min=1, max=8)),
    vol.Required("bypass"): bool,
    vol.Optional("code"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_zone_bypass(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any],
) -> None:
    """Resolve the target through HA's registry, independently of display names."""
    code = msg.get("code")
    if _debug_logging_on():
        connection.send_error(msg["id"], "debug_logging", "Turn off debug logging first.")
        return
    if code is not None and not (code.isascii() and code.isdigit() and 4 <= len(code) <= 6):
        connection.send_error(msg["id"], "invalid_code", "Enter 4 to 6 digits.")
        return
    target = er.async_get(hass).async_get(msg["entity_id"])
    if (
        target is None or target.platform != DOMAIN or target.disabled_by is not None
        or not target.config_entry_id or not target.entity_id.startswith("binary_sensor.")
    ):
        connection.send_error(msg["id"], "invalid_target", "Select an enabled DSC zone.")
        return
    entry = hass.config_entries.async_get_entry(target.config_entry_id)
    coord = getattr(entry, "runtime_data", None)
    if (
        entry is None or entry.domain != DOMAIN or coord is None
        or not entry.data.get(CONF_ENABLE_PANEL, DEFAULT_ENABLE_PANEL)
    ):
        connection.send_error(msg["id"], "unavailable", "DSC panel unavailable.")
        return
    partition = msg["partition"]
    zones = coord.zone_partition_assignment.get(partition, [])
    zone = next((z for z in zones if target.unique_id == f"{entry.entry_id}_zone_{z}"), None)
    definition = coord.zone_definitions.get(zone) if zone is not None else None
    if zone is None or not definition or not allows_bypass_control(
        definition, coord.zone_attributes_functional.get(zone),
    ):
        connection.send_error(msg["id"], "invalid_zone", "Check zone type and partition assignment.")
        return
    if code is None:
        connection.send_result(msg["id"], {"zone": zone})
        return
    try:
        await coord.async_bypass_zone(partition, zone, msg["bypass"], user_code=code)
    except (RuntimeError, OSError, ValueError):
        connection.send_error(
            msg["id"], "unconfirmed",
            "Change unconfirmed. Check the keypad, partition state and user permissions.",
        )
        return
    connection.send_result(msg["id"], {"bypassed": msg["bypass"]})
