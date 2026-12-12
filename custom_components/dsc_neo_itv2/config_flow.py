"""Auto-detect config flow for DSC Neo ITv2.

Flow:
  1. ``user``: listener host + port form
  2. ``wait``: start a one-shot listener; wait for a panel to connect;
                  capture its Integration ID; advance once the handshake
                  reaches the OpenSession step
  3. ``confirm``: show captured Integration ID; let user enter (or accept
                  the default) Type 2 access code + optional stored PIN;
                  finalise the entry
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
import logging
from typing import Any

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import voluptuous as vol

from .const import (
    CONF_ENCRYPTION_TYPE,
    CONF_HOST,
    CONF_INSTALLER_CODE,
    CONF_INTEGRATION_ID,
    CONF_PIN_USE,
    CONF_PORT,
    CONF_STAY_ARMING,
    CONF_TYPE1_KEY,
    CONF_TYPE2_KEY,
    CONF_USER_PIN,
    DEFAULT_HOST,
    DEFAULT_INSTALLER_CODE,
    DEFAULT_PORT,
    DEFAULT_TYPE2_KEY,
    DOMAIN,
    PIN_USE_BOTH,
    PIN_USES,
    STAY_ARMING_NORMAL,
    STAY_ARMINGS,
)
from .dsc_itv2 import itv2_framing, packet, tlink_framing
from .dsc_itv2.messages import decode_open_session
from .maintenance import (
    FUNCTION_KEYS,
    TIME_FIELDS,
    MaintenanceSnapshot,
    function_key_label,
    function_key_options,
    section_key,
    zone_title,
    zone_type_label,
    zone_type_options,
)
from .maintenance_catalog import AREAS, Setting, reads_for, settings_for

_LOGGER = logging.getLogger(__name__)

# --- Selector factories -----------------------------------------------------

_HOST_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT))
_PORT_SELECTOR = NumberSelector(
    NumberSelectorConfig(min=1, max=65535, step=1, mode=NumberSelectorMode.BOX)
)
# 32 hex chars; rendered as a password so the key is masked in the UI.
_TYPE2_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
# 8-digit Type-1 access code, also masked.
_TYPE1_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
# User PIN / installer code: digits only, password-masked.
_PIN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
_PIN_USE_SELECTOR = SelectSelector(SelectSelectorConfig(
    options=list(PIN_USES),
    mode=SelectSelectorMode.LIST,
    translation_key=CONF_PIN_USE,
))
_STAY_ARMING_SELECTOR = SelectSelector(SelectSelectorConfig(
    options=list(STAY_ARMINGS),
    mode=SelectSelectorMode.LIST,
    translation_key=CONF_STAY_ARMING,
))


async def _preflight_bind(host: str, port: int) -> str | None:
    """Try to bind ``(host, port)`` momentarily and close it.

    Returns a string error key on failure, or ``None`` on success. This is a
    best-effort check so the user gets a specific message in the ``user`` step
    instead of the generic ``bind_failed`` abort after the wait step.
    """
    try:
        server = await asyncio.start_server(
            lambda r, w: None, host=host, port=port,
        )
    except OSError as exc:
        # WinError 10048 / EADDRINUSE -> port already in use
        # WinError 10049 / EADDRNOTAVAIL -> bind address not assigned to this host
        # WinError 10013 / EACCES -> permission denied (privileged port)
        errno = getattr(exc, "errno", None)
        winerror = getattr(exc, "winerror", None)
        if errno in (48, 98, 10048) or winerror == 10048:
            return "port_in_use"
        if errno in (49, 99, 10049) or winerror == 10049:
            return "host_unavailable"
        if errno in (13, 10013) or winerror == 10013:
            return "bind_denied"
        _LOGGER.warning("Pre-flight bind to %s:%s failed: %s", host, port, exc)
        return "bind_failed"
    try:
        server.close()
        with __import__("contextlib").suppress(Exception):
            await server.wait_closed()
    except Exception:  # pragma: no cover - defensive cleanup
        pass
    return None


def _validate_secrets(
    type2_key: str,
    type1_key: str,
    user_pin: str,
    installer_code: str,
    encryption_type: int | None = None,
) -> dict[str, str]:
    """Return a dict of field -> error key for any invalid secret values.

    Empty optional fields are allowed; non-empty values are checked for the
    expected shape (hex / digit / length). A panel that uses Type 1
    encryption needs the 8-digit Type 1 access code.
    """
    errors: dict[str, str] = {}

    key = (type2_key or "").strip()
    if key:
        if len(key) != 32:
            errors[CONF_TYPE2_KEY] = "invalid_type2_key"
        else:
            try:
                bytes.fromhex(key)
            except ValueError:
                errors[CONF_TYPE2_KEY] = "invalid_type2_key"

    t1 = (type1_key or "").strip()
    if (t1 or encryption_type == 1) and (len(t1) != 8 or not t1.isdigit()):
        errors[CONF_TYPE1_KEY] = "invalid_type1_key"

    pin = (user_pin or "").strip()
    if pin and (not pin.isdigit() or not 4 <= len(pin) <= 6):
        errors[CONF_USER_PIN] = "invalid_user_pin"

    inst = (installer_code or "").strip()
    if inst and (not inst.isdigit() or not 4 <= len(inst) <= 6):
        errors[CONF_INSTALLER_CODE] = "invalid_installer_code"

    return errors



def _secrets_schema(
    values: Mapping[str, Any], encryption_type: int | None = None,
) -> vol.Schema:
    """Form schema for the access codes, pre-filled from ``values``.

    Optional codes are pre-filled with ``suggested_value``, never with
    ``default``: the frontend leaves a cleared field out of the submission,
    and a voluptuous ``default`` would then silently put the old value back,
    so a stored code could never be removed.

    A panel on Type 1 encryption has no use for the Type 2 key, so the form
    then asks for the Type 1 code only (and requires it).
    """
    def suggested(key: str) -> dict[str, Any]:
        return {"suggested_value": values.get(key) or ""}

    fields: dict[Any, Any] = {}
    if encryption_type == 1:
        fields[vol.Required(CONF_TYPE1_KEY, description=suggested(CONF_TYPE1_KEY))] = (
            _TYPE1_SELECTOR
        )
    else:
        fields[vol.Required(
            CONF_TYPE2_KEY, default=values.get(CONF_TYPE2_KEY) or DEFAULT_TYPE2_KEY,
        )] = _TYPE2_SELECTOR
        fields[vol.Optional(CONF_TYPE1_KEY, description=suggested(CONF_TYPE1_KEY))] = (
            _TYPE1_SELECTOR
        )
    fields[vol.Optional(CONF_USER_PIN, description=suggested(CONF_USER_PIN))] = _PIN_SELECTOR
    fields[vol.Optional(CONF_INSTALLER_CODE, description=suggested(CONF_INSTALLER_CODE))] = (
        _PIN_SELECTOR
    )
    return vol.Schema(fields)


def _secrets_from_input(
    user_input: Mapping[str, Any], current: Mapping[str, Any],
) -> dict[str, str]:
    """The access codes as submitted. A field left out was cleared.

    The Type 2 key falls back to the panel's factory default when it isn't
    on the form (Type 1 panels) or was emptied.
    """
    if CONF_TYPE2_KEY in user_input:
        type2 = (user_input[CONF_TYPE2_KEY] or "").strip() or DEFAULT_TYPE2_KEY
    else:
        type2 = current.get(CONF_TYPE2_KEY) or DEFAULT_TYPE2_KEY
    return {
        CONF_TYPE2_KEY: type2,
        CONF_TYPE1_KEY: (user_input.get(CONF_TYPE1_KEY) or "").strip(),
        CONF_USER_PIN: (user_input.get(CONF_USER_PIN) or "").strip(),
        CONF_INSTALLER_CODE: (user_input.get(CONF_INSTALLER_CODE) or "").strip(),
    }


def _known_encryption_type(entry: config_entries.ConfigEntry) -> int | None:
    """Encryption type stored at setup, else the live session's, else None."""
    stored = entry.data.get(CONF_ENCRYPTION_TYPE)
    if stored in (1, 2):
        return int(stored)
    coordinator = getattr(entry, "runtime_data", None)
    live = getattr(coordinator, "encryption_type", None)
    return live if live in (1, 2) else None


async def _probe_first_panel(host: str, port: int, timeout: float = 120) -> dict[str, Any]:
    """Bind a one-shot listener; return ``{"integration_id", "encryption_type"}``
    from the first panel that connects. Raises on timeout."""
    fut: asyncio.Future[dict[str, Any]] = asyncio.get_event_loop().create_future()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            buf = b""
            while not fut.done():
                chunk = await reader.read(4096)
                if not chunk:
                    return
                buf += chunk
                pkt, buf = tlink_framing.extract_packet(buf)
                if pkt is None:
                    continue
                # Capture integration ID from header
                integration_id = pkt.header.decode("ascii", errors="replace")
                # Try to parse the OpenSession to learn the encryption type
                try:
                    frame = itv2_framing.remove_framing(pkt.payload)
                    inner = packet.parse_packet(frame.packet)
                    os_msg = decode_open_session(inner.body)
                    enc = os_msg.encryption_type
                except Exception:
                    enc = 0
                if not fut.done():
                    fut.set_result({
                        "integration_id": integration_id,
                        "encryption_type": enc,
                    })
                return
        finally:
            with __import__("contextlib").suppress(Exception):
                writer.close()
                await writer.wait_closed()

    server = await asyncio.start_server(handle, host=host, port=port)
    try:
        return await asyncio.wait_for(fut, timeout=timeout)
    finally:
        server.close()
        try:
            await server.wait_closed()
        except Exception:  # pragma: no cover
            pass


class DscNeoItV2ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """User-driven config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> DscNeoOptionsFlow:
        return DscNeoOptionsFlow()

    def __init__(self) -> None:
        self._host: str = DEFAULT_HOST
        self._port: int = DEFAULT_PORT
        self._integration_id: str | None = None
        self._encryption_type: int = 2
        self._probe_task: asyncio.Task | None = None
        # When set, the flow is editing an existing entry rather than
        # creating a new one. Populated by async_step_reconfigure.
        self._reconfigure_entry: config_entries.ConfigEntry | None = None
        # When set, the flow was triggered by entry.async_start_reauth.
        self._reauth_entry: config_entries.ConfigEntry | None = None
        self._reauth_reason: str | None = None

    # ---- reconfigure entry-point ----

    async def async_step_reconfigure(
        self, user_input: dict | None = None,
    ) -> FlowResult:
        """Edit host / port / access codes on an existing entry.

        Triggered from the entry's three-dots menu > "Reconfigure".
        We re-use the same step sequence as a fresh install, but the
        final step updates the existing entry in place instead of
        creating a new one.
        """
        entry = self._get_reconfigure_entry()
        self._reconfigure_entry = entry
        # Seed defaults from the existing entry so the form is
        # pre-filled with the current values.
        self._host = entry.data.get(CONF_HOST, DEFAULT_HOST)
        self._port = int(entry.data.get(CONF_PORT, DEFAULT_PORT))
        return await self.async_step_user(user_input)

    # ---- reauth entry-point ----

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any],
    ) -> FlowResult:
        """Triggered by ``entry.async_start_reauth`` when the panel
        rejects our credentials at runtime. Hands off to a simple
        confirm form that re-collects the access codes only.
        """
        self._reauth_entry = self._get_reauth_entry()
        self._reauth_reason = self.context.get("reason") or "auth_failed"
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict | None = None,
    ) -> FlowResult:
        """Re-collect access codes and update the entry in place."""
        assert self._reauth_entry is not None
        entry = self._reauth_entry
        errors: dict[str, str] = {}

        encryption_type = _known_encryption_type(entry)

        if user_input is not None:
            secrets = _secrets_from_input(user_input, entry.data)
            errors = _validate_secrets(*secrets.values(), encryption_type)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data={**entry.data, **secrets}, reason="reauth_successful",
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=_secrets_schema(user_input or entry.data, encryption_type),
            errors=errors,
            description_placeholders={"reason": self._reauth_reason or ""},
        )

    # ---- step 1: listener config ----

    async def async_step_user(self, user_input: dict | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._host = (user_input.get(CONF_HOST) or DEFAULT_HOST).strip()
            try:
                self._port = int(user_input.get(CONF_PORT, DEFAULT_PORT))
            except (TypeError, ValueError):
                errors[CONF_PORT] = "invalid_port"
            else:
                if not 1 <= self._port <= 65535:
                    errors[CONF_PORT] = "invalid_port"
            if not errors:
                # Pre-flight test bind so the user sees a specific error
                # (port already in use, bind address not on this host, etc.)
                # right here instead of getting an opaque ``bind_failed``
                # abort one step later.
                bind_err = await _preflight_bind(self._host, self._port)
                if bind_err == "port_in_use":
                    errors[CONF_PORT] = "port_in_use"
                elif bind_err == "host_unavailable":
                    errors[CONF_HOST] = "host_unavailable"
                elif bind_err == "bind_denied":
                    errors[CONF_PORT] = "bind_denied"
                elif bind_err == "bind_failed":
                    errors["base"] = "bind_failed"
            if not errors:
                return await self.async_step_wait()

        schema = vol.Schema({
            vol.Required(CONF_HOST, default=self._host): _HOST_SELECTOR,
            vol.Required(CONF_PORT, default=self._port): _PORT_SELECTOR,
        })
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors,
        )

    # ---- step 2: wait for panel connection ----

    async def async_step_wait(self, user_input: dict | None = None) -> FlowResult:
        """Bind the listener and wait until a panel connects.

        HA's flow engine is request/response, so we kick off the probe
        in a background task and show a progress form. When the probe
        completes the user submits the form to advance.
        """
        if self._probe_task is None:
            self._probe_task = self.hass.async_create_task(
                _probe_first_panel(self._host, self._port),
                name="dsc-config-probe",
            )

        if not self._probe_task.done():
            # Show a holding form. User clicks "Submit" to re-enter this step.
            return self.async_show_form(
                step_id="wait",
                data_schema=vol.Schema({}),
                description_placeholders={
                    "host": str(self._host),
                    "port": str(self._port),
                },
            )

        # Probe finished: collect result or error
        try:
            info = self._probe_task.result()
        except TimeoutError:
            self._probe_task = None
            return self.async_abort(reason="timeout_no_panel")
        except OSError as exc:
            _LOGGER.error("DSC config probe failed to bind: %s", exc)
            self._probe_task = None
            return self.async_abort(reason="bind_failed")
        except Exception:  # pragma: no cover (defensive)
            _LOGGER.exception("DSC config probe crashed")
            self._probe_task = None
            return self.async_abort(reason="probe_failed")

        self._integration_id = info["integration_id"]
        self._encryption_type = int(info.get("encryption_type") or 2)
        self._probe_task = None
        return await self.async_step_confirm()

    # ---- step 3: confirm + capture access codes ----

    async def async_step_confirm(self, user_input: dict | None = None) -> FlowResult:
        if self._integration_id is None:
            return self.async_abort(reason="no_integration_id")

        # Uniqueness: when creating a new entry, the integration_id
        # mustn't collide with an existing one. When reconfiguring, a
        # match is expected, so just update the entry in place.
        await self.async_set_unique_id(self._integration_id)
        if self._reconfigure_entry is None:
            self._abort_if_unique_id_configured()
        else:
            # If the user pointed the reconfigure flow at a different
            # panel, refuse - they should add a new entry instead.
            existing_id = self._reconfigure_entry.data.get(CONF_INTEGRATION_ID)
            if existing_id and existing_id != self._integration_id:
                return self.async_abort(reason="reconfigure_panel_changed")

        errors: dict[str, str] = {}
        current: Mapping[str, Any] = (
            self._reconfigure_entry.data if self._reconfigure_entry is not None else {}
        )
        if user_input is not None:
            secrets = _secrets_from_input(user_input, current)
            errors = _validate_secrets(*secrets.values(), self._encryption_type)
            data = {
                CONF_HOST: self._host,
                CONF_PORT: self._port,
                CONF_INTEGRATION_ID: self._integration_id,
                CONF_ENCRYPTION_TYPE: self._encryption_type,
                **secrets,
            }
            if not errors:
                if self._reconfigure_entry is not None:
                    return self.async_update_reload_and_abort(
                        self._reconfigure_entry,
                        data=data,
                        reason="reconfigure_successful",
                    )
                return self.async_create_entry(
                    title=f"DSC Neo {self._integration_id}", data=data,
                )

        # Pre-fill from existing entry data on reconfigure so the user
        # only re-types what they want to change; a new install suggests
        # the factory installer code.
        prefill: Mapping[str, Any] = user_input or current or {
            CONF_INSTALLER_CODE: DEFAULT_INSTALLER_CODE,
        }
        return self.async_show_form(
            step_id="confirm",
            data_schema=_secrets_schema(prefill, self._encryption_type),
            errors=errors,
            description_placeholders={
                "integration_id": self._integration_id,
                "encryption_type": str(self._encryption_type),
            },
        )


class DscNeoOptionsFlow(config_entries.OptionsFlow):
    """In-place editor for existing config entries.

    Accessed via the gear icon on the integration card. Lets the user
    update keys/codes (e.g. add an installer code after the integration
    was first set up without one) without removing and re-adding.

    ``config_entry`` is provided by the base class; assigning it here
    would raise, because Home Assistant made it a read-only property.
    """

    _maint_code: str = ""
    _maint_snapshot: MaintenanceSnapshot | None = None
    _maint_edit: dict[str, Any] | None = None
    _maint_area: str = ""
    _maint_item: int = 0
    _maint_reads: dict[tuple[str, int], list[bytes | None]] | None = None
    _maint_item_edits: dict[tuple[str, int], dict[str, Any]] | None = None

    async def async_step_init(self, user_input: dict | None = None) -> FlowResult:
        """Menu: the settings form, or the read-only panel maintenance."""
        return self.async_show_menu(
            step_id="init", menu_options=["settings", "maintenance"],
        )

    async def async_step_settings(self, user_input: dict | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        current = {**self.config_entry.data}
        encryption_type = _known_encryption_type(self.config_entry)

        if user_input is not None:
            secrets = _secrets_from_input(user_input, current)
            errors = _validate_secrets(*secrets.values(), encryption_type)
            pin_use = user_input.get(CONF_PIN_USE, PIN_USE_BOTH)
            stay_arming = user_input.get(CONF_STAY_ARMING, STAY_ARMING_NORMAL)
            if pin_use != PIN_USE_BOTH and not secrets[CONF_USER_PIN]:
                errors[CONF_PIN_USE] = "pin_use_needs_pin"
            if not errors:
                # Merge user input over existing data and persist on
                # the config entry. HA's options-flow machinery reloads
                # the entry automatically when this handler returns; we
                # must NOT call async_reload() ourselves: doing so
                # races with HA's own reload and raises
                # OperationNotAllowed (entry already in UNLOAD_IN_PROGRESS).
                # A field the user emptied is left out of user_input by the
                # frontend; _secrets_from_input turns that into "" so the
                # stored code is really removed.
                self.hass.config_entries.async_update_entry(
                    self.config_entry,
                    data={
                        **current, **secrets,
                        CONF_PIN_USE: pin_use, CONF_STAY_ARMING: stay_arming,
                    },
                )
                return self.async_create_entry(title="", data={})

        schema = _secrets_schema(user_input or current, encryption_type)
        pin_use_now = (user_input or current).get(CONF_PIN_USE) or PIN_USE_BOTH
        stay_now = (user_input or current).get(CONF_STAY_ARMING) or STAY_ARMING_NORMAL
        schema = schema.extend({
            vol.Required(CONF_PIN_USE, default=pin_use_now): _PIN_USE_SELECTOR,
            vol.Required(CONF_STAY_ARMING, default=stay_now): _STAY_ARMING_SELECTOR,
        })
        return self.async_show_form(
            step_id="settings",
            data_schema=schema,
            errors=errors,
        )

    # ---- Panel maintenance (E7 phase 1: read-only, nothing is written) ----

    async def _maint_read(self) -> str | None:
        """Read the maintenance sections; return an error key or None."""
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if coordinator is None:
            return "not_connected"
        try:
            self._maint_snapshot = await coordinator.async_read_maintenance(
                self._maint_code,
            )
        except RuntimeError as err:
            return str(err) if str(err) in ("not_connected", "armed", "no_answer") \
                else "no_answer"
        self._maint_edit = None
        return None

    async def async_step_maintenance(self, user_input: dict | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        stored = (self.config_entry.data.get(CONF_INSTALLER_CODE) or "").strip()
        if user_input is not None:
            self._maint_code = (user_input.get(CONF_INSTALLER_CODE) or stored).strip()
            if not self._maint_code:
                errors[CONF_INSTALLER_CODE] = "installer_code_needed"
            elif error := await self._maint_read():
                errors["base"] = error
            else:
                return await self.async_step_maintenance_menu()
        schema = vol.Schema({
            vol.Optional(CONF_INSTALLER_CODE): _PIN_SELECTOR,
        })
        return self.async_show_form(
            step_id="maintenance", data_schema=schema, errors=errors,
            description_placeholders={
                "stored": "stored in Configure: it is used if you leave the field empty"
                if stored else "not stored: type it here, it is used for this read only",
            },
        )

    def _maint_current(self) -> dict[str, Any]:
        """Field values as read from the panel."""
        snap = self._maint_snapshot
        assert snap is not None
        coordinator = getattr(self.config_entry, "runtime_data", None)
        labels = getattr(coordinator, "zone_labels", {}) or {}
        values: dict[str, Any] = {}
        for zone, value in sorted(snap.zone_types.items()):
            if value is not None:
                values[f"zone_{zone}"] = str(value)
                values[f"label_{zone}"] = labels.get(zone, "")
        for key, value in sorted(snap.function_keys.items()):
            if value is not None:
                values[f"fkey_{key}"] = str(value)
        for name, value in snap.time_values.items():
            values[name] = value
        return values

    def _maint_table(self) -> str:
        snap = self._maint_snapshot
        assert snap is not None
        coordinator = getattr(self.config_entry, "runtime_data", None)
        labels = getattr(coordinator, "zone_labels", {}) or {}
        rows = ["| Setting | On the panel | Raw |", "|---|---|---|"]
        for zone, value in sorted(snap.zone_types.items()):
            key = f"[001][{zone:03d}]"
            shown = zone_type_label(value) if value is not None else "no answer"
            rows.append(f"| {zone_title(zone, labels.get(zone, ''))} | {shown} | {snap.raw.get(key, '')} |")
        for key, value in sorted(snap.function_keys.items()):
            raw_key = f"[861][{key:03d}]"
            shown = function_key_label(value) if value is not None else "no answer"
            rows.append(f"| Keypad 1 function key {key} | {shown} | {snap.raw.get(raw_key, '')} |")
        times = snap.time_values
        raw_times = " / ".join(
            f"{k}: {v}" for k, v in snap.raw.items() if k.startswith("[005][001]")
        )
        if times:
            shown = ", ".join(f"{n.replace('_', ' ')} {v} s" for n, v in times.items())
            rows.append(f"| Partition 1 times ⚠️ | {shown} | {raw_times} |")
        else:
            rows.append(f"| Partition 1 times | no answer | {raw_times} |")
        return "\n".join(rows)

    async def async_step_maintenance_view(
        self, user_input: dict | None = None,
    ) -> FlowResult:
        snap = self._maint_snapshot
        assert snap is not None
        if user_input is not None:
            action = user_input.pop("action", "menu")
            self._maint_edit = user_input
            if action == "menu":
                return await self.async_step_maintenance_menu()
            if action == "read_again":
                return await self.async_step_maintenance_reread()
            if action == "close":
                return await self.async_step_maintenance_close()
            if action == "probe":
                return await self.async_step_maintenance_probe()
            return await self.async_step_maintenance_review()

        values = {**self._maint_current(), **(self._maint_edit or {})}
        fields: dict[Any, Any] = {}
        for zone, value in sorted(snap.zone_types.items()):
            if value is None:
                continue
            fields[vol.Required(f"zone_{zone}", default=values[f"zone_{zone}"])] = (
                SelectSelector(SelectSelectorConfig(
                    options=zone_type_options(value), mode=SelectSelectorMode.DROPDOWN,
                ))
            )
            fields[vol.Optional(f"label_{zone}", default=values[f"label_{zone}"])] = (
                TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT))
            )
        for key in FUNCTION_KEYS:
            value = snap.function_keys.get(key)
            if value is None:
                continue
            fields[vol.Required(f"fkey_{key}", default=values[f"fkey_{key}"])] = (
                SelectSelector(SelectSelectorConfig(
                    options=function_key_options(value), mode=SelectSelectorMode.DROPDOWN,
                ))
            )
        for name in snap.time_values:
            fields[vol.Required(name, default=values[name])] = NumberSelector(
                NumberSelectorConfig(min=0, max=255, step=1, mode=NumberSelectorMode.BOX,
                                     unit_of_measurement="s"),
            )
        fields[vol.Required("action", default="menu")] = SelectSelector(
            SelectSelectorConfig(
                options=["menu", "review", "read_again", "probe", "close"],
                mode=SelectSelectorMode.LIST, translation_key="maintenance_action",
            ),
        )
        return self.async_show_form(
            step_id="maintenance_view", data_schema=vol.Schema(fields),
            description_placeholders={
                "read_at": snap.read_at.astimezone().strftime("%H:%M:%S"),
                "table": self._maint_table(),
            },
        )

    def _maint_changes(self) -> list[str]:
        current = self._maint_current()
        edit = self._maint_edit or {}
        changes: list[str] = []
        for name, new in edit.items():
            old = current.get(name)
            if isinstance(new, float) and new.is_integer():
                new = int(new)  # number fields come back as floats
            if old is None or str(new) == str(old):
                continue
            if name.startswith("zone_"):
                zone = name.removeprefix("zone_")
                changes.append(
                    f"Zone {zone} type: {zone_type_label(int(old))} → {zone_type_label(int(new))}"
                )
            elif name.startswith("label_"):
                changes.append(f"Zone {name.removeprefix('label_')} label: \"{old}\" → \"{new}\"")
            elif name.startswith("fkey_"):
                changes.append(
                    f"Keypad 1 function key {name.removeprefix('fkey_')}: "
                    f"{function_key_label(int(old))} → {function_key_label(int(new))}"
                )
            elif name in TIME_FIELDS:
                changes.append(f"{name.replace('_', ' ').capitalize()}: {old} s → {int(new)} s")
        changes += self._maint_item_changes()
        return changes

    async def async_step_maintenance_review(
        self, user_input: dict | None = None,
    ) -> FlowResult:
        changes = self._maint_changes()
        return self.async_show_menu(
            step_id="maintenance_review",
            menu_options=[
                "maintenance_menu", "maintenance_save",
                "maintenance_reread", "maintenance_close",
            ],
            description_placeholders={
                "changes": "\n".join(f"* {c}" for c in changes)
                or "* No changes: the values match the panel.",
                "count": str(len(changes)),
            },
        )

    async def async_step_maintenance_save(
        self, user_input: dict | None = None,
    ) -> FlowResult:
        """Phase 1: saving is disabled; explain it and write nothing."""
        if user_input is not None:
            return await self.async_step_maintenance_review()
        return self.async_show_form(
            step_id="maintenance_save", data_schema=vol.Schema({}),
            description_placeholders={"count": str(len(self._maint_changes()))},
        )

    async def async_step_maintenance_reread(
        self, user_input: dict | None = None,
    ) -> FlowResult:
        if error := await self._maint_read():
            return self.async_abort(reason=f"maintenance_{error}")
        return await self.async_step_maintenance_view()

    async def async_step_maintenance_probe(
        self, user_input: dict | None = None,
    ) -> FlowResult:
        """Read-only probe of wireless and communicator sections."""
        if user_input is not None:
            return await self.async_step_maintenance_menu()
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if coordinator is None:
            return self.async_abort(reason="maintenance_not_connected")
        try:
            probe = await coordinator.async_probe_sections(self._maint_code)
        except RuntimeError as err:
            reason = str(err) if str(err) in ("not_connected", "armed") else "no_answer"
            return self.async_abort(reason=f"maintenance_{reason}")
        rows = ["| What | Section | Raw answer |", "|---|---|---|"]
        rows += [f"| {label} | {key} | {raw} |" for label, key, raw in probe.rows]
        extra = "; ".join(f"{key}: {raw}" for key, raw in probe.unmatched) or "none"
        codes = ", ".join(str(c) for c in probe.response_codes) or "none"
        return self.async_show_form(
            step_id="maintenance_probe", data_schema=vol.Schema({}),
            description_placeholders={
                "read_at": probe.read_at.astimezone().strftime("%H:%M:%S"),
                "table": "\n".join(rows), "extra": extra, "codes": codes,
            },
        )

    # ---- Phase 1b: keypad-like menu over the catalog ----

    async def async_step_maintenance_menu(
        self, user_input: dict | None = None,
    ) -> FlowResult:
        return self.async_show_menu(
            step_id="maintenance_menu",
            menu_options=[
                "maintenance_view", *(f"maint_{area}" for area in AREAS),
                "maintenance_probe", "maintenance_review", "maintenance_close",
            ],
        )

    async def async_step_maint_zones(self, user_input: dict | None = None) -> FlowResult:
        return await self._maint_open_area("zones")

    async def async_step_maint_wireless(self, user_input: dict | None = None) -> FlowResult:
        return await self._maint_open_area("wireless")

    async def async_step_maint_keypads(self, user_input: dict | None = None) -> FlowResult:
        return await self._maint_open_area("keypads")

    async def async_step_maint_times(self, user_input: dict | None = None) -> FlowResult:
        return await self._maint_open_area("times")

    def _maint_items(self, area: str) -> list[int]:
        """Items of an area: enabled zones, keypad 1, enabled partitions."""
        if area in ("zones", "wireless"):
            snap = self._maint_snapshot
            zones = snap.zone_types if snap else {}
            return sorted(z for z, v in zones.items() if v)
        if area == "times":
            coordinator = getattr(self.config_entry, "runtime_data", None)
            enabled = getattr(coordinator, "partition_enabled", None) or {}
            return sorted(p for p, on in enabled.items() if on is True) or [1]
        return [1]

    def _maint_item_title(self, area: str, item: int) -> str:
        if area in ("zones", "wireless"):
            coordinator = getattr(self.config_entry, "runtime_data", None)
            labels = getattr(coordinator, "zone_labels", {}) or {}
            return zone_title(item, labels.get(item, ""))
        if area == "keypads":
            return f"Keypad {item}"
        return f"Partition {item}"

    async def _maint_open_area(self, area: str) -> FlowResult:
        self._maint_area = area
        items = self._maint_items(area)
        if len(items) == 1:
            self._maint_item = items[0]
            return await self.async_step_maint_item()
        return await self.async_step_maint_pick()

    async def async_step_maint_pick(self, user_input: dict | None = None) -> FlowResult:
        area = self._maint_area
        items = self._maint_items(area)
        if user_input is not None:
            self._maint_item = int(user_input["item"])
            return await self.async_step_maint_item()
        default = str(self._maint_item if self._maint_item in items else items[0])
        schema = vol.Schema({vol.Required("item", default=default): SelectSelector(
            SelectSelectorConfig(
                options=[{"value": str(i), "label": self._maint_item_title(area, i)}
                         for i in items],
                mode=SelectSelectorMode.LIST,
            ),
        )})
        return self.async_show_form(
            step_id="maint_pick", data_schema=schema,
            description_placeholders={"area": area},
        )

    async def _maint_read_item(self, area: str, item: int) -> str | None:
        coordinator = getattr(self.config_entry, "runtime_data", None)
        if coordinator is None:
            return "not_connected"
        try:
            data = await coordinator.async_read_sections(
                self._maint_code, reads_for(area, item),
            )
        except RuntimeError as err:
            return str(err) if str(err) in ("not_connected", "armed") else "no_answer"
        if self._maint_reads is None:
            self._maint_reads = {}
        self._maint_reads[(area, item)] = data
        if self._maint_item_edits is not None:
            self._maint_item_edits.pop((area, item), None)
        return None

    def _maint_item_values(self, area: str, item: int) -> dict[str, Any]:
        """Decoded panel values of one item, by setting key."""
        data = (self._maint_reads or {}).get((area, item)) or []
        reads = reads_for(area, item)
        values: dict[str, Any] = {}
        for setting in settings_for(area):
            raw = data[reads.index(setting.read(item))] if data else None
            values[setting.key] = setting.decode(raw)
        return values

    @staticmethod
    def _maint_field(setting: Setting, value: Any, default: Any) -> Any:
        if setting.kind == "number":
            return NumberSelector(NumberSelectorConfig(
                min=setting.minimum, max=setting.maximum, step=1,
                mode=NumberSelectorMode.BOX, unit_of_measurement=setting.unit,
            ))
        if setting.kind == "bits":
            assert setting.bits is not None
            return SelectSelector(SelectSelectorConfig(
                options=[{"value": str(n), "label": f"{n:02d} {name}"}
                         for n, name in setting.bits.items()],
                multiple=True, mode=SelectSelectorMode.LIST,
            ))
        assert setting.choices is not None
        keys = sorted({*setting.choices, value})
        return SelectSelector(SelectSelectorConfig(
            options=[{"value": str(k), "label": setting.describe(k)} for k in keys],
            mode=SelectSelectorMode.DROPDOWN,
        ))

    @staticmethod
    def _maint_form_value(setting: Setting, value: Any) -> Any:
        if setting.kind == "bits":
            return [str(n) for n in value]
        if setting.kind == "number":
            return value
        return str(value)

    async def async_step_maint_item(self, user_input: dict | None = None) -> FlowResult:
        area, item = self._maint_area, self._maint_item
        if user_input is not None:
            action = user_input.pop("action", "menu")
            if self._maint_item_edits is None:
                self._maint_item_edits = {}
            self._maint_item_edits[(area, item)] = user_input
            if action == "another":
                return await self.async_step_maint_pick()
            if action == "review":
                return await self.async_step_maintenance_review()
            if action == "close":
                return await self.async_step_maintenance_close()
            if action == "read_again":
                if error := await self._maint_read_item(area, item):
                    return self.async_abort(reason=f"maintenance_{error}")
                return await self.async_step_maint_item()
            return await self.async_step_maintenance_menu()

        if (area, item) not in (self._maint_reads or {}):
            if error := await self._maint_read_item(area, item):
                return self.async_abort(reason=f"maintenance_{error}")
        values = self._maint_item_values(area, item)
        edits = (self._maint_item_edits or {}).get((area, item), {})
        data = (self._maint_reads or {}).get((area, item)) or []
        reads = reads_for(area, item)
        rows = ["| Setting | On the panel | Section | Raw |", "|---|---|---|---|"]
        fields: dict[Any, Any] = {}
        for setting in settings_for(area):
            value = values[setting.key]
            address, count = setting.read(item)
            raw = data[reads.index((address, count))] if data else None
            raw_text = raw.hex(" ") if raw else "no answer"
            title = setting.title + ("" if setting.verified or "⚠️" in setting.title else " ⚠️")
            rows.append(
                f"| {title} | {setting.describe(value)} | {section_key(address)} | {raw_text} |"
            )
            if value is None:
                continue
            default = edits.get(setting.key, self._maint_form_value(setting, value))
            fields[vol.Required(setting.key, default=default)] = self._maint_field(
                setting, value, default,
            )
        fields[vol.Required("action", default="menu")] = SelectSelector(
            SelectSelectorConfig(
                options=["menu", "another", "review", "read_again", "close"],
                mode=SelectSelectorMode.LIST, translation_key="maintenance_item_action",
            ),
        )
        note = "" if any(v is not None for v in values.values()) else (
            "**The panel did not answer any setting here** (for example, a wired zone "
            "has no wireless options)."
        )
        return self.async_show_form(
            step_id="maint_item", data_schema=vol.Schema(fields),
            description_placeholders={
                "title": self._maint_item_title(area, item),
                "area": area,
                "table": "\n".join(rows),
                "note": note,
            },
        )

    def _maint_item_changes(self) -> list[str]:
        changes: list[str] = []
        for (area, item), edits in (self._maint_item_edits or {}).items():
            values = self._maint_item_values(area, item)
            for setting in settings_for(area):
                if setting.key not in edits or values.get(setting.key) is None:
                    continue
                old, new = values[setting.key], edits[setting.key]
                new = (
                    sorted(int(n) for n in new) if setting.kind == "bits"
                    else int(float(new))  # number fields come back as floats
                )
                if new == old:
                    continue
                changes.append(
                    f"{self._maint_item_title(area, item)}, {setting.title}: "
                    f"{setting.describe(old)} → {setting.describe(new)}"
                )
        return changes

    async def async_step_maintenance_close(
        self, user_input: dict | None = None,
    ) -> FlowResult:
        return self.async_abort(reason="maintenance_closed")
