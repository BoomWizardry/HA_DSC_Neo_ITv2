"""Auto-detect config flow for DSC Neo ITv2.

Flow:
  1. ``user``: listener host + port form
  2. ``wait``: start a one-shot listener; wait for a panel to connect;
                  capture its Integration ID; advance once the handshake
                  reaches the OpenSession step
  3. ``confirm``: show captured Integration ID; let user enter (or accept
                  the default) Type 2 access code + optional stored PIN;
                  wait for authenticated discovery before creating the entry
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

from . import PENDING_DISCOVERY, make_coordinator
from .const import (
    CONF_ENABLE_PANEL,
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
    DEFAULT_ENABLE_PANEL,
    DEFAULT_HOST,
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
    values: Mapping[str, Any], encryption_type: int | None = None, *, setup: bool = False,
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
        if not setup or encryption_type != 2:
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


async def _probe_first_panel(host: str, port: int, timeout: float = 240) -> dict[str, Any]:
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
        self._discovery_task: asyncio.Task | None = None
        self._remember_installer = False
        self._pending_data: dict[str, Any] = {}
        self._candidate = None
        self._expiry: asyncio.TimerHandle | None = None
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
                if user_input.get("show_instructions"):
                    return await self.async_step_prepare()
                return await self.async_step_wait()

        schema = vol.Schema({
            vol.Required(CONF_HOST, default=self._host): _HOST_SELECTOR,
            vol.Required(CONF_PORT, default=self._port): _PORT_SELECTOR,
            vol.Optional(
                "show_instructions", default=bool((user_input or {}).get("show_instructions"))
            ): bool,
        })
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors,
        )

    async def async_step_prepare(self, user_input: dict | None = None) -> FlowResult:
        """Allow keypad programming before opening the timed listener."""
        if user_input is not None:
            return await self.async_step_wait()
        return self.async_show_form(
            step_id="prepare",
            data_schema=vol.Schema({}),
            description_placeholders={"port": str(self._port), "hex_port": f"{self._port:04X}"},
        )

    async def async_step_retry(self, user_input: dict | None = None) -> FlowResult:
        """Keep the original address and port until the user chooses to retry."""
        if user_input is not None:
            if user_input.get("show_instructions"):
                return await self.async_step_prepare()
            return await self.async_step_wait()
        return self.async_show_form(
            step_id="retry",
            data_schema=vol.Schema({vol.Optional("show_instructions", default=False): bool}),
            description_placeholders={"host": self._host, "port": str(self._port)},
        )

    # ---- step 2: wait for panel connection ----

    async def async_step_wait(self, user_input: dict | None = None) -> FlowResult:
        """Advance automatically when the communicator announces itself."""
        if self._probe_task is None:
            self._probe_task = self.hass.async_create_task(
                self._run_probe(), name="dsc-config-probe",
            )
            if self._probe_task.done():
                return await self.async_step_detected()
        if self._probe_task.done():
            return self.async_show_progress_done(next_step_id="detected")
        return self.async_show_progress(
            step_id="wait",
            progress_action="listen",
            progress_task=self._probe_task,
            description_placeholders={"host": self._host, "port": str(self._port)},
        )

    async def _run_probe(self) -> dict[str, Any]:
        """Keep expected errors out of HA's progress task callback."""
        try:
            return await _probe_first_panel(self._host, self._port)
        except TimeoutError:
            return {"error": "timeout_no_panel"}
        except OSError as exc:
            _LOGGER.error("DSC config probe failed to bind: %s", exc)
            return {"error": "bind_failed"}
        except Exception:
            _LOGGER.exception("DSC config probe crashed")
            return {"error": "probe_failed"}

    async def async_step_detected(self, user_input: dict | None = None) -> FlowResult:
        """Consume the probe result once, after progress has ended."""
        info = self._probe_task.result()
        self._probe_task = None
        if info.get("error") == "timeout_no_panel":
            return await self.async_step_retry()
        if "error" in info:
            return self.async_abort(reason=info["error"])

        encryption_type = info.get("encryption_type")
        if encryption_type not in (1, 2):
            return self.async_abort(reason="unknown_encryption_type")
        self._integration_id = info["integration_id"]
        self._encryption_type = encryption_type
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
                CONF_ENABLE_PANEL: bool(user_input.get(CONF_ENABLE_PANEL, DEFAULT_ENABLE_PANEL)),
            }
            if not errors:
                if self._reconfigure_entry is not None:
                    return self.async_update_reload_and_abort(
                        self._reconfigure_entry,
                        data=data,
                        reason="reconfigure_successful",
                    )
                self._remember_installer = bool(user_input.get("remember_installer", False))
                self._pending_data = data
                return await self.async_step_discover()

        # Never suggest an installer credential on a new installation.
        prefill = user_input if user_input is not None else current
        extra: dict[Any, Any] = {}
        if self._reconfigure_entry is None:
            remember = bool(prefill.get("remember_installer", False))
            extra[vol.Optional("remember_installer", default=remember)] = bool
        panel_now = prefill.get(CONF_ENABLE_PANEL, DEFAULT_ENABLE_PANEL)
        extra[vol.Required(CONF_ENABLE_PANEL, default=bool(panel_now))] = bool
        return self.async_show_form(
            step_id="confirm",
            data_schema=_secrets_schema(
                prefill, self._encryption_type, setup=self._reconfigure_entry is None,
            ).extend(extra),
            errors=errors,
            description_placeholders={
                "integration_id": self._integration_id,
                "encryption_type": str(self._encryption_type),
            },
        )

    @callback
    def _discard_candidate(self) -> None:
        if self._expiry is not None:
            self._expiry.cancel()
            self._expiry = None
        if (panel := self._candidate) is not None:
            self._candidate = None
            self.hass.async_create_task(panel.async_stop())

    @callback
    def async_remove(self) -> None:
        """Release listeners when the user closes the wizard."""
        for task in (self._probe_task, self._discovery_task):
            if task is not None and not task.done():
                task.cancel()
        self._discard_candidate()
        self._pending_data = {}

    async def _discover(self) -> str | None:
        panel = make_coordinator(self.hass, self.flow_id, self._pending_data)
        panel.discovering = True
        self._candidate = panel
        try:
            async with asyncio.timeout(360):
                await panel.async_start()
                await panel.discovery_ready.wait()
                if panel.discovery_auth_failed:
                    return "discovery_auth"
                if panel.synchronization_summary()["status"] == "offline":
                    return "discovery_lost"
                if panel.installer_code and not panel.has_panel_config:
                    if not (panel.max_zones and panel.max_partitions):
                        return "discovery_dimensions"
                    return "discovery_config"
                # The last label request can still be in flight. Optional
                # labels and missing installer access must not block setup.
                for attempt in range(40):
                    summary = panel.synchronization_summary()
                    if summary["status"] == "offline":
                        return "discovery_lost"
                    if panel.has_panel_config:
                        labels = all(
                            z in panel.zone_labels for z, kind in panel.zone_definitions.items()
                            if kind
                        ) and all(
                            n in panel.partition_labels
                            for n, enabled in panel.partition_enabled.items() if enabled
                        )
                        if summary["status"] == "complete" and labels:
                            break
                    elif panel.zones and panel.partitions and attempt >= 12:
                        break
                    await asyncio.sleep(0.25)
                if panel.synchronization_summary()["status"] == "offline":
                    return "discovery_lost"
                # A browser can disappear between progress and finish.
                self._expiry = asyncio.get_running_loop().call_later(120, self._discard_candidate)
                return None
        except TimeoutError:
            return "discovery_timeout"
        except OSError:
            return "bind_failed"
        except Exception:
            _LOGGER.exception("DSC setup discovery failed")
            return "probe_failed"
        finally:
            if self._expiry is None and self._candidate is panel:
                self._candidate = None
                await panel.async_stop()

    async def async_step_discover(self, user_input: dict | None = None) -> FlowResult:
        """Keep HA's assignment dialog behind authenticated discovery."""
        starting = self._discovery_task is None
        if starting:
            self._discovery_task = self.hass.async_create_task(self._discover())
        if starting or not self._discovery_task.done():
            return self.async_show_progress(
                step_id="discover", progress_action="discover",
                progress_task=self._discovery_task,
            )
        return self.async_show_progress_done(next_step_id="finish")

    async def async_step_finish(self, user_input: dict | None = None) -> FlowResult:
        """Transfer listener ownership without reconnecting the communicator."""
        error = self._discovery_task.result()
        panel = self._candidate
        if error or panel is None or panel.synchronization_summary()["status"] == "offline":
            self._discard_candidate()
            return self.async_abort(reason=error or "discovery_lost")
        if not self._remember_installer:
            self._pending_data[CONF_INSTALLER_CODE] = ""
            panel.installer_code = None
        self._abort_if_unique_id_configured()
        pending = self.hass.data.setdefault(PENDING_DISCOVERY, {})
        key = self._integration_id
        if key in pending:
            self._discard_candidate()
            return self.async_abort(reason="already_configured")
        if self._expiry is not None:
            self._expiry.cancel()
        self._candidate = None

        def expire() -> None:
            if key in pending and pending[key][1] is panel:
                pending.pop(key)
                self.hass.async_create_task(panel.async_stop())

        timer = asyncio.get_running_loop().call_later(60, expire)
        pending[key] = (self._pending_data, panel, timer)
        return self.async_create_entry(title=f"DSC Neo {key}", data=self._pending_data)


class DscNeoOptionsFlow(config_entries.OptionsFlow):
    """In-place editor for existing config entries.

    Accessed via the gear icon on the integration card. Lets the user
    update keys/codes (e.g. add an installer code after the integration
    was first set up without one) without removing and re-adding.

    ``config_entry`` is provided by the base class; assigning it here
    would raise, because Home Assistant made it a read-only property.
    """

    async def async_step_init(self, user_input: dict | None = None) -> FlowResult:
        """Settings form. Panel maintenance lives on the DSC Panel sidebar page."""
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
                        CONF_ENABLE_PANEL: bool(
                            user_input.get(CONF_ENABLE_PANEL, DEFAULT_ENABLE_PANEL)),
                    },
                )
                return self.async_create_entry(title="", data={})

        schema = _secrets_schema(user_input or current, encryption_type)
        pin_use_now = (user_input or current).get(CONF_PIN_USE) or PIN_USE_BOTH
        stay_now = (user_input or current).get(CONF_STAY_ARMING) or STAY_ARMING_NORMAL
        schema = schema.extend({
            vol.Required(CONF_PIN_USE, default=pin_use_now): _PIN_USE_SELECTOR,
            vol.Required(CONF_STAY_ARMING, default=stay_now): _STAY_ARMING_SELECTOR,
            vol.Required(CONF_ENABLE_PANEL, default=bool(
                (user_input or current).get(CONF_ENABLE_PANEL, DEFAULT_ENABLE_PANEL))): bool,
        })
        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            errors=errors,
        )
