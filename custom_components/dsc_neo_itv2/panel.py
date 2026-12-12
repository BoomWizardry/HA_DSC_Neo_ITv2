"""DSC Panel sidebar page (E7 phase 1c): websocket API and panel registration.

Read-only: there is no write command. All commands are admin only. The
installer code is kept in memory for the websocket connection that started
the session (removed when the page closes or the connection drops); it is
never stored, logged or sent back.
"""
from __future__ import annotations

import datetime as _dt
import logging
from pathlib import Path
import secrets
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
import voluptuous as vol

from .const import CONF_INSTALLER_CODE, DOMAIN
from .maintenance import zone_title
from .maintenance_catalog import (
    FORBIDDEN_SECTIONS,
    LOCKED_AREAS,
    PAGE_AREAS,
    Setting,
    reads_for,
    settings_for,
)

_LOGGER = logging.getLogger(__name__)

PANEL_URL_PATH = "dsc-panel"
PANEL_COMPONENT = "dsc-neo-panel"
PANEL_TITLE = "DSC Panel"
PANEL_ICON = "mdi:shield-home"
STATIC_URL = f"/{DOMAIN}_frontend"
FRONTEND_DIR = Path(__file__).parent / "frontend"
FRONTEND_FILE = "dsc-panel.js"

_DATA_SESSIONS = f"{DOMAIN}_panel_sessions"
_DATA_WS = f"{DOMAIN}_panel_ws"
_DATA_STATIC = f"{DOMAIN}_panel_static"
_DATA_PANEL = f"{DOMAIN}_panel_registered"

AREA_TITLES = {
    "zones": "Zones",
    "wireless": "Wireless devices",
    "keypads": "Keypads",
    "times": "System times",
    "communicator": "Communicator",
}
ERRORS = {
    "not_connected": "The panel is not connected.",
    "armed": "The system is armed or in exit delay: reading is blocked.",
    "no_answer": "The panel did not answer: check the installer code, and that nobody "
    "is in installer programming at the keypad.",
    "installer_code_needed": "Type the installer code (none is stored).",
    "no_session": "The session has ended. Start a new one.",
    "not_found": "The DSC integration is not loaded.",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _coordinator(hass: HomeAssistant, entry_id: str | None) -> tuple[Any, Any]:
    entries = [
        e for e in hass.config_entries.async_entries(DOMAIN)
        if getattr(e, "runtime_data", None) is not None
    ]
    if entry_id:
        entries = [e for e in entries if e.entry_id == entry_id]
    if not entries:
        return None, None
    return entries[0], entries[0].runtime_data


def _armed(coordinator: Any) -> bool:
    partitions = getattr(coordinator, "partitions", {}) or {}
    return any(
        getattr(p, "is_armed", False) or getattr(p, "is_exit_delay", False)
        for p in partitions.values()
    )


def _items(coordinator: Any, area: str) -> list[dict[str, Any]]:
    labels = getattr(coordinator, "zone_labels", {}) or {}
    if area in ("zones", "wireless"):
        definitions = getattr(coordinator, "zone_definitions", {}) or {}
        zones = sorted(z for z, d in definitions.items() if d)
        return [{"item": z, "title": zone_title(z, labels.get(z, ""))} for z in zones]
    if area == "times":
        enabled = getattr(coordinator, "partition_enabled", {}) or {}
        parts = sorted(p for p, on in enabled.items() if on is True) or [1]
        return [{"item": p, "title": f"Partition {p}"} for p in parts]
    if area == "keypads":
        return [{"item": 1, "title": "Keypad 1"}]
    return [{"item": 1, "title": "TL280"}]


def _setting_info(setting: Setting) -> dict[str, Any]:
    info: dict[str, Any] = {
        "key": setting.key,
        "title": setting.title,
        "kind": setting.kind,
        "verified": setting.verified,
        "source": setting.source,
        "help": setting.help,
        "locked": setting.area in LOCKED_AREAS,
    }
    if setting.kind == "choice":
        assert setting.choices is not None
        info["choices"] = [
            {"value": v, "label": setting.describe(v)} for v in sorted(setting.choices)
        ]
    elif setting.kind == "bits":
        assert setting.bits is not None
        info["bits"] = [{"value": n, "label": name} for n, name in setting.bits.items()]
    elif setting.kind == "number":
        info.update(minimum=setting.minimum, maximum=setting.maximum, unit=setting.unit)
    return info


def _is_forbidden(address: tuple[int, ...]) -> bool:
    return any(address[: len(f)] == f for f in FORBIDDEN_SECTIONS)


def _sessions(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    return hass.data.setdefault(_DATA_SESSIONS, {})


def _error(connection: websocket_api.ActiveConnection, msg_id: int, code: str) -> None:
    connection.send_error(msg_id, code, ERRORS.get(code, ERRORS["no_answer"]))


def _runtime_code(err: RuntimeError) -> str:
    return str(err) if str(err) in ("not_connected", "armed") else "no_answer"


# ---------------------------------------------------------------------------
# Websocket commands
# ---------------------------------------------------------------------------


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/info",
    vol.Optional("entry_id"): str,
})
@websocket_api.require_admin
@callback
def ws_info(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
            msg: dict[str, Any]) -> None:
    """Areas, items and settings (no panel traffic) plus the live state."""
    entry, coordinator = _coordinator(hass, msg.get("entry_id"))
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    connection.send_result(msg["id"], {
        "entry_id": entry.entry_id,
        "title": entry.title,
        "connection_state": getattr(coordinator, "connection_state", "unknown"),
        "armed": _armed(coordinator),
        "has_stored_code": bool(entry.data.get(CONF_INSTALLER_CODE)),
        "areas": [
            {
                "area": area,
                "title": AREA_TITLES[area],
                "locked": area in LOCKED_AREAS,
                "items": _items(coordinator, area),
                "settings": [_setting_info(s) for s in settings_for(area)],
            }
            for area in PAGE_AREAS
        ],
    })


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/start",
    vol.Optional("entry_id"): str,
    vol.Optional("code"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_start(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                   msg: dict[str, Any]) -> None:
    """Check the installer code with one read and open a read-only session."""
    entry, coordinator = _coordinator(hass, msg.get("entry_id"))
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    code = (msg.get("code") or "").strip() or entry.data.get(CONF_INSTALLER_CODE) or ""
    if not code:
        _error(connection, msg["id"], "installer_code_needed")
        return
    try:
        await coordinator.async_read_sections(code, [])
    except RuntimeError as err:
        _error(connection, msg["id"], _runtime_code(err))
        return
    session_id = secrets.token_urlsafe(16)
    sessions = _sessions(hass)
    sessions[session_id] = {
        "entry_id": entry.entry_id,
        "code": code,
        "user_id": connection.user.id if connection.user else None,
    }

    @callback
    def _end() -> None:
        sessions.pop(session_id, None)

    # Ends with the page: called when the websocket connection closes.
    connection.subscriptions[msg["id"]] = _end
    connection.send_result(msg["id"], {"session_id": session_id})


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/read",
    vol.Required("session_id"): str,
    vol.Required("area"): vol.In(PAGE_AREAS),
    vol.Optional("items"): [vol.Coerce(int)],
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_read(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                  msg: dict[str, Any]) -> None:
    """Read one area (all or some items) and return decoded values."""
    session = _sessions(hass).get(msg["session_id"])
    user_id = connection.user.id if connection.user else None
    if session is None or session["user_id"] != user_id:
        _error(connection, msg["id"], "no_session")
        return
    _entry, coordinator = _coordinator(hass, session["entry_id"])
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    area = msg["area"]
    known = [i["item"] for i in _items(coordinator, area)]
    items = [i for i in msg.get("items", known) if i in known]
    reads: list[tuple[tuple[int, ...], int]] = []
    for item in items:
        for read in reads_for(area, item):
            if _is_forbidden(read[0]):  # never, whatever the catalog says
                continue
            if read not in reads:
                reads.append(read)
    try:
        data = await coordinator.async_read_sections(session["code"], reads)
    except RuntimeError as err:
        _error(connection, msg["id"], _runtime_code(err))
        return
    answers = dict(zip(reads, data, strict=False))
    result: dict[str, Any] = {}
    for item in items:
        values: dict[str, Any] = {}
        for setting in settings_for(area):
            raw = answers.get(setting.read(item))
            value = setting.decode(raw)
            values[setting.key] = {
                "value": value,
                "text": setting.describe(value),
                "raw": raw.hex(" ") if raw else None,
            }
        result[str(item)] = values
    connection.send_result(msg["id"], {
        "area": area,
        "read_at": _dt.datetime.now(_dt.UTC).isoformat(),
        "items": result,
    })


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/end",
    vol.Required("session_id"): str,
})
@websocket_api.require_admin
@callback
def ws_end(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
           msg: dict[str, Any]) -> None:
    _sessions(hass).pop(msg["session_id"], None)
    connection.send_result(msg["id"], {})


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    """Register the commands once per Home Assistant run."""
    if hass.data.get(_DATA_WS):
        return
    for command in (ws_info, ws_start, ws_read, ws_end):
        websocket_api.async_register_command(hass, command)
    hass.data[_DATA_WS] = True


# ---------------------------------------------------------------------------
# Sidebar panel
# ---------------------------------------------------------------------------


async def async_register_panel(hass: HomeAssistant) -> None:
    """Add the admin-only sidebar page (skipped when the frontend is not loaded)."""
    if "frontend" not in hass.config.components or hass.data.get(_DATA_PANEL):
        return
    from homeassistant.components import panel_custom
    from homeassistant.components.http import StaticPathConfig

    if not hass.data.get(_DATA_STATIC):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(FRONTEND_DIR), False)]
        )
        hass.data[_DATA_STATIC] = True
    stamp = int((FRONTEND_DIR / FRONTEND_FILE).stat().st_mtime)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_COMPONENT,
        sidebar_title=PANEL_TITLE,
        sidebar_icon=PANEL_ICON,
        module_url=f"{STATIC_URL}/{FRONTEND_FILE}?v={stamp}",
        require_admin=True,
        config={},
    )
    hass.data[_DATA_PANEL] = True


@callback
def async_remove_panel(hass: HomeAssistant) -> None:
    """Remove the sidebar page and end all sessions (last entry unloaded)."""
    _sessions(hass).clear()
    if not hass.data.pop(_DATA_PANEL, False):
        return
    from homeassistant.components import frontend

    frontend.async_remove_panel(hass, PANEL_URL_PATH)
