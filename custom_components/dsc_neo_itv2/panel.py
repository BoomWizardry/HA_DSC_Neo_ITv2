"""DSC Panel sidebar page (E7 phase 1c): websocket API and panel registration.

Read-only towards the panel: there is no write command. The only file
written is a snapshot (JSON of the values read, no codes) in HA's config. All commands are admin only. The
installer code is kept in memory for the websocket connection that started
the session (removed when the page closes or the connection drops); it is
never stored, logged or sent back. The Codes tab (``panel/reveal_codes``)
reads the never-read code sections only on demand, with the installer code
typed again, and keeps nothing.
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
from pathlib import Path
import re
import secrets
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import CONF_INSTALLER_CODE, DOMAIN
from .maintenance import zone_title
from .maintenance_catalog import (
    ACCESS_CODE_LENGTH,
    AREA_BY_KEY,
    AREA_TITLES,
    CODE_SECTIONS,
    FORBIDDEN_SECTIONS,
    LOCKED_AREAS,
    PAGE_AREAS,
    Setting,
    access_code_matches,
    code_text,
    hidden_keys,
    reads_for,
    settings_for,
)
from .users import (
    DEFAULT_MAX_USERS,
    UserScan,
    answered_users,
    user_answers,
    user_code_requests,
    user_code_values,
    user_title,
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

SNAPSHOT_DIR = (DOMAIN, "snapshots")  # under HA's config folder (in HA backups)
SNAPSHOT_FORMAT = "dsc_neo_itv2.snapshot/1"
# A snapshot never stores a read older than this: such areas are read again.
SNAPSHOT_MAX_AGE = _dt.timedelta(seconds=60)
# Wrong master codes before the Codes tab locks for the session.
REVEAL_MAX_FAILURES = 3
_SNAPSHOT_NAME = re.compile(r"^snapshot-\d{8}-\d{6}\.json$")

ERRORS = {
    "not_connected": "The panel is not connected.",
    "armed": "The system is armed or in exit delay: reading is blocked.",
    "no_answer": "The panel did not answer: check the installer code, and that nobody "
    "is in installer programming at the keypad.",
    "installer_code_needed": "Type the installer code (none is stored).",
    "no_session": "The session has ended. Start a new one.",
    "not_found": "The DSC integration is not loaded.",
    "bad_name": "Unknown snapshot.",
    "master_code_needed": "Type the master code as well.",
    "wrong_master_code": "The master code does not match the panel. Nothing is shown.",
    "master_code_unreadable": "The panel did not give the master code or the access code "
    "length ([041]) to the installer session, so the master code cannot be checked. "
    "Nothing is shown.",
    "reveal_locked": "Three wrong master codes: the Codes tab is locked until you start a "
    "new session.",
    "debug_logging": "Debug logging is on for the DSC integration or the websocket API: "
    "it would write the codes to Home Assistant's log. Set it back to warning first.",
}

# Loggers that would record the codes at debug level (raw panel messages, or
# the websocket result). Revealing codes is refused while any is at debug.
_CODE_LEAK_LOGGERS = (
    "custom_components.dsc_neo_itv2",
    "custom_components.dsc_neo_itv2.coordinator",
    "custom_components.dsc_neo_itv2.panel",
    "custom_components.dsc_neo_itv2.dsc_itv2",
    "custom_components.dsc_neo_itv2.dsc_itv2.session",
    "custom_components.dsc_neo_itv2.dsc_itv2.server",
    "homeassistant.components.websocket_api",
    "homeassistant.components.websocket_api.connection",
    "homeassistant.components.websocket_api.http",
    "homeassistant.components.websocket_api.http.connection",
)


def _debug_logging_on() -> bool:
    return any(logging.getLogger(name).isEnabledFor(logging.DEBUG)
               for name in _CODE_LEAK_LOGGERS)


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
    meta = AREA_BY_KEY[area]
    labels = getattr(coordinator, "zone_labels", {}) or {}
    if meta.items == "zones":
        definitions = getattr(coordinator, "zone_definitions", {}) or {}
        zones = sorted(z for z, d in definitions.items() if d)
        return [{"item": z, "title": zone_title(z, labels.get(z, ""))} for z in zones]
    if meta.items == "partitions":
        enabled = getattr(coordinator, "partition_enabled", {}) or {}
        parts = sorted(p for p, on in enabled.items() if on is True) or [1]
        return [{"item": p, "title": f"Partition {p}"} for p in parts]
    if meta.items == "keypads":
        return [{"item": 1, "title": "Keypad 1"}]
    if meta.items == "pgm":  # on-board outputs; module PGMs are not listed yet
        return [{"item": p, "title": f"PGM {p}"} for p in range(1, 5)]
    if meta.items == "none":
        return []
    if meta.items == "receivers":
        return [{"item": r, "title": f"Receiver {r}"} for r in range(1, 5)]
    if meta.items == "users":
        # Programmed users once read; before that every possible user.
        known = getattr(coordinator, "panel_users", None)
        names = getattr(coordinator, "user_labels", None)
        names = names if isinstance(names, dict) else {}
        numbers = known if isinstance(known, list) else range(1, _max_users(coordinator) + 1)
        return [{"item": u, "title": user_title(u, names.get(u, ""))} for u in numbers]
    return [{"item": 1, "title": meta.item_title or meta.title}]


def _max_users(coordinator: Any) -> int:
    value = getattr(coordinator, "max_users", 0)
    return value if isinstance(value, int) and value > 0 else DEFAULT_MAX_USERS


async def _user_answers(
    coordinator: Any, session: dict[str, Any],
) -> tuple[dict[tuple[tuple[int, ...], int], bytes], list[int] | None]:
    """Read the user menu; remember which users are programmed."""
    max_users = _max_users(coordinator)
    scan = UserScan(max_users)
    replies = await coordinator.async_read_config(session["code"], scan)
    answers, refused = user_answers(replies)
    if refused:
        _LOGGER.info("User menu reads refused by the panel: codes %s", sorted(set(refused)))
    if scan.types_answered:
        present = scan.programmed
        coordinator.panel_users = present
    else:   # no code types: show the users that answered at all
        present = answered_users(answers)
    return answers, present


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
                "icon": AREA_BY_KEY[area].icon,
                "merged_into": AREA_BY_KEY[area].merged_into,
                "lock_note": AREA_BY_KEY[area].lock_note,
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
    try:
        result = await _read_area(coordinator, session, msg["area"], msg.get("items"))
    except RuntimeError as err:
        _error(connection, msg["id"], _runtime_code(err))
        return
    connection.send_result(msg["id"], result)


async def _read_area(
    coordinator: Any, session: dict[str, Any], area: str, wanted: list[int] | None,
) -> dict[str, Any]:
    """Read one area, remember it in the session (for snapshots), return it."""
    titles = {i["item"]: i["title"] for i in _items(coordinator, area)}
    items = [i for i in (wanted if wanted is not None else titles) if i in titles]
    item_list: list[dict[str, Any]] | None = None
    if AREA_BY_KEY[area].items == "users":
        # Users are not sections: their own read-only requests (users.py).
        answers, present = await _user_answers(coordinator, session)
        if present is not None:
            items = [u for u in present if wanted is None or u in wanted]
        titles = {
            u: user_title(u, (answers.get(((-4, u), 1)) or b"").decode("utf-8", "replace"))
            for u in items
        }
        item_list = [{"item": u, "title": titles[u]} for u in items]
    else:
        reads: list[tuple[tuple[int, ...], int]] = []
        for item in items:
            for read in reads_for(area, item):
                if _is_forbidden(read[0]):  # never, whatever the catalog says
                    continue
                if read not in reads:
                    reads.append(read)
        # An area without items (nothing enrolled) needs no panel session.
        data = await coordinator.async_read_sections(session["code"], reads) if reads else []
        answers = dict(zip(reads, data, strict=False))
    result: dict[str, Any] = {}
    hidden: dict[str, list[str]] = {}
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
        # Option names that depend on another setting (PGM attributes by type).
        plain = {k: v["value"] for k, v in values.items()}
        for setting in settings_for(area):
            if setting.bits_by:
                values[setting.key]["text"] = setting.describe_in(plain[setting.key], plain)
                names = setting.bits_by[1].get(plain.get(setting.bits_by[0]))
                if names is not None:
                    values[setting.key]["names"] = {str(n): t for n, t in names.items()}
        hide = hidden_keys(area, values)
        for key in hide:
            del values[key]
        if hide:
            hidden[str(item)] = hide
        result[str(item)] = values
    read = {
        "area": area, "read_at": _dt.datetime.now(_dt.UTC).isoformat(),
        "items": result, "hidden": hidden,
    }
    if item_list is not None:
        read["item_list"] = item_list
    if wanted is None:  # a full area read is what a snapshot stores
        session.setdefault("reads", {})[area] = {**read, "titles": titles}
    return read


def _snapshot_dir(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(*SNAPSHOT_DIR))


def _write_snapshot(folder: Path, name: str, content: dict[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n",
                               encoding="utf-8")


def _list_snapshots(folder: Path) -> list[dict[str, Any]]:
    if not folder.is_dir():
        return []
    files = sorted(
        (f for f in folder.iterdir() if _SNAPSHOT_NAME.match(f.name)),
        key=lambda f: f.name, reverse=True,
    )
    return [{"name": f.name, "size": f.stat().st_size} for f in files]


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/snapshot",
    vol.Required("session_id"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_snapshot(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                      msg: dict[str, Any]) -> None:
    """Save every area to a JSON file. No codes.

    Every area must have been read in this session within the last
    ``SNAPSHOT_MAX_AGE``; areas not read, or read earlier, are read again
    first (the page reads all areas right before asking). The file goes to
    ``<config>/dsc_neo_itv2/snapshots/``, so it is part of HA backups.
    """
    session = _sessions(hass).get(msg["session_id"])
    user_id = connection.user.id if connection.user else None
    if session is None or session["user_id"] != user_id:
        _error(connection, msg["id"], "no_session")
        return
    _entry, coordinator = _coordinator(hass, session["entry_id"])
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    try:
        now_utc = _dt.datetime.now(_dt.UTC)
        for area in PAGE_AREAS:
            read = session.get("reads", {}).get(area)
            if read is None or now_utc - _dt.datetime.fromisoformat(read["read_at"]) > SNAPSHOT_MAX_AGE:
                await _read_area(coordinator, session, area, None)
    except RuntimeError as err:
        _error(connection, msg["id"], _runtime_code(err))
        return
    integration = await async_get_integration(hass, DOMAIN)
    now = dt_util.now()
    areas: dict[str, Any] = {}
    for area in PAGE_AREAS:
        read = session["reads"][area]
        by_key = {s.key: s for s in settings_for(area)}
        areas[area] = {
            "title": AREA_TITLES[area],
            "read_at": read["read_at"],
            "items": {
                item: {
                    "title": read["titles"].get(int(item), item),
                    "settings": {
                        key: {
                            "title": by_key[key].title,
                            "source": by_key[key].source,
                            "verified": by_key[key].verified,
                            **value,
                        }
                        for key, value in values.items()
                    },
                }
                | ({"hidden": read["hidden"][item]} if item in read.get("hidden", {}) else {})
                for item, values in read["items"].items()
            },
        }
    content = {
        "format": SNAPSHOT_FORMAT,
        "created_at": now.isoformat(),
        "integration_version": str(integration.version),
        "note": "Read-only copy of the panel's installer settings. Access codes are never read.",
        "areas": areas,
    }
    name = f"snapshot-{now:%Y%m%d-%H%M%S}.json"
    folder = _snapshot_dir(hass)
    await hass.async_add_executor_job(_write_snapshot, folder, name, content)
    _LOGGER.info("DSC panel snapshot saved: %s", name)
    connection.send_result(msg["id"], {
        "name": name, "folder": "/".join(SNAPSHOT_DIR),
        "snapshots": await hass.async_add_executor_job(_list_snapshots, folder),
    })


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/snapshots",
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_snapshots(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                       msg: dict[str, Any]) -> None:
    """List saved snapshots, newest first (no panel traffic)."""
    connection.send_result(msg["id"], {
        "folder": "/".join(SNAPSHOT_DIR),
        "snapshots": await hass.async_add_executor_job(_list_snapshots, _snapshot_dir(hass)),
    })


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/snapshot_get",
    vol.Required("name"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_snapshot_get(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                          msg: dict[str, Any]) -> None:
    """Return one snapshot file's text (for download). Only snapshot names."""
    name = msg["name"]
    path = _snapshot_dir(hass) / name
    if not _SNAPSHOT_NAME.match(name) or not await hass.async_add_executor_job(path.is_file):
        _error(connection, msg["id"], "bad_name")
        return
    text = await hass.async_add_executor_job(path.read_text, "utf-8")
    connection.send_result(msg["id"], {"name": name, "content": text})


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/reveal_codes",
    vol.Required("session_id"): str,
    vol.Required("code"): str,
    vol.Required("master_code"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_reveal_codes(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                          msg: dict[str, Any]) -> None:
    """Read the never-read code sections, for this answer only.

    Needs an open session of the same user and the installer code typed
    again (never the stored one): the panel checks it when it opens the
    installer session. The master code too: HA compares it with the panel's
    ``[006][002]`` read in the same session and sends nothing on a mismatch;
    three mismatches lock the Codes tab for the session. The values are only sent back: not kept in the
    session, not in snapshots, not logged. Refused while debug logging is on.
    """
    session = _sessions(hass).get(msg["session_id"])
    user_id = connection.user.id if connection.user else None
    if session is None or session["user_id"] != user_id:
        _error(connection, msg["id"], "no_session")
        return
    if session.get("reveal_failures", 0) >= REVEAL_MAX_FAILURES:
        _error(connection, msg["id"], "reveal_locked")
        return
    code = msg["code"].strip()
    master = msg["master_code"].strip()
    if not code:
        _error(connection, msg["id"], "installer_code_needed")
        return
    if not master:
        _error(connection, msg["id"], "master_code_needed")
        return
    if _debug_logging_on():
        _error(connection, msg["id"], "debug_logging")
        return
    _entry, coordinator = _coordinator(hass, session["entry_id"])
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    reads = [(c.address, 1) for c in CODE_SECTIONS]
    length_read = ((41,), 1)   # [041] access code digits, for the master check
    try:
        data = await coordinator.async_read_sections(code, [*reads, length_read])
    except RuntimeError as err:
        _error(connection, msg["id"], _runtime_code(err))
        return
    length_raw = data[-1] if len(data) > len(reads) else None
    data = data[: len(reads)]
    digits = ACCESS_CODE_LENGTH.get(length_raw[0]) if length_raw else None
    stored_master = dict(zip(reads, data, strict=False)).get(((6, 2), 1))
    if not stored_master or digits is None:
        del data
        _error(connection, msg["id"], "master_code_unreadable")
        return
    if not access_code_matches(master, stored_master, digits):
        session["reveal_failures"] = session.get("reveal_failures", 0) + 1
        _LOGGER.warning("Codes tab: wrong master code (%d of %d)",
                        session["reveal_failures"], REVEAL_MAX_FAILURES)
        del data, stored_master
        _error(connection, msg["id"], "reveal_locked"
               if session["reveal_failures"] >= REVEAL_MAX_FAILURES else "wrong_master_code")
        return
    session["reveal_failures"] = 0
    # User codes ([*][5]) only now, after both codes: a second read-only
    # session for the programmed users (known from a Users read).
    users = getattr(coordinator, "panel_users", None)
    users = users if isinstance(users, list) else []
    user_codes: dict[int, str | None] = {}
    if users:
        try:
            replies = await coordinator.async_read_config(code, user_code_requests(users))
        except RuntimeError as err:
            _error(connection, msg["id"], _runtime_code(err))
            return
        user_codes = user_code_values(users, replies)
    names = getattr(coordinator, "user_labels", None)
    names = names if isinstance(names, dict) else {}
    _LOGGER.info("Code sections revealed on the DSC Panel page (values not logged)")
    connection.send_result(msg["id"], {"codes": [
        *({"key": c.key, "title": c.title, "source": c.source, "value": code_text(c, raw)}
          for c, raw in zip(CODE_SECTIONS, data, strict=False)),
        *({"key": f"user_code_{u}", "title": f"{user_title(u, names.get(u, ''))} code",
           "source": "[*][5]", "value": value} for u, value in user_codes.items()),
    ], "users_known": bool(users)})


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
    for command in (ws_info, ws_start, ws_read, ws_snapshot, ws_snapshots,
                    ws_snapshot_get, ws_reveal_codes, ws_end):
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
