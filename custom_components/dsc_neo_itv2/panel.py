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

import asyncio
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

from .catalog_more import MODULE_SLOTS
from .const import (
    CONF_ENABLE_PANEL,
    CONF_INSTALLER_CODE,
    CONF_PORT,
    DEFAULT_ENABLE_PANEL,
    DEFAULT_PORT,
    DOMAIN,
)
from .dsc_itv2.enums import ProgrammingMode
from .dsc_itv2.messages import TROUBLE_GROUP_LABELS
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
    reads_for,
    settings_for,
)
from .probe import probe_steps, reply_record, status_detail_requests
from .secure_box import WrongCodes, open_box, seal
from .user_menus import schedule_answers, schedule_requests
from .users import (
    DEFAULT_MAX_USERS,
    UserScan,
    user_answers,
    user_code_requests,
    user_code_values,
    user_title,
)
from .wireless_profiles import CAMERA_SETTINGS, profile_from_dls_prefix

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
# A full read of every area takes about 2.5 minutes since phase 1d, so a
# 60-second window made every snapshot read its first areas twice (seen
# 2026-12-12); 5 minutes still means "read right before saving".
SNAPSHOT_MAX_AGE = _dt.timedelta(minutes=5)
# A page-sent ``since`` older than this is not trusted (stale tab, wrong clock).
SNAPSHOT_SINCE_LIMIT = _dt.timedelta(minutes=30)
# Pause before retrying a user menu read the panel refused with code 16.
USERS_RETRY_PAUSE = 2.0
# Areas read only with the master code: never re-read for a snapshot.
# Read in a user menu with the master code (own tab form, not in snapshot re-reads).
MASTER_CODE_AREAS = ("users", "user_schedules")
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
    "master_code_for_users": "Type the master code: the panel shows its user menu only "
    "with the master code (as the keypad's [*][5]).",
    "users_refused": "The panel did not open its user menu: check the master code. Nothing "
    "was read or changed.",
    "user_functions_refused": "The panel did not open its user functions menu ([*][6]). "
    "Nothing was read or changed.",
    "master_code_rejected": "The panel rejected the master code (invalid access code). Check "
    "it and try again; repeated wrong codes can lock the keypad. Nothing was read or changed.",
    "not_secure": "This snapshot has no secure values.",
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


def _panel_entries(hass: HomeAssistant) -> list[Any]:
    return [
        e for e in hass.config_entries.async_entries(DOMAIN)
        if getattr(e, "runtime_data", None) is not None
        and e.data.get(CONF_ENABLE_PANEL, DEFAULT_ENABLE_PANEL)
    ]


def _coordinator(hass: HomeAssistant, entry_id: str | None) -> tuple[Any, Any]:
    entries = _panel_entries(hass)
    if entry_id is not None:
        entries = [e for e in entries if e.entry_id == entry_id]
    if len(entries) != 1:
        return None, None
    return entries[0], entries[0].runtime_data


def _armed(coordinator: Any) -> bool:
    partitions = getattr(coordinator, "partitions", {}) or {}
    return any(
        getattr(p, "is_armed", False) or getattr(p, "is_exit_delay", False)
        for p in partitions.values()
    )


def _zone_device(coordinator: Any, zone: int) -> dict[str, Any]:
    prefixes = getattr(coordinator, "wireless_prefixes", {})
    prefix = prefixes.get(zone) if isinstance(prefixes, dict) else None
    profile = profile_from_dls_prefix(prefix)
    if profile.enrollment == "unknown":
        return {}
    return {"device": {
        "prefix": prefix, "enrollment": profile.enrollment, "family": profile.family,
        "icon": profile.icon, "settings": sorted(profile.settings),
        "option_bits": sorted(profile.option_bits),
    }}


def _items(coordinator: Any, area: str) -> list[dict[str, Any]]:
    meta = AREA_BY_KEY[area]
    labels = getattr(coordinator, "zone_labels", {}) or {}
    if meta.items == "zones":
        definitions = getattr(coordinator, "zone_definitions", {}) or {}
        zones = sorted(z for z, d in definitions.items() if d)
        return [
            {"item": z, "title": zone_title(z, labels.get(z, "")),
             **(_zone_device(coordinator, z) if area == "zones" else {})}
            for z in zones
        ]
    if meta.items == "partitions":
        enabled = getattr(coordinator, "partition_enabled", {}) or {}
        parts = sorted(p for p, on in enabled.items() if on is True) or [1]
        return [{"item": p, "title": f"Partition {p}"} for p in parts]
    present = getattr(coordinator, "modules_present", None)
    present = present if isinstance(present, list) else None
    if meta.items == "keypads":
        # Keypads enrolled per the last Modules read ([900][001]-[016]).
        keypads = [m for m in present or [] if 1 <= m <= 16] or [1]
        return [{"item": k, "title": f"Keypad {k}"} for k in keypads]
    if meta.items == "schedules":
        return [{"item": s, "title": f"Schedule {s}"} for s in range(1, 5)]
    if meta.items == "holidays":
        return [{"item": g, "title": f"Holiday group {g}"} for g in range(1, 5)]
    if meta.items == "modules":
        slots = dict(MODULE_SLOTS)
        numbers = present if present is not None else list(slots)
        return [{"item": m, "title": slots.get(m, f"Module {m}")} for m in numbers]
    if meta.items == "pgm":  # on-board outputs; module PGMs are not listed yet
        return [{"item": p, "title": f"PGM {p}"} for p in range(1, 5)]
    if meta.items == "none":
        return []
    if meta.items == "receivers":
        return [{"item": r, "title": f"Receiver {r}"} for r in range(1, 5)]
    if meta.items == "users":
        # Programmed users from the last Users read (needs the master code).
        known = getattr(coordinator, "panel_users", None)
        names = getattr(coordinator, "user_labels", None)
        names = names if isinstance(names, dict) else {}
        numbers = known if isinstance(known, list) else []
        return [{"item": u, "title": user_title(u, names.get(u, ""))} for u in numbers]
    return [{"item": 1, "title": meta.item_title or meta.title}]


def _max_users(coordinator: Any) -> int:
    value = getattr(coordinator, "max_users", 0)
    return value if isinstance(value, int) and value > 0 else DEFAULT_MAX_USERS


async def _user_answers(
    coordinator: Any, master_code: str,
) -> tuple[dict[tuple[tuple[int, ...], int], bytes], list[int]]:
    """Read the user menu with the master code; remember the programmed users.

    The panel answers these reads only in access code programming (the
    keypad's [*][5], master code); in an installer session it refuses them
    with code 16 (seen 2026-12-12). Code 16 right after another session is
    the panel still leaving it: one retry after a pause.
    """
    max_users = _max_users(coordinator)
    for attempt in (1, 2):
        scan = UserScan(max_users)
        replies = await coordinator.async_read_config(
            master_code, scan, mode=ProgrammingMode.AccessCodeProgramming)
        if scan.types_answered or attempt == 2 or not replies or replies[0] != 16:
            break
        await asyncio.sleep(USERS_RETRY_PAUSE)
    answers, refused = user_answers(replies)
    if not scan.types_answered:
        _LOGGER.warning("User menu refused by the panel (codes %s)", sorted(set(refused)))
        raise RuntimeError(_refusal(coordinator, "users_refused"))
    if refused:
        _LOGGER.info("Some user menu reads refused by the panel: codes %s",
                     sorted(set(refused)))
    coordinator.panel_users = scan.programmed
    return answers, scan.programmed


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


def _refusal(coordinator: Any, default: str) -> str:
    """``master_code_rejected`` when the panel answered the session entry
    with code 17 (InvalidAccessCode, seen 2026-12-12), else ``default``."""
    codes = getattr(coordinator, "_last_session_codes", None)
    return "master_code_rejected" if isinstance(codes, list) and 17 in codes else default


def _runtime_code(err: RuntimeError) -> str:
    known = ("not_connected", "armed", "users_refused", "master_code_for_users",
             "user_functions_refused", "master_code_rejected")
    return str(err) if str(err) in known else "no_answer"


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
    panels = [
        {"entry_id": e.entry_id, "title": e.title, "port": e.data.get(CONF_PORT, DEFAULT_PORT)}
        for e in _panel_entries(hass)
    ]
    if "entry_id" not in msg and len(panels) > 1:
        connection.send_result(msg["id"], {"panels": panels})
        return
    entry, coordinator = _coordinator(hass, msg.get("entry_id"))
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    connection.send_result(msg["id"], {
        "entry_id": entry.entry_id,
        "panels": panels,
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
    master_code: str | None = None,
) -> dict[str, Any]:
    """Read one area, remember it in the session (for snapshots), return it."""
    titles = {i["item"]: i["title"] for i in _items(coordinator, area)}
    items = [i for i in (wanted if wanted is not None else titles) if i in titles]
    item_list: list[dict[str, Any]] | None = None
    wireless_meta: dict[tuple[int, ...], dict[str, int | None]] = {}
    devices = {
        z: _zone_device(coordinator, z).get("device") for z in items
    } if area == "wireless" else {}
    if area == "user_schedules":
        # [*][6] user functions with the master code (user_menus.py).
        if not master_code:
            raise RuntimeError("master_code_for_users")
        planned = schedule_requests(items)
        replies = await coordinator.async_read_config(
            master_code, [(req, reply) for _read, req, reply in planned],
            mode=ProgrammingMode.UserFunctionProgramming)
        answers, refused = schedule_answers(planned, replies)
        if not answers:
            _LOGGER.warning("User functions menu refused by the panel (codes %s)",
                            sorted(set(refused)))
            raise RuntimeError(_refusal(coordinator, "user_functions_refused"))
    elif AREA_BY_KEY[area].items == "users":
        # Users are not sections: their own read-only requests (users.py),
        # in the panel's user menu, which needs the master code.
        if not master_code:
            raise RuntimeError("master_code_for_users")
        answers, present = await _user_answers(coordinator, master_code)
        items = [u for u in present if wanted is None or u in wanted]
        titles = {
            u: user_title(u, (answers.get(((-4, u), 1)) or b"").decode("utf-8", "replace"))
            for u in items
        }
        item_list = [{"item": u, "title": titles[u]} for u in items]
    else:
        reads: list[tuple[tuple[int, ...], int]] = []
        for item in items:
            device = devices.get(item)
            requested = reads_for(area, item) if device is None else [
                setting.read(item) for setting in settings_for(area)
                if setting.key in device["settings"]
            ]
            for read in requested:
                if _is_forbidden(read[0]):  # never, whatever the catalog says
                    continue
                if read not in reads:
                    reads.append(read)
        # An area without items (nothing enrolled) needs no panel session.
        if area == "wireless":
            data = await coordinator.async_read_sections(
                session["code"], reads, wireless_meta=wireless_meta,
            ) if reads else []
        else:
            data = await coordinator.async_read_sections(session["code"], reads) if reads else []
        answers = dict(zip(reads, data, strict=False))
        if AREA_BY_KEY[area].items == "modules" and wanted is None:
            # A slot that answers is an enrolled module; keypads follow it.
            items = [m for m in items if answers.get(((900, m), 1))]
            coordinator.modules_present = items
            titles = {m: titles[m] for m in items}
            item_list = [{"item": m, "title": titles[m]} for m in items]
    result: dict[str, Any] = {}
    for item in items:
        values: dict[str, Any] = {}
        for setting in settings_for(area):
            device = devices.get(item)
            if device is None and setting.key in CAMERA_SETTINGS:
                continue
            if device is not None and setting.key not in device["settings"]:
                continue
            raw = answers.get(setting.read(item))
            value = setting.decode(raw)
            if setting.key in CAMERA_SETTINGS and raw is not None and len(raw) != setting.size:
                value = None
            if device is not None and setting.key == "wl_device_options" and value is not None:
                value = [bit for bit in value if bit in device["option_bits"]]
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
        # Wireless option bytes alone cannot identify the device or enrollment.
        result[str(item)] = values
    read = {
        "area": area, "read_at": _dt.datetime.now(_dt.UTC).isoformat(),
        "items": result, "hidden": {},
    }
    if item_list is not None:
        read["item_list"] = item_list
    if wanted is None:  # a full area read is what a snapshot stores
        session.setdefault("reads", {})[area] = {**read, "titles": titles}
    if wireless_meta:
        # Keep response metadata in the live sidebar only, outside saved snapshots.
        live = {key: fields.copy() for key, fields in result.items()}
        for item in items:
            for setting in settings_for(area):
                meta = wireless_meta.get(setting.read(item)[0])
                if meta is not None and setting.key in live[str(item)]:
                    fields = live[str(item)]
                    fields[setting.key] = {**fields[setting.key], "response": meta}
        return {**read, "items": live}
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
    return [{"name": f.name, "size": f.stat().st_size,
             "secure": '"secure": {' in f.read_text("utf-8")} for f in files]


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/snapshot",
    vol.Required("session_id"): str,
    # When the page started its fresh read of every area (ISO time): reads
    # from then on count as fresh however long the run took.
    vol.Optional("since"): str,
    vol.Optional("secure", default=False): bool,
    vol.Optional("code", default=""): str,
    vol.Optional("master_code", default=""): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_snapshot(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                      msg: dict[str, Any]) -> None:
    """Save every area to a JSON file. Codes only encrypted, when asked.

    ``secure``: also the Codes tab values (installer code typed again and
    master code, same checks as the Codes tab; Users read fresh with the
    master code), encrypted with a key from both codes (secure_box.py).
    Neither code is stored; the file holds only the ciphertext.

    Every area must have been read in this session within the last
    ``SNAPSHOT_MAX_AGE``; areas not read, or read earlier, are read again
    first (the page reads all areas right before asking). The file goes to
    ``<config>/dsc_neo_itv2/snapshots/<entry_id>/``, so it is part of HA backups.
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
    # One snapshot at a time per session: a second request while one runs
    # (a double click, a retry after a long run) is refused, not queued.
    if session.get("snapshot_busy"):
        _error(connection, msg["id"], "snapshot_busy")
        return
    session["snapshot_busy"] = True
    try:
        await _snapshot(hass, connection, msg, session, coordinator)
    finally:
        session["snapshot_busy"] = False


def _fresh_since(msg: dict[str, Any], now_utc: _dt.datetime) -> _dt.datetime:
    """Oldest read time that counts as fresh for this snapshot.

    The page reads every area right before asking and sends when it began
    (``since``): with many areas that run can take minutes, and a fixed
    window would make its first reads look stale and read them twice. A
    ``since`` in the future or older than ``SNAPSHOT_SINCE_LIMIT`` is not
    trusted; without it the window is ``SNAPSHOT_MAX_AGE`` from the request.
    """
    try:
        since = _dt.datetime.fromisoformat(msg["since"]) if msg.get("since") else None
    except ValueError:
        since = None
    if since is not None and since.tzinfo is None:
        since = None
    if since is None or since > now_utc or now_utc - since > SNAPSHOT_SINCE_LIMIT:
        return now_utc - SNAPSHOT_MAX_AGE
    return since


async def _snapshot(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                    msg: dict[str, Any], session: dict[str, Any], coordinator: Any) -> None:
    # The freshness window counts from the request: the secure reads below
    # take a while and must not make the page's fresh reads look stale
    # (2026-12-12: they did, and every area was read a second time).
    now_utc = _dt.datetime.now(_dt.UTC)
    fresh_from = _fresh_since(msg, now_utc)
    sealed: dict[str, Any] | None = None
    if msg["secure"]:
        code, master = msg["code"].strip(), msg["master_code"].strip()
        try:
            _check_codes(session, code, master)
            await _read_area(coordinator, session, "users", None, master)
            try:   # [*][6] schedules too, while the master code is at hand
                await _read_area(coordinator, session, "user_schedules", None, master)
            except RuntimeError as err:
                _LOGGER.info("Secure snapshot without auto-arm/late to open: %s", err)
            codes, _users_known = await _read_codes(coordinator, session, code, master)
        except CodesError as err:
            _error(connection, msg["id"], err.code)
            return
        except RuntimeError as err:
            _error(connection, msg["id"], _runtime_code(err))
            return
        sealed = await hass.async_add_executor_job(seal, code, master, {"codes": codes})
        del codes
    try:
        for area in PAGE_AREAS:
            if area in MASTER_CODE_AREAS:   # needs the master code: as last read
                continue
            read = session.get("reads", {}).get(area)
            if read is None or _dt.datetime.fromisoformat(read["read_at"]) < fresh_from:
                await _read_area(coordinator, session, area, None)
    except RuntimeError as err:
        _error(connection, msg["id"], _runtime_code(err))
        return
    integration = await async_get_integration(hass, DOMAIN)
    now = dt_util.now()
    areas: dict[str, Any] = {}
    for area in PAGE_AREAS:
        read = session["reads"].get(area)
        if read is None:   # Users not read in this session (master code)
            continue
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
        "note": "Read-only copy of the panel's installer settings. Access codes are never read. "
                "Users only when read in the session (master code), with their own read time.",
        "areas": areas,
    }
    if sealed is not None:
        content["note"] += (" Secure values (codes) are in 'secure', encrypted with a key "
                            "from the installer code and the master code.")
        content["secure"] = sealed
    name = f"snapshot-{now:%Y%m%d-%H%M%S}.json"
    folder = _snapshot_dir(hass) / session["entry_id"]
    await hass.async_add_executor_job(_write_snapshot, folder, name, content)
    _LOGGER.info("DSC panel snapshot saved: %s%s", name, " (secure)" if sealed else "")
    connection.send_result(msg["id"], {
        "name": name, "folder": "/".join((*SNAPSHOT_DIR, session["entry_id"])),
        "snapshots": await hass.async_add_executor_job(_list_snapshots, folder),
    })


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/snapshots",
    vol.Optional("entry_id"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_snapshots(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                       msg: dict[str, Any]) -> None:
    """List saved snapshots, newest first (no panel traffic)."""
    entry, _ = _coordinator(hass, msg.get("entry_id"))
    if entry is None:
        _error(connection, msg["id"], "not_found")
        return
    folder = _snapshot_dir(hass) / entry.entry_id
    connection.send_result(msg["id"], {
        "folder": "/".join((*SNAPSHOT_DIR, entry.entry_id)),
        "snapshots": await hass.async_add_executor_job(_list_snapshots, folder),
    })


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/snapshot_get",
    vol.Optional("entry_id"): str,
    vol.Required("name"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_snapshot_get(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                          msg: dict[str, Any]) -> None:
    """Return one snapshot file's text (for download). Only snapshot names."""
    entry, _ = _coordinator(hass, msg.get("entry_id"))
    if entry is None:
        _error(connection, msg["id"], "not_found")
        return
    folder = _snapshot_dir(hass) / entry.entry_id
    name = msg["name"]
    path = folder / name
    if not _SNAPSHOT_NAME.match(name) or not await hass.async_add_executor_job(path.is_file):
        _error(connection, msg["id"], "bad_name")
        return
    text = await hass.async_add_executor_job(path.read_text, "utf-8")
    connection.send_result(msg["id"], {"name": name, "content": text})


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/snapshot_unlock",
    vol.Required("session_id"): str,
    vol.Required("name"): str,
    vol.Required("code"): str,
    vol.Required("master_code"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_snapshot_unlock(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                             msg: dict[str, Any]) -> None:
    """Decrypt a secure snapshot's codes for this answer only (no panel traffic).

    Wrong codes count towards the same three-try lock as the Codes tab.
    Refused while debug logging is on. Nothing is kept or logged.
    """
    session = _sessions(hass).get(msg["session_id"])
    user_id = connection.user.id if connection.user else None
    if session is None or session["user_id"] != user_id:
        _error(connection, msg["id"], "no_session")
        return
    name = msg["name"]
    entry, _ = _coordinator(hass, session["entry_id"])
    if entry is None:
        _error(connection, msg["id"], "not_found")
        return
    path = _snapshot_dir(hass) / entry.entry_id / name
    if not _SNAPSHOT_NAME.match(name) or not await hass.async_add_executor_job(path.is_file):
        _error(connection, msg["id"], "bad_name")
        return
    code, master = msg["code"].strip(), msg["master_code"].strip()
    try:
        _check_codes(session, code, master)
    except CodesError as err:
        _error(connection, msg["id"], err.code)
        return
    content = json.loads(await hass.async_add_executor_job(path.read_text, "utf-8"))
    box = content.get("secure")
    if not isinstance(box, dict):
        _error(connection, msg["id"], "not_secure")
        return
    try:
        payload = await hass.async_add_executor_job(open_box, code, master, box)
    except WrongCodes:
        _error(connection, msg["id"], _master_failed(session, "Secure snapshot").code)
        return
    session["reveal_failures"] = 0
    _LOGGER.info("Secure snapshot %s opened on the DSC Panel page (values not logged)", name)
    connection.send_result(msg["id"], {"name": name, "codes": payload.get("codes", [])})


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/snapshot_delete",
    vol.Optional("entry_id"): str,
    vol.Required("name"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_snapshot_delete(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                             msg: dict[str, Any]) -> None:
    """Delete one snapshot file (only snapshot names); returns the new list."""
    entry, _ = _coordinator(hass, msg.get("entry_id"))
    if entry is None:
        _error(connection, msg["id"], "not_found")
        return
    folder = _snapshot_dir(hass) / entry.entry_id
    name = msg["name"]
    path = folder / name
    if not _SNAPSHOT_NAME.match(name) or not await hass.async_add_executor_job(path.is_file):
        _error(connection, msg["id"], "bad_name")
        return
    await hass.async_add_executor_job(path.unlink)
    _LOGGER.info("DSC panel snapshot deleted: %s", name)
    connection.send_result(msg["id"], {
        "snapshots": await hass.async_add_executor_job(_list_snapshots, folder),
    })


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/read_users",
    vol.Required("session_id"): str,
    vol.Required("master_code"): str,
    # Which master-code area: Users ([*][5]) or auto-arm/late to open ([*][6]).
    vol.Optional("area", default="users"): vol.In(MASTER_CODE_AREAS),
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_read_users(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                        msg: dict[str, Any]) -> None:
    """Read the Users tab with the master code (the panel's user menu).

    The master code is used for this one read and not kept. No access code
    is read: user codes are only on the Codes tab.
    """
    session = _sessions(hass).get(msg["session_id"])
    user_id = connection.user.id if connection.user else None
    if session is None or session["user_id"] != user_id:
        _error(connection, msg["id"], "no_session")
        return
    master = msg["master_code"].strip()
    if not master:
        _error(connection, msg["id"], "master_code_for_users")
        return
    _entry, coordinator = _coordinator(hass, session["entry_id"])
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    try:
        result = await _read_area(coordinator, session, msg["area"], None, master)
    except RuntimeError as err:
        _error(connection, msg["id"], _runtime_code(err))
        return
    connection.send_result(msg["id"], result)


PROBE_DIR = ("dsc_neo_itv2", "probes")


def _status_view(coordinator: Any) -> dict[str, Any]:
    """Live status the integration already receives (no panel session)."""
    when = getattr(coordinator, "panel_datetime", None)
    partitions = getattr(coordinator, "partitions", None)
    partitions = partitions if isinstance(partitions, dict) else {}
    zones = getattr(coordinator, "zones", None)
    zones = zones if isinstance(zones, dict) else {}
    trouble = getattr(getattr(coordinator, "trouble", None), "groups", None)
    trouble = trouble if isinstance(trouble, dict) else {}
    return {
        "panel_time": when.isoformat() if isinstance(when, _dt.datetime) else None,
        "partitions": [
            {"partition": number, **{
                name: getattr(p, attr, None) for name, attr in (
                    ("label", "label"), ("armed", "is_armed"), ("arming_mode", "arming_mode"),
                    ("ready", "is_ready"), ("alarm", "is_in_alarm"),
                    ("alarm_memory", "is_alarm_in_memory"), ("trouble", "is_trouble"),
                    ("door_chime", "is_door_chime_enabled"), ("bypassed", "is_bypassed"),
                    ("last_user", "last_user_id"))
            }}
            for number, p in sorted(partitions.items())
        ],
        "zones_in_alarm": sorted(n for n, z in zones.items() if getattr(z, "is_alarm", False)),
        "zones_trouble": sorted(
            n for n, z in zones.items()
            if any(getattr(z, a, False) for a in ("is_tamper", "is_trouble", "is_low_battery"))),
        "trouble_groups": [
            {"group": g, "name": TROUBLE_GROUP_LABELS.get(g, f"Trouble {g}"), "bits": v}
            for g, v in sorted(trouble.items()) if v
        ],
    }


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/status",
    vol.Optional("entry_id"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_status(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                    msg: dict[str, Any]) -> None:
    """Clock, partition flags (alarm memory, troubles, chime) and troubles."""
    _entry, coordinator = _coordinator(hass, msg.get("entry_id"))
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    connection.send_result(msg["id"], _status_view(coordinator))


def _status_details(replies: list[Any], partitions: list[int]) -> dict[str, Any]:
    """Door chime and alarm memory from the status requests (probe round 3:
    door chime answers one byte, 00 = off; alarm memory per partition
    answers [partition][count] and 17 bytes, all zero with no alarms)."""
    chime, *memory = replies
    out: dict[str, Any] = {
        "door_chime": (chime.raw_body.hex(" ") if hasattr(chime, "raw_body") else None),
        "door_chime_on": (any(chime.raw_body) if hasattr(chime, "raw_body") else None),
        "alarm_memory": [],
    }
    for p, reply in zip(partitions, memory, strict=False):
        body = getattr(reply, "raw_body", None)
        data = body[2:] if isinstance(body, bytes) and len(body) > 2 else b""
        out["alarm_memory"].append({
            "partition": p,
            "raw": body.hex(" ") if isinstance(body, bytes) else None,
            # ⚠️ Assumed zone bitmap (bit 0 = zone 1) until an alarm is seen.
            "zones": [i * 8 + b + 1 for i, byte in enumerate(data[:16]) for b in range(8)
                      if byte & (1 << b)],
            "refused": reply if isinstance(reply, int) else None,
        })
    return out


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/status_details",
    vol.Optional("entry_id"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_status_details(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                            msg: dict[str, Any]) -> None:
    """Ask the panel for door chime and alarm memory (status requests, no code)."""
    _entry, coordinator = _coordinator(hass, msg.get("entry_id"))
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    enabled = getattr(coordinator, "partition_enabled", {}) or {}
    partitions = sorted(p for p, on in enabled.items() if on is True) or [1]
    try:
        replies = await coordinator.async_status_requests(status_detail_requests(partitions))
    except RuntimeError as err:
        _error(connection, msg["id"], _runtime_code(err))
        return
    connection.send_result(msg["id"], _status_details(replies, partitions))


def _write_probe(folder: Path, name: str, content: dict[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/probe",
    vol.Required("session_id"): str,
    vol.Required("code"): str,
    vol.Required("master_code"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_probe(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
                   msg: dict[str, Any]) -> None:
    """Read-only probe of the menus with unknown layouts (probe.py).

    Sends reads and status requests only; the replies (raw bytes or
    refusal codes, never codes) are returned and saved under
    ``/config/dsc_neo_itv2/probes/`` for decoding.
    """
    session = _sessions(hass).get(msg["session_id"])
    user_id = connection.user.id if connection.user else None
    if session is None or session["user_id"] != user_id:
        _error(connection, msg["id"], "no_session")
        return
    code, master = msg["code"].strip(), msg["master_code"].strip()
    if not code:
        _error(connection, msg["id"], "installer_code_needed")
        return
    if not master:
        _error(connection, msg["id"], "master_code_needed")
        return
    _entry, coordinator = _coordinator(hass, session["entry_id"])
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    steps = probe_steps()
    try:
        replies = await coordinator.async_probe(code, master, steps)
    except RuntimeError as err:
        _error(connection, msg["id"], _runtime_code(err))
        return
    rows = [reply_record(step, reply) for step, reply in zip(steps, replies, strict=True)]
    now = _dt.datetime.now(_dt.UTC)
    name = f"probe-{_dt.datetime.now():%Y%m%d-%H%M%S}.json"
    await hass.async_add_executor_job(
        _write_probe, Path(hass.config.path(*PROBE_DIR)), name,
        {"taken_at": now.isoformat(), "rows": rows,
         # Every message the panel sent meanwhile: replies of other types.
         "inbound": list(getattr(coordinator, "probe_inbound", []) or [])})
    _LOGGER.info("DSC panel probe saved: %s (%d of %d answered)", name,
                 sum(r["result"] == "answered" for r in rows), len(rows))
    inbound = getattr(coordinator, "probe_inbound", None)
    connection.send_result(msg["id"], {"name": name, "rows": rows,
                                       "inbound": len(inbound) if isinstance(inbound, list) else 0})


class CodesError(Exception):
    """A refused code read; ``code`` is the websocket error code."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _check_codes(session: dict[str, Any], code: str, master: str) -> None:
    if session.get("reveal_failures", 0) >= REVEAL_MAX_FAILURES:
        raise CodesError("reveal_locked")
    if not code:
        raise CodesError("installer_code_needed")
    if not master:
        raise CodesError("master_code_needed")
    if _debug_logging_on():
        raise CodesError("debug_logging")


def _master_failed(session: dict[str, Any], where: str) -> CodesError:
    session["reveal_failures"] = session.get("reveal_failures", 0) + 1
    _LOGGER.warning("%s: wrong codes (%d of %d)", where,
                    session["reveal_failures"], REVEAL_MAX_FAILURES)
    return CodesError("reveal_locked" if session["reveal_failures"] >= REVEAL_MAX_FAILURES
                      else "wrong_master_code")


async def _read_codes(
    coordinator: Any, session: dict[str, Any], code: str, master: str,
) -> tuple[list[dict[str, Any]], bool]:
    """The Codes tab values (code sections and user codes), for one answer.

    The installer code typed again (never the stored one) is checked by the
    panel when it opens the installer session; the master code is compared
    with the first [041] digits of ``[006][002]`` read in the same session.
    Three mismatches lock codes for the session. User codes are read only
    afterwards, in the user menu with the master code, for the programmed
    users known from a Users read. Nothing is kept or logged; refused while
    debug logging is on. Raises ``CodesError``.
    """
    code, master = code.strip(), master.strip()
    _check_codes(session, code, master)
    reads = [(c.address, 1) for c in CODE_SECTIONS]
    length_read = ((41,), 1)   # [041] access code digits, for the master check
    try:
        data = await coordinator.async_read_sections(code, [*reads, length_read])
    except RuntimeError as err:
        raise CodesError(_runtime_code(err)) from err
    length_raw = data[-1] if len(data) > len(reads) else None
    data = data[: len(reads)]
    digits = ACCESS_CODE_LENGTH.get(length_raw[0]) if length_raw else None
    stored_master = dict(zip(reads, data, strict=False)).get(((6, 2), 1))
    if not stored_master or digits is None:
        raise CodesError("master_code_unreadable")
    if not access_code_matches(master, stored_master, digits):
        raise _master_failed(session, "Codes")
    session["reveal_failures"] = 0
    users = getattr(coordinator, "panel_users", None)
    users = users if isinstance(users, list) else []
    user_codes: dict[int, str | None] = {}
    if users:
        try:
            replies = await coordinator.async_read_config(
                master, user_code_requests(users), mode=ProgrammingMode.AccessCodeProgramming)
        except RuntimeError as err:
            raise CodesError(_runtime_code(err)) from err
        user_codes = user_code_values(users, replies)
    names = getattr(coordinator, "user_labels", None)
    names = names if isinstance(names, dict) else {}
    codes = [
        *({"key": c.key, "title": c.title, "source": c.source, "value": code_text(c, raw)}
          for c, raw in zip(CODE_SECTIONS, data, strict=False)),
        *({"key": f"user_code_{u}", "title": f"{user_title(u, names.get(u, ''))} code",
           "source": "[*][5]", "value": value} for u, value in user_codes.items()),
    ]
    return codes, bool(users)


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
    _entry, coordinator = _coordinator(hass, session["entry_id"])
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    try:
        codes, users_known = await _read_codes(
            coordinator, session, msg["code"], msg["master_code"])
    except CodesError as err:
        _error(connection, msg["id"], err.code)
        return
    _LOGGER.info("Code sections revealed on the DSC Panel page (values not logged)")
    connection.send_result(msg["id"], {"codes": codes, "users_known": users_known})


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


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/panel/trace",
    vol.Required("entry_id"): str,
    vol.Required("action"): vol.In(("status", "start", "stop", "download", "clear")),
})
@websocket_api.require_admin
@callback
def ws_trace(hass: HomeAssistant, connection: websocket_api.ActiveConnection,
             msg: dict[str, Any]) -> None:
    """Control the passive recorder independently of programming sessions."""
    _, coordinator = _coordinator(hass, msg["entry_id"])
    if coordinator is None:
        _error(connection, msg["id"], "not_found")
        return
    trace = coordinator.recorder
    action = msg["action"]
    try:
        if action == "start":
            trace.start(coordinator)
        elif action == "stop":
            trace.stop()
        elif action == "clear":
            trace.clear()
        elif action == "download":
            connection.send_result(msg["id"], trace.export())
            return
    except ValueError as err:
        connection.send_error(msg["id"], "trace_state", str(err))
        return
    connection.send_result(msg["id"], trace.status())


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    """Register the commands once per Home Assistant run."""
    if hass.data.get(_DATA_WS):
        return
    from .bypass_card import ws_zone_bypass

    websocket_api.async_register_command(hass, ws_zone_bypass)
    for command in (ws_info, ws_start, ws_read, ws_snapshot, ws_snapshots,
                    ws_snapshot_get, ws_snapshot_unlock, ws_snapshot_delete,
                    ws_read_users, ws_reveal_codes, ws_status, ws_status_details, ws_probe,
                    ws_end, ws_trace):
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
