"""Per-config-entry coordinator.

Owns the long-lived :class:`ITv2Server`, holds cached panel state
(zones, partitions, labels, connection status), and dispatches HA
signals when state changes.

One instance per HA config entry (one panel).
"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
import contextlib
from dataclasses import dataclass
import datetime as _dt
import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later

from .alarm_trace import AlarmTrace, BypassOutcome, TraceStep
from .bypass_policy import allows_bypass_control
from .const import (
    COMMAND_OUTPUT_PGM_TYPES,
    CONF_USER_PIN,
    CONN_STATE_CONNECTED,
    CONN_STATE_DISCONNECTED,
    CONN_STATE_FAILED,
    CONN_STATE_HANDSHAKING,
    DOMAIN,
    EVENT_ARM,
    EVENT_DISARM,
    EVENT_FIRE_PRE_ALERT,
    EVENT_PARTITION_ALARM,
    EVENT_TROUBLE_CHANGE,
    EVENT_USER_ACTIVITY,
    EVENT_ZONE_CHANGE,
    MANUFACTURER,
    MAX_PGM_TO_PROBE,
    MODEL,
    SIGNAL_CONNECTION_UPDATE,
    SIGNAL_NEW_ZONE,
    SIGNAL_PARTITION_UPDATE,
    SIGNAL_RELOAD_UPDATE,
    SIGNAL_TROUBLE_UPDATE,
    SIGNAL_ZONE_UPDATE,
    SIGNAL_ZONES_CHANGED,
    SIGNAL_ZONES_PRUNED,
)
from .devices import partition_device, refresh_child, zone_device
from .dsc_itv2.commands import METADATA_ONLY_COMMANDS, Command
from .dsc_itv2.enums import (
    ArmingMode,
    PartitionReadyStatus,
    PartitionStatus1,
    ProgrammingLeadInOutType,
    ProgrammingMode,
    ZoneStatusFlags,
)
from .dsc_itv2.messages import (
    TROUBLE_GROUP_LABELS,
    CommandError,
    CommandRequestMessage,
    CommandResponse,
    ConfigurationEnter,
    ConfigurationExit,
    ConfigurationWriteTimeAndDate,
    ConnectionPoll,
    ConnectionSystemCapabilities,
    DefaultMessage,
    ModuleControlCommandOutput,
    ModulePartitionStatus,
    ModuleStatusDoorChimeStatus,
    ModuleStatusSystemTroubleStatusNew,
    ModuleStatusTroubleDetailNotification,
    ModuleStatusZoneAlarmStatus,
    ModuleStatusZoneBypassStatus,
    ModuleZoneStatus,
    MultipleMessagePacket,
    NotificationArmDisarm,
    NotificationBufferOverload,
    NotificationChimeBroadcast,
    NotificationDateTimeBroadcast,
    NotificationEntryDelay,
    NotificationExitDelay,
    NotificationLabelText,
    NotificationLifestyleZoneStatus,
    NotificationPartitionAlarmMemory,
    NotificationPartitionBypassStatus,
    NotificationPartitionReadyStatus,
    NotificationPartitionTroubleStatus,
    PartitionArm,
    PartitionDisarm,
    PowerFault,
    ProgrammingLeadInOut,
    ResponseTimeAndDate,
    SectionRead,
    SectionReadResponse,
    SingleZoneBypassStatus,
    encode_message,
)
from .dsc_itv2.server import ITv2Connection, ITv2Server
from .dsc_itv2.session import (
    Closed,
    Connected,
    ConnectionSettings,
    Failed,
    Notification,
)
from .repairs import (
    clear_all_trouble_issues,
    clear_auth_failed_issue,
    is_auth_failure_reason,
    report_enrollment_change,
    set_auth_failed_issue,
    sync_trouble_issues,
)
from .storage import CachedPanelConfig, PanelConfigStore
from .wireless_profiles import decode_wireless_prefix, enrollment_fingerprint
from .zone_definitions import BURGLARY_DEFINITIONS, FIRE_DEFINITIONS

_LOGGER = logging.getLogger(__name__)
_TIMING = logging.getLogger(f"{__package__}.timing")

# Seconds between one installer session's exit and the next one's enter,
# and the pause before the single retry after a code-16 refusal.
CONFIG_SESSION_GAP = 1.0
CONFIG_RETRY_PAUSE = 2.0

# Seconds to wait before re-reading zone status after a disarm, a partition
# bypass change or a bypass write, so the panel has applied the change.
ZONE_REFRESH_DELAY = 3.0
PRE_DISARM_MAP_WINDOW = 0.25
ARM_COMPLETION_WINDOW = 0.5
ARM_START_WINDOW = 0.25
# Local freshness limit only. A missing exit cannot confirm a clear.
INSTALLER_NOTICE_TTL = 15 * 60
BYPASS_CONFIRM_TIMEOUT = 8.0
BYPASS_PHASE_TIMEOUT = 0.5


@dataclass
class StartupAttempt:
    """Only relative arrival time and a fixed handshake outcome survive."""

    incoming_ms: int
    outcome: str = "pending"

    def finish(self, event: Connected | Closed | Failed) -> None:
        if isinstance(event, Connected):
            self.outcome = "connected"
        elif isinstance(event, Closed):
            self.outcome = "closed"
        elif event.reason == (
            "unexpected Connection_Open_Session (0x060a) "
            "in state AWAITING_OPEN_SESSION_ECHO_ACK"
        ):
            self.outcome = "repeated_open"
        else:
            self.outcome = "failed"


@dataclass
class ZoneState:
    number: int
    label: str | None = None
    is_open: bool = False
    is_tamper: bool = False
    is_trouble: bool = False
    is_low_battery: bool = False
    is_alarm: bool = False
    is_bypassed: bool = False
    raw_status: int = 0
    tamper_reported: bool = False
    battery_reported: bool = False
    open_reported: bool = False
    bypass_reported: bool = False


# Notifications use sequential codes, snapshots use the low five status bits.
_READY_NOTIFICATION = {
    PartitionReadyStatus.ReadyToArm: "ready",
    PartitionReadyStatus.ReadyToForceArm: "ready_to_force_arm",
    PartitionReadyStatus.NotReadyToArm: "not_ready",
}
_READY_SNAPSHOT = {
    PartitionStatus1.ReadyToArm: "ready",
    PartitionStatus1.ReadyToForceArm: "ready_to_force_arm",
    PartitionStatus1.NotReadyToArm: "not_ready",
}


@dataclass
class PartitionState:
    number: int
    label: str | None = None
    raw_status1: int = 0
    raw_status2: int = 0
    raw_status3: int = 0
    is_armed: bool = False
    from dataclasses import field as _status_field
    arm_state_received: bool = _status_field(default=False, kw_only=True)
    alarm_status_received: bool = _status_field(default=False, kw_only=True)
    pre_alert_status_received: bool = _status_field(default=False, kw_only=True)
    snapshot_received: bool = _status_field(default=False, kw_only=True)
    quiet_since: float | None = _status_field(default=None, kw_only=True)
    exit_ended_at: float | None = _status_field(default=None, kw_only=True)
    arming_mode: int = 0
    is_ready: bool = False
    readiness: str = _status_field(default="unknown", kw_only=True)
    is_in_alarm: bool = False          # alarm_bit or alarm_latched
    alarm_bit: bool = False            # ModulePartitionStatus status2 & 0x01
    alarm_latched: bool = False        # Alarm in memory turned on while connected
    memory_known: bool = False         # first Alarm-in-memory value seen (a restore)
    is_fire_alarm: bool = False        # inferred from active fire zones
    is_burglary_alarm: bool = False    # inferred from active intrusion zones
    is_alarm_in_memory: bool = False
    is_entry_delay: bool = False
    is_exit_delay: bool = False
    is_quick_exit: bool = False
    is_fire_pre_alert: bool = False
    is_walk_test: bool = False
    is_programming_mode: bool = False
    is_door_chime_enabled: bool = False
    chime_reported: bool = False
    is_audible_bell: bool = False
    is_trouble: bool = False
    is_bypassed: bool = False
    exit_delay_seconds: int = 0
    entry_delay_seconds: int = 0
    last_user_id: int | None = None

    @property
    def alarm_kind_unknown(self) -> bool:
        return self.is_in_alarm and not (self.is_fire_alarm or self.is_burglary_alarm)


@dataclass
class TroubleState:
    """System-wide trouble bitmap, indexed by 1-based group ID.

    Each value is the raw bitmap byte for that group. A non-zero byte
    means the group has at least one active sub-item. Group labels and
    sub-item meanings come from the HS2032 ``[*][2]`` Trouble menu;
    see ``TROUBLE_GROUP_LABELS`` in ``dsc_itv2.messages``.
    """
    groups: dict[int, int] = None  # type: ignore[assignment]
    ac_failure: bool | None = None
    battery_missing: bool | None = None

    def __post_init__(self) -> None:
        if self.groups is None:
            self.groups = {}

    @property
    def any_active(self) -> bool:
        return any(v != 0 for v in self.groups.values())

    def is_group_active(self, group_id: int) -> bool | None:
        """An omitted group has no confirmed trouble state."""
        value = self.groups.get(group_id)
        return bool(value) if value is not None else None


# Typed config entry alias. With ``ConfigEntry[DscNeoCoordinator]`` HA's
# generic ConfigEntry exposes ``entry.runtime_data`` as the coordinator
# itself, eliminating the ``hass.data[DOMAIN][entry_id]`` indirection.
if TYPE_CHECKING:
    DscNeoConfigEntry = ConfigEntry["DscNeoCoordinator"]
else:
    DscNeoConfigEntry = ConfigEntry



def clean_label(label: str | None) -> str:
    """Collapse the padding of a panel label.

    Keypad labels are two 16-character LCD lines, so a zone label arrives
    as e.g. ``"Zone 1          Agter Deur"``; HA names want single spaces.
    """
    return " ".join((label or "").split())


PROBE_CAPTURE_MAX = 500


def _capture_row(event: Notification) -> dict[str, Any]:
    """One inbound message for the probe file: command, type, raw body."""
    body = event.body
    if not body and event.decoded is not None:
        try:
            body = encode_message(event.decoded)[1]
        except Exception:
            body = getattr(event.decoded, "data", b"") or b""
    command = int(event.command) or int(getattr(event.decoded, "COMMAND", 0) or 0)
    return {"command": f"0x{command:04x}", "type": event.command_name,
            "body": bytes(body).hex(" ")}


class DscNeoCoordinator:
    """Owns one TL280 listener and the cached panel state."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        settings: ConnectionSettings,
        host: str,
        port: int,
        installer_code: str | None = None,
    ) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self.discovering = False
        self.discovery_auth_failed = False
        self.discovery_ready = asyncio.Event()
        self.parent_device_id: str | None = None
        self.settings = settings
        self.host = host
        self.port = port
        self.installer_code = installer_code or None
        self._bypass_lock = asyncio.Lock()
        self._bypass_confirmation: tuple[int, bool, asyncio.Event] | None = None
        # Installer sessions back to back: the panel answers "not in the
        # correct programming mode" (code 16) when a new session starts
        # right after the previous exit (seen 2026-12-12), so wait a little.
        self._last_config_exit = 0.0
        self._last_session_codes: list[int] = []
        # Panel maintenance (E7): futures waiting for a SectionReadResponse,
        # keyed by section address.
        self._section_waiters: dict[tuple[int, ...], asyncio.Future[SectionReadResponse]] = {}
        self._pending_config: dict[tuple[int, int], SectionReadResponse | None] | None = None
        self._section_capture: list[tuple[tuple[int, ...], bytes]] | None = None
        self._response_capture: list[int] | None = None
        # Configuration reads other than sections (users, schedules, event
        # log): futures waiting for the next inbound message of a type. A
        # non-zero CommandResponse resolves them with the refusal code.
        self._msg_waiters: dict[type, asyncio.Future[Any]] = {}
        # Every inbound message while the read-only probe runs (probe.py).
        self._probe_capture: list[dict[str, Any]] | None = None

        self.zones: dict[int, ZoneState] = {}
        self._zone_snapshots: set[int] = set()
        # A map can precede zone discovery. Its bits do not establish zone existence.
        self._pending_bypasses: dict[int, bool] = {}
        self.partitions: dict[int, PartitionState] = {}
        self.zone_labels: dict[int, str] = {}
        self.partition_labels: dict[int, str] = {}
        self.user_labels: dict[int, str] = {}
        # System-wide trouble bitmap (from ModuleStatus_System_Trouble_Status_New).
        # The panel pushes this unsolicited; we never request it. That means
        # the bitmap stays at its default until the panel volunteers a
        # snapshot, so these sensors can read clear on a fresh connection
        # even if a trouble is active. Surfaced as diagnostic binary_sensors.
        self.trouble: TroubleState = TroubleState()
        # Most-recent panel-reported date/time, taken from the panel's
        # periodic NotificationDateTimeBroadcast pushes. ``None`` means we
        # haven't received one yet.
        self.panel_datetime: _dt.datetime | None = None

        self.connection_state: str = CONN_STATE_DISCONNECTED
        self.panel_firmware: str | None = None
        self.panel_session_id: str | None = None
        # Encryption type of the live session (1 or 2), from the handshake.
        self.encryption_type: int | None = None
        # Partitions showing an assumed exit delay right after arming, until
        # the panel's exit-delay notification confirms it (or the timer
        # runs out). Value: the timer's cancel callback.
        self._pending_arm_events: dict[int, tuple[NotificationArmDisarm, Any]] = {}
        self._provisional_exit: dict[int, Any] = {}
        # A cancel callback marks an active installer notice. None means expired.
        self._installer_notices: dict[int, Callable[[], None] | None] = {}
        # Populated by ConnectionSystemCapabilities response on connect.
        self.max_zones: int = 0
        self.max_partitions: int = 0
        self.max_users: int = 0
        # Populated by reading installer-mode sections (requires installer code).
        # When non-empty, entity creation can filter to enabled items only.
        # Map: zone_number -> zone_definition byte (0 = NullZone = disabled).
        self.zone_definitions: dict[int, int] = {}
        self.wireless_prefixes: dict[int, str] = {}
        self._enrollment_fingerprints: dict[int, str] = {}
        self.enrollment_changed: dict[int, bool] = {}
        # Map: partition_number -> bool (True = enabled, False = disabled).
        self.partition_enabled: dict[int, bool] = {}
        # Map: partition_number -> sorted list of zone numbers assigned to it,
        # decoded from sections [201]..[208] (partition-zone assignment bitmap).
        # An empty list means "no zones assigned" (rare). A missing key means
        # "we never read this section for this partition" and consumers should
        # fall back to the legacy heuristic.
        self.assignment_encoding: str | None = None
        self.zone_partition_assignment: dict[int, list[int]] = {}
        # Map: zone_number -> functional-attribute byte (section [002][N] byte 0).
        self.zone_attributes_functional: dict[int, int] = {}
        # Map: zone_number -> physical-attribute byte  (section [002][N] byte 1).
        self.zone_attributes_physical: dict[int, int] = {}
        # Map: zone_number -> event-reporting byte    (section [307][N]).
        self.zone_event_reporting: dict[int, int] = {}
        # Map: pgm_number -> PGM type code (section [009][N], 100 = Null PGM).
        # PGM numbering is global across onboard + expansion modules.
        self.pgm_types: dict[int, int] = {}
        # Map: pgm_number -> partition number 1-8 (section [007][N], 0 if
        # unassigned). Only applies to PGM types that support
        # multi-partition operation (e.g. command outputs); for other
        # types the value is meaningless.
        self.pgm_partition_assignment: dict[int, int] = {}
        # True once the installer-mode section read finished successfully.
        self.has_panel_config: bool = False
        # Timestamp of the cached pull (ISO-8601 string). Surfaced as
        # an attribute on the connection-state sensor.
        self.panel_config_fetched_at: str | None = None

        self._server: ITv2Server | None = None
        self._active_conn: ITv2Connection | None = None
        self._pending_handshakes = 0
        self._listener_ready: float | None = None
        self._listener_setup_ms: int | None = None
        self._first_incoming: float | None = None
        # Lifetime of this coordinator, including reconnects. No message bodies.
        self.messages_seen = 0
        self.enrollment_status_seen = 0
        self.device_enrollment_seen = 0
        self.section_replies_seen = 0
        self._incoming_count = 0
        self.startup_attempts: list[StartupAttempt] = []
        self._session_started: float | None = None
        self._session_ready: float | None = None
        self._coverage_ms: int | None = None
        self._tasks: set[asyncio.Task] = set()
        self._zone_refresh_task: asyncio.Task | None = None
        self._timing_start: float | None = None
        self._timing_attempt = 0
        self._bypass_menu_wait: tuple[ITv2Connection, int, int, asyncio.Event] | None = None
        self._bypass_checks: set[int] = set()
        self._clear_map_at: float | None = None
        self._disarm_checks: set[int] = set()
        self._zone_alarm_checks: set[int] = set()
        self.recorder = AlarmTrace()
        self._stop_event_unsub = None
        # Persistent storage for installer-mode-derived data.
        self._store: PanelConfigStore = PanelConfigStore(hass, entry_id)
        # Label responses arrive asynchronously and can trail the request that
        # triggered the panel-config save. Debounce follow-up writes so late
        # batches are persisted without writing HA storage once per label.
        self._label_cache_save_task: asyncio.Task | None = None
        # Set to True by async_reload_panel_config() to force the next
        # _initial_state_pull to re-enter installer mode even if cached.
        self._force_reload_config: bool = False
        self._reload_id = 0
        self.reload_status = "idle"
        self.reload_error: str | None = None

        # Reconnect-storm dampening: log a summary instead of N warnings
        # if the panel keeps reconnecting and failing within a short
        # window. ``_failure_window_start`` resets after FAILURE_WINDOW
        # seconds of quiet.
        self._failure_count_in_window: int = 0
        self._failure_window_start: float = 0.0
        self.FAILURE_WINDOW: float = 60.0
        self.FAILURE_WARN_EVERY: int = 5

        # Allow two heartbeat opportunities before the transport's
        # independent 130-second receive deadline.
        self.HEARTBEAT_INTERVAL: float = 60.0

    # ---- lifecycle ----

    async def async_adopt(self, entry_id: str) -> None:
        """Attach the live setup session to its permanent HA entry."""
        self.entry_id = entry_id
        self._store = PanelConfigStore(self.hass, entry_id)
        self.discovering = False
        if self.trouble.groups:
            active = {k for k, v in self.trouble.groups.items() if v}
            sync_trouble_issues(self.hass, entry_id, active, reported=set(self.trouble.groups))
        if self.has_panel_config:
            await self._save_cache_now()

    async def async_start(self) -> None:
        if self._server is not None:
            return
        started = time.monotonic()
        # Hydrate cached panel config so entities can self-filter even
        # before the first panel connection happens.
        cached = CachedPanelConfig() if self.discovering else await self._store.async_load()
        if not cached.is_empty:
            self._apply_cached_config(cached)
            _LOGGER.info(
                "Loaded cached panel config: %d enabled zones, %d enabled partitions (fetched %s)",
                sum(1 for d in self.zone_definitions.values() if d != 0),
                sum(1 for e in self.partition_enabled.values() if e),
                self.panel_config_fetched_at,
            )
            self.async_prune_stale_entities()
        self._server = ITv2Server(self.settings, host=self.host, port=self.port)
        await self._server.start()
        self.startup_attempts.clear()
        self._listener_ready = time.monotonic()
        self._listener_setup_ms = round((self._listener_ready - started) * 1000)
        self._first_incoming = None
        self._incoming_count = 0
        _LOGGER.info(
            "DSC Neo coordinator listening on %s:%d (entry %s)",
            self.host, self._server.port, self.entry_id,
        )
        self._spawn(self._accept_loop(), name="dsc-accept")
        self._stop_event_unsub = self.hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STOP, self._async_on_ha_stop,
        )

    async def _async_on_ha_stop(self, _event: Event) -> None:
        """Close the listener and the panel link when HA shuts down.

        A coroutine function, so HA runs it on the event loop. (A plain
        lambda was run in a worker thread, where async_create_task is not
        allowed, so the shutdown never happened: backlog B13.)
        """
        # A once-listener removes itself when it fires; don't remove it again.
        self._stop_event_unsub = None
        await self.async_stop()

    async def async_stop(self) -> None:
        self.recorder.clear()
        self.startup_attempts.clear()
        self._clear_arm_timers()
        if self._stop_event_unsub is not None:
            self._stop_event_unsub()
            self._stop_event_unsub = None
        for task in list(self._tasks):
            task.cancel()
        for task in list(self._tasks):
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks.clear()
        if self._server is not None:
            await self._server.stop()
            self._server = None
        self._active_conn = None
        self._update_connection_state(CONN_STATE_DISCONNECTED)
        # Drop any open Repairs prompts - they're stale once we unload.
        clear_all_trouble_issues(self.hass, self.entry_id)

    # ---- send API ----

    async def async_arm_partition(
        self, partition: int, mode: ArmingMode, access_code: str = "",
    ) -> None:
        conn = self._require_connected()
        msg = PartitionArm(
            command_sequence=0, partition=partition,
            arm_mode=int(mode), access_code=access_code or "",
        )
        await conn.send_message(msg)

    async def async_disarm_partition(self, partition: int, access_code: str) -> None:
        conn = self._require_connected()
        msg = PartitionDisarm(
            command_sequence=0, partition=partition, access_code=access_code,
        )
        await conn.send_message(msg)

    def _timing(self, event: str, *fields: int) -> None:
        """Only fixed event names and explicitly selected numeric fields."""
        if self._timing_start is None or not _TIMING.isEnabledFor(logging.DEBUG):
            return
        elapsed = time.monotonic() - self._timing_start
        if elapsed > 15:
            self._timing_start = None
            return
        _TIMING.debug(
            "DSC timing #%d +%.1fms %s",
            self._timing_attempt, elapsed * 1000, event % fields,
        )

    def _timing_received(self, msg: object) -> None:
        """Observe decoded events, including bundled ones, without serializing them."""
        if isinstance(msg, ProgrammingLeadInOut):
            self._timing(
                "RX menu partition=%d phase=%d access=%d mode=%d",
                msg.partition, msg.programming, msg.access, msg.mode,
            )
        elif isinstance(msg, SingleZoneBypassStatus):
            self._timing("RX bypass zone=%d state=%d", msg.zone_number, msg.bypass_status)
        elif isinstance(msg, ModuleStatusZoneBypassStatus):
            self._timing("RX bypass map")
        elif isinstance(msg, ModuleZoneStatus):
            self._timing("RX zone snapshot")
        elif isinstance(msg, CommandResponse):
            self._timing("RX response sequence=%d code=%d", msg.command_sequence, msg.response_code)
        elif isinstance(msg, CommandError):
            self._timing("RX error code=%d", msg.nack_code)

    async def _wait_bypass_phase(self, signal: asyncio.Event) -> None:
        """Advance on a correlated report, retaining the old delay as a ceiling."""
        try:
            async with asyncio.timeout(BYPASS_PHASE_TIMEOUT):
                await signal.wait()
        except TimeoutError:
            self._timing("phase timeout")

    def _receive_bypass_menu(self, msg: ProgrammingLeadInOut) -> None:
        pending = self._bypass_menu_wait
        if pending is None:
            return
        conn, partition, phase, signal = pending
        if (
            conn is self._active_conn and conn.is_open
            and msg.partition == partition and msg.programming == phase
            and msg.access == 0 and msg.mode == int(ProgrammingMode.UserBypassProgramming)
        ):
            signal.set()

    async def async_bypass_zone(
        self, partition: int, zone: int, bypass: bool, *, user_code: str | None = None,
        from_switch: bool = False, toggle: bool = False,
    ) -> None:
        """Write a bypass inside the normal user bypass menu ([*][1]).

        The panel silently ignores a standalone bypass write. Enter User
        Bypass Programming with a per-call PIN or the stored user PIN (empty if none is
        stored, for panels whose bypass menu needs no code), write, and
        always exit the menu if it was entered. Sessions are serialized so
        concurrent requests never interleave. This never enters installer
        programming. (smarjancic 1.0.1 + upstream PR #10 by greattypo.)
        """
        from .dsc_itv2.messages import SingleZoneBypassWrite

        if user_code is None:
            entry = self.hass.config_entries.async_get_entry(self.entry_id)
            pin = ((entry.data.get(CONF_USER_PIN, "") if entry else "") or "").strip()
        elif user_code.isascii() and user_code.isdigit() and 4 <= len(user_code) <= 6:
            pin = user_code
        else:
            raise RuntimeError("Invalid user code format")
        if not pin:
            _LOGGER.debug(
                "Zone %d bypass=%s: no user PIN stored; entering the bypass "
                "menu without a code (the panel may reject it)",
                zone, bypass,
            )
        original_conn = self._active_conn
        async with self._bypass_lock:
            # A queued toggle depends on the state seen in the original session.
            if toggle:
                current = self.zone_bypass_state(zone)
                if (
                    self._active_conn is not original_conn
                    or current is None or current == bypass
                ):
                    raise RuntimeError("Zone bypass state changed. Check the switch and retry.")
            # A full read may have changed eligibility while a control waited.
            # The explicit bypass_zone service has its own contract.
            if (from_switch or user_code is not None) and (
                not self.is_zone_enabled(zone)
                or not allows_bypass_control(
                    self.zone_definitions.get(zone), self.zone_attributes_functional.get(zone),
                )
            ):
                raise RuntimeError("Zone is no longer eligible for bypass controls")
            if user_code is not None:
                part = self.partitions.get(partition)
                if (
                    not part or not part.arm_state_received or part.is_armed
                    or part.is_exit_delay or part.is_entry_delay or part.is_in_alarm
                    or not self.is_partition_enabled(partition)
                    or zone not in self.zone_partition_assignment.get(partition, [])
                    or not self.has_zone_snapshot(zone) or zone not in self.zones
                    or self.zones[zone].is_bypassed == bypass
                ):
                    raise RuntimeError("Zone or partition state changed")
            conn = self._require_connected()
            self._timing_start = None
            if _TIMING.isEnabledFor(logging.DEBUG):
                self._timing_attempt += 1
                self._timing_start = time.monotonic()
                self._timing("TX enter partition=%d", partition)
            confirmed = asyncio.Event()
            lead_in = asyncio.Event()
            lead_out = asyncio.Event()
            self._bypass_menu_wait = (conn, partition, 0, lead_in)
            try:
                entered = False
                try:
                    await conn.send_message(ConfigurationEnter(
                        command_sequence=0, partition=partition,
                        programming_mode=int(ProgrammingMode.UserBypassProgramming),
                        access_code=pin,
                        read_write=1,   # ReadWrite
                    ))
                    entered = True
                    await self._wait_bypass_phase(lead_in)
                    self._bypass_menu_wait = None
                    if self._active_conn is not conn or not conn.is_open:
                        raise ConnectionError("Panel connection changed during bypass entry")
                    # The panel may reply before the write returns or the menu exits.
                    self._bypass_confirmation = (zone, bypass, confirmed)
                    self._timing("TX bypass zone=%d state=%d", zone, int(bypass))
                    write = SingleZoneBypassWrite(
                        command_sequence=0, partition=partition,
                        zone_number=zone, bypass_state=1 if bypass else 0,
                    )
                    self.recorder.capture(self, write)
                    await conn.send_message(write)
                    await self._wait_bypass_phase(confirmed)
                finally:
                    if entered and conn.is_open:
                        self._bypass_menu_wait = (conn, partition, 1, lead_out)
                        self._timing("TX exit partition=%d", partition)
                        await conn.send_message(ConfigurationExit(
                            command_sequence=0, partition=partition,
                        ))
                # Keep the lock for panel cleanup when menu notifications are supported.
                if lead_in.is_set() and conn.is_open and self._active_conn is conn:
                    await self._wait_bypass_phase(lead_out)
                self._bypass_menu_wait = None
                if not confirmed.is_set():
                    self._timing("recovery scheduled")
                    self._schedule_zone_status_refresh("bypass write")
                try:
                    async with asyncio.timeout(BYPASS_CONFIRM_TIMEOUT):
                        await confirmed.wait()
                except TimeoutError:
                    self.recorder.capture(self, BypassOutcome.BYPASS_TIMEOUT)
                    guidance = (
                        "Check the keypad, zone eligibility and user PIN permissions."
                        if pin else
                        "Check the keypad. No user PIN was sent. If your panel requires "
                        "one for bypassing, set Stored user PIN in the integration options."
                    )
                    raise RuntimeError(
                        f"Zone {zone} on partition {partition}: bypass change unconfirmed. {guidance}"
                    ) from None
                if self._active_conn is not conn or not conn.is_open:
                    raise RuntimeError("Panel connection changed during bypass confirmation")
                self.recorder.capture(self, BypassOutcome.BYPASS_CONFIRMED)
                self._timing("confirmed")
            finally:
                self._bypass_menu_wait = None
                self._timing("finished")
                self._bypass_confirmation = None

    @callback
    def _confirm_bypass_report(self, zone: int, bypass: bool) -> None:
        pending = self._bypass_confirmation
        if pending is not None and pending[:2] == (zone, bypass):
            if not pending[2].is_set():
                self._timing("matching report")
            pending[2].set()

    def _check_maintenance_allowed(
        self, expected: ITv2Connection | None = None,
    ) -> ITv2Connection:
        conn = self._active_conn
        if conn is None or not conn.is_open or (expected is not None and conn is not expected):
            raise RuntimeError("not_connected")
        if any(p.is_armed or p.is_exit_delay for p in self.partitions.values()):
            raise RuntimeError("armed")
        return conn

    @contextlib.asynccontextmanager
    async def _read_only_session(
        self, conn: ITv2Connection, access_code: str, mode: ProgrammingMode,
    ) -> AsyncIterator[tuple[list[tuple[tuple[int, ...], bytes]], list[int]]]:
        """Keep the lock and reply captures active through programming exit."""
        async with self._bypass_lock:
            # Both waits can outlive the connection or the disarmed state.
            self._check_maintenance_allowed(conn)
            pause = CONFIG_SESSION_GAP - (time.monotonic() - self._last_config_exit)
            if pause > 0:
                await asyncio.sleep(pause)
                self._check_maintenance_allowed(conn)
            self._section_capture = []
            self._response_capture = []
            try:
                self.recorder.capture(self, TraceStep.PROGRAMMING_BEGIN)
                await conn.send_message(ConfigurationEnter(
                    command_sequence=0, partition=1,
                    programming_mode=int(mode),
                    access_code=access_code,
                    read_write=0,   # ReadOnlyMode: never writes
                ))
                try:
                    self.recorder.capture(self, TraceStep.ENTER_SENT)
                    await asyncio.sleep(0.5)
                    yield self._section_capture, self._response_capture
                    self.recorder.capture(self, TraceStep.READ_BODY_RETURNED)
                finally:
                    if conn.is_open:
                        await conn.send_message(ConfigurationExit(
                            command_sequence=0, partition=1,
                        ))
                        self.recorder.capture(self, TraceStep.EXIT_SENT)
                    else:
                        self.recorder.capture(self, TraceStep.EXIT_OFFLINE)
                    self._last_config_exit = time.monotonic()
            finally:
                self._last_session_codes = list(self._response_capture or [])
                self._section_capture = None
                self._response_capture = None
                self.recorder.capture(self, TraceStep.SESSION_CLEANUP)

    async def _read_sections_session(
        self,
        conn: ITv2Connection,
        installer_code: str,
        reads: list[tuple[tuple[int, ...], int]],
        timeout: float,
        wireless_meta: dict[tuple[int, ...], dict[str, int | None]] | None = None,
    ) -> tuple[list[bytes | None], list[tuple[tuple[int, ...], bytes]], list[int]]:
        """One read-only installer session: read each (address, count).

        Returns the data per read (``None`` = no answer), every
        SectionReadResponse that arrived during the session (also ones
        whose address did not match a request) and every non-zero
        CommandResponse code. Raises ``RuntimeError("no_answer")`` when
        the first read gets no answer. Always exits installer mode.
        Never writes (ConfigurationEnter with read_write=0).
        """
        results: list[bytes | None] = []
        async with self._read_only_session(
            conn, installer_code, ProgrammingMode.InstallersProgramming,
        ) as (sections, codes):
            loop = asyncio.get_running_loop()
            for n, (address, count) in enumerate(reads):
                if not conn.is_open:
                    break
                future: asyncio.Future[SectionReadResponse] = loop.create_future()
                self._section_waiters[address] = future
                try:
                    await conn.send_message(SectionRead(
                        command_sequence=0, section_address=address, count=count,
                    ))
                    try:
                        reply = await asyncio.wait_for(future, timeout)
                    except TimeoutError:
                        reply = None
                finally:
                    self._section_waiters.pop(address, None)
                data = None if reply is None else bytes(reply.section_data or b"")
                if (
                    wireless_meta is not None and len(address) == 3
                    and address[0] == 804 and 1 <= address[1] <= 128
                    and address[2] in (1, 2, 3, 16)
                ):
                    wireless_meta[address] = {
                        "module": reply.module if reply else None,
                        "index": reply.index if reply else None,
                        "count": reply.count if reply else None,
                        "length": len(data) if data is not None else None,
                    }
                if data is None and n == 0:
                    raise RuntimeError("no_answer")
                results.append(data or None)
        return results, list(sections), list(codes)

    async def _config_requests_session(
        self,
        conn: ITv2Connection,
        installer_code: str,
        requests: list[tuple[Any, type]] | Callable[[list[Any]], tuple[Any, type] | None],
        timeout: float,
        mode: ProgrammingMode = ProgrammingMode.InstallersProgramming,
    ) -> list[Any]:
        """One read-only programming session sending configuration requests.

        ``mode``: installer programming (installer code) or access code
        programming (master code, the keypad's [*][5]: the panel refuses
        the user-menu reads with code 16 in an installer session, seen
        2026-12-12). The control read is made in installer mode only.

        ``requests`` is a list of (message, expected reply type), or a
        planner called with the replies so far that returns the next
        request or ``None`` to stop (for scans whose length depends on
        the answers, such as the user menu). Returns per request
        the reply message, an ``int`` (the panel refused it with that
        CommandResponse code) or ``None`` (no answer). A control section
        read ([001][001]) goes first: no answer to it raises
        ``RuntimeError("no_answer")`` (wrong installer code). Never writes.
        """
        results: list[Any] = []
        async with self._read_only_session(conn, installer_code, mode):
            if mode == ProgrammingMode.InstallersProgramming:
                await self._control_read(conn, asyncio.get_running_loop().create_future(), timeout)
            planned = list(requests) if not callable(requests) else None
            while conn.is_open:
                if planned is not None:
                    if len(results) >= len(planned):
                        break
                    request, reply_type = planned[len(results)]
                else:
                    step = requests(results)
                    if step is None:
                        break
                    request, reply_type = step
                results.append(await self._request_reply(conn, request, reply_type, timeout))
        if callable(requests):
            return results
        return results + [None] * (len(requests) - len(results))

    async def _request_reply(
        self, conn: ITv2Connection, request: Any, reply_type: type, timeout: float,
    ) -> Any:
        """Register before sending. Only a missing reply should return None."""
        future = asyncio.get_running_loop().create_future()
        self._msg_waiters[reply_type] = future
        outcome = TraceStep.REQUEST_INTERRUPTED
        try:
            await conn.send_message(request)
            try:
                reply = await asyncio.wait_for(future, timeout)
            except TimeoutError:
                outcome = TraceStep.REPLY_TIMEOUT
                return None
            outcome = None
            return reply
        finally:
            if self._msg_waiters.get(reply_type) is future:
                del self._msg_waiters[reply_type]
            if outcome is not None:
                self.recorder.capture(self, outcome)

    async def _control_read(self, conn: Any, control: asyncio.Future[SectionReadResponse],
                            timeout: float) -> None:
        """Require a reply to the installer session's control read."""
        address = (1, 1)
        self._section_waiters[address] = control
        outcome = TraceStep.REQUEST_INTERRUPTED
        try:
            await conn.send_message(SectionRead(
                command_sequence=0, section_address=address, count=1,
            ))
            try:
                await asyncio.wait_for(control, timeout)
                outcome = None
            except TimeoutError as err:
                outcome = TraceStep.REPLY_TIMEOUT
                raise RuntimeError("no_answer") from err
        finally:
            if self._section_waiters.get(address) is control:
                del self._section_waiters[address]
            if outcome is not None:
                self.recorder.capture(self, outcome)

    async def async_read_config(
        self,
        installer_code: str,
        requests: list[tuple[Any, type]] | Callable[[list[Any]], tuple[Any, type] | None],
        *,
        timeout: float = 2.0,
        mode: ProgrammingMode = ProgrammingMode.InstallersProgramming,
    ) -> list[Any]:
        """Configuration requests (users, schedules, ...) in one read-only session.

        ``installer_code`` is the code for ``mode``: the master code for
        access code programming.

        Same rules as :meth:`async_read_sections`: refused while armed,
        retried once after "not in the correct programming mode" (code 16).
        """
        conn = self._check_maintenance_allowed()
        try:
            return await self._config_requests_session(
                conn, installer_code, requests, timeout, mode)
        except RuntimeError as err:
            if str(err) != "no_answer" or 16 not in self._last_session_codes:
                raise
            _LOGGER.info("Panel not ready for installer mode yet (code 16); retrying")
            await asyncio.sleep(CONFIG_RETRY_PAUSE)
            self._check_maintenance_allowed(conn)
            return await self._config_requests_session(
                conn, installer_code, requests, timeout, mode)

    async def async_probe(
        self, installer_code: str, master_code: str, steps: list[Any], *,
        timeout: float = 3.0,
    ) -> list[Any]:
        """Run the read-only probe (``probe.probe_steps``); one reply per step.

        Steps without a session are sent as plain status requests; the
        others in one read-only session per menu (user functions with the
        master code, installer programming with the installer code). A
        session that fails gives its error string for each of its steps.
        Every request is checked with ``probe.is_allowed`` first.
        """
        from .probe import is_allowed

        for step in steps:
            if not is_allowed(step.request):
                raise ValueError(f"probe request not allowed: {step.key}")
        self._check_maintenance_allowed()
        results: dict[str, Any] = {}
        self._probe_capture = []
        try:
            await self._probe_steps(installer_code, master_code, steps, timeout, results)
        finally:
            self.probe_inbound = self._probe_capture or []
            self._probe_capture = None
        return [results.get(step.key) for step in steps]

    async def _probe_steps(self, installer_code: str, master_code: str, steps: list[Any],
                           timeout: float, results: dict[str, Any]) -> None:
        from .probe import MODES, NO_SESSION

        plain = [s for s in steps if s.where == NO_SESSION]
        if plain:
            replies = await self._plain_requests([(s.request, s.reply) for s in plain], timeout)
            results.update({s.key: r for s, r in zip(plain, replies, strict=True)})
        for where, mode in MODES.items():
            group = [s for s in steps if s.where == where]
            if not group:
                continue
            code = master_code if where != "installer" else installer_code
            try:
                replies = await self.async_read_config(
                    code, [(s.request, s.reply) for s in group], timeout=timeout, mode=mode)
            except RuntimeError as err:
                replies = [f"session failed: {err}"] * len(group)
            results.update({s.key: r for s, r in zip(group, replies, strict=False)})

    async def async_status_requests(
        self, requests: list[tuple[Any, type]], *, timeout: float = 3.0,
    ) -> list[Any]:
        """Status requests without a programming session (allow-listed reads
        only, ``probe.is_allowed``): door chime, alarm memory. One reply per
        request: the message, a refusal code, or ``None``."""
        from .probe import is_allowed

        for request, _reply in requests:
            if not is_allowed(request):
                raise ValueError(f"status request not allowed: {type(request).__name__}")
        return await self._plain_requests(requests, timeout)

    async def _plain_requests(self, requests: list[tuple[Any, type]],
                              timeout: float) -> list[Any]:
        results: list[Any] = []
        async with self._bypass_lock:
            conn = self._require_connected()
            for request, reply_type in requests:
                results.append(await self._request_reply(conn, request, reply_type, timeout))
        return results

    async def async_read_sections(
        self,
        installer_code: str,
        reads: list[tuple[tuple[int, ...], int]],
        *,
        timeout: float = 2.0,
        wireless_meta: dict[tuple[int, ...], dict[str, int | None]] | None = None,
    ) -> list[bytes | None]:
        """Read arbitrary catalog sections in one read-only session.

        A known-good control read (zone 1 type) goes first, so a section
        the panel does not answer (e.g. wireless options of a wired zone)
        shows as ``None`` instead of looking like a wrong installer code.
        Refused while a partition is armed or arming. Raises
        ``RuntimeError("not_connected")``, ``RuntimeError("armed")`` or
        ``RuntimeError("no_answer")`` (the control read got no answer:
        wrong installer code, or someone is in installer programming at
        the keypad). Never writes.

        Fresh zone definitions (``[001]``) also refresh HA's cached zone
        types, so a change made at the keypad shows up in HA without
        storing the installer code.
        """
        planned = [((1, 1), 1), *reads]
        conn = self._check_maintenance_allowed()
        try:
            results, _extra, _codes = await self._read_sections_session(
                conn, installer_code, planned, timeout, wireless_meta,
            )
        except RuntimeError as err:
            # "Not in the correct programming mode": the panel was still
            # leaving the previous session. Try once more after a pause; a
            # wrong code gives no answer without code 16 and is not retried.
            if str(err) != "no_answer" or 16 not in self._last_session_codes:
                raise
            _LOGGER.info("Panel not ready for installer mode yet (code 16); retrying")
            await asyncio.sleep(CONFIG_RETRY_PAUSE)
            self._check_maintenance_allowed(conn)
            results, _extra, _codes = await self._read_sections_session(
                conn, installer_code, planned, timeout, wireless_meta,
            )
        if conn is self._active_conn and conn.is_open and len(results) == len(planned):
            await self._cache_zone_reads(planned, results)
        results = results[1:]
        return results + [None] * (len(reads) - len(results))

    async def _cache_zone_reads(
        self, reads: list[tuple[tuple[int, ...], int]], results: list[bytes | None],
    ) -> None:
        """Apply only attempted zone reads after a successful maintenance session."""
        # Definitions first, even if the caller requested attributes first.
        answered = [
            (address, data) for (address, _), data in zip(reads, results, strict=True)
            if len(address) == 2 and address[0] in (1, 2, 307) and address[1] > 0
        ]
        changed = set()
        for (primary, zone), data in answered:
            if primary == 1 and data and self.zone_definitions.get(zone) != data[0]:
                changed.add(zone)
                self.zone_definitions[zone] = data[0]
                self.zone_attributes_functional.pop(zone, None)
                self.zone_attributes_physical.pop(zone, None)
                self.zone_event_reporting.pop(zone, None)

        definitions_changed = changed.copy()
        for (primary, zone), data in answered:
            if primary in (2, 307) and self._update_zone_options(primary, zone, data):
                changed.add(zone)
        if self.has_panel_config and changed:
            # A targeted read does not establish freshness of the full map.
            await self._save_cache_now()
            for zone in changed:
                if zone in definitions_changed and zone in self.zones and self.is_zone_enabled(zone):
                    self._send_new_zone_signal(zone)
                self._send_zone_signal(zone)

    def _bypass_mismatch(self, number: int) -> bool:
        members = self.zone_count_members(number)
        part = self.partitions.get(number)
        return members is None or part is None or (
            any(self.zones[z].is_bypassed for z in members) != part.is_bypassed
        )

    def _check_partition_bypass(self, number: int, *, disarmed: bool = False) -> None:
        if disarmed:
            # A full all-clear can precede disarm in the same or adjacent frame.
            # Consume it once. Outstanding writes and mismatches have their own checks.
            cleared, self._clear_map_at = self._clear_map_at, None
            if cleared is not None and time.monotonic() - cleared <= PRE_DISARM_MAP_WINDOW:
                return
            self._disarm_checks.add(number)
            self.recorder.capture(self, TraceStep.DISARM_CHECK_QUEUED)
        elif self._bypass_mismatch(number):
            self._bypass_checks.add(number)
        else:
            return
        self._schedule_zone_status_refresh("disarmed" if disarmed else "partition bypass changed")

    def _apply_bypass_map(self, mask: int) -> None:
        """Apply a complete bitmap without discovering zones from its padding."""
        self._disarm_checks.clear()
        previous, self._pending_bypasses = self._pending_bypasses, {}
        for number in range(1, min(self.max_zones or 128, 128) + 1):
            active = bool(mask & (1 << (number - 1)))
            zone = self.zones.get(number)
            if zone is None:
                if not self.is_zone_enabled(number):
                    continue
                self._confirm_bypass_report(number, active)
                self._pending_bypasses[number] = active
                if previous.get(number) != active:
                    # Existing entities survive reconnect. No discovery or count update.
                    async_dispatcher_send(
                        self.hass, f"{SIGNAL_ZONE_UPDATE}_{self.entry_id}_{number}",
                    )
                continue
            if (
                not zone.bypass_reported
                or zone.is_bypassed != active
                or bool(zone.raw_status & ZoneStatusFlags.Bypass) != active
            ):
                self._apply_bypass_delta(number, active)
            else:
                self._confirm_bypass_report(number, active)

    def _apply_bypass_delta(self, number: int, active: bool) -> None:
        zone = self._touch_zone(number)
        zone.bypass_reported = True
        zone.is_bypassed = active
        mask = int(ZoneStatusFlags.Bypass)
        zone.raw_status = (zone.raw_status & ~mask) | (mask if active else 0)
        self._confirm_bypass_report(number, active)
        self._send_zone_signal(number)

    @callback
    def _schedule_zone_status_refresh(self, reason: str) -> None:
        """Coalesce recovery reads and allow a late push to satisfy them."""
        if self._zone_refresh_task is not None and not self._zone_refresh_task.done():
            return
        self._zone_refresh_task = self._spawn(
            self._async_refresh_zone_status(reason),
            name=f"dsc_neo_zone_refresh_{self.entry_id}",
        )

    async def _async_refresh_zone_status(self, reason: str) -> None:
        conn = self._active_conn
        await asyncio.sleep(ZONE_REFRESH_DELAY)
        checks, self._bypass_checks = self._bypass_checks, set()
        disarms, self._disarm_checks = self._disarm_checks, set()
        self._zone_refresh_task = None
        if conn is None or conn is not self._active_conn or not conn.is_open:
            self.recorder.capture(self, TraceStep.RECOVERY_OFFLINE)
            return
        pending = self._bypass_confirmation
        if not (
            (self._zone_alarm_checks and not self._bypass_lock.locked())
            or (pending and not pending[2].is_set())
            or disarms
            or any(self._bypass_mismatch(number) for number in checks)
        ):
            self.recorder.capture(self, TraceStep.RECOVERY_SKIPPED)
            return
        max_zones = self.max_zones or 128
        self._timing("TX recovery read")
        _LOGGER.debug("Re-reading zone status 1..%d (%s)", max_zones, reason)
        try:
            await conn.send_message(
                CommandRequestMessage(
                    command_sequence=65,
                    request=ModuleZoneStatus(
                        zone_start=1, zone_count=max_zones,
                        status_size_in_bytes=1, zone_status_bytes=b"",
                    ),
                ),
            )
        except Exception:  # pragma: no cover (best-effort)
            self.recorder.capture(self, TraceStep.RECOVERY_FAILED)
            _LOGGER.debug("Zone status re-read failed", exc_info=True)
        else:
            self.recorder.capture(self, TraceStep.RECOVERY_SENT)

    async def async_command_output(
        self,
        output_number: int,
        partition: int = 1,
        access_code: str = "",
    ) -> None:
        """Trigger a panel command-output (PGM action).

        Maps to the ``[*][7][N]`` keypad action where ``N`` is the
        command-output number (1..4 on the HS2032). The PGM's
        programmed type (``Sensor Reset``, ``Chime On/Off``,
        ``Command Output``, ...) determines what physically happens
        when this fires; the ITv2 command itself just says "fire
        command output N on partition P".

        Common uses on the HS2032:
            * ``output_number=2`` with PGM2 programmed as **Sensor
              Reset** - power-cycles 2-wire smoke detectors after an
              alarm. Equivalent to ``[*][7][2]`` at the keypad.
            * ``output_number=1`` with a PGM programmed as **Chime
              Enable** - toggles door chime.

        ``access_code`` is the user PIN that authorises the action when
        the panel requires one; pass the stored user PIN or installer
        code if needed.
        """
        conn = self._require_connected()
        await conn.send_message(
            ModuleControlCommandOutput(
                command_sequence=0,
                partition=partition,
                output_number=output_number,
                access_code=access_code or "",
            )
        )

    async def async_set_panel_datetime(
        self, when: _dt.datetime | None = None,
    ) -> None:
        """Write a new date/time to the panel clock.

        ``when`` defaults to the HA host's current local time. The Neo
        panel stores naive local time - no timezone field on the wire -
        so callers should pass a naive datetime in the panel's local
        timezone (typically your HA system's local time).

        Used by the ``set_date_time`` service and by an optional
        startup sync to fix the panel's "loss of clock" trouble.
        """
        conn = self._require_connected()
        dt_value = when if when is not None else _dt.datetime.now()
        # Strip tzinfo - the wire format is naive local time.
        if dt_value.tzinfo is not None:
            dt_value = dt_value.astimezone().replace(tzinfo=None)
        await conn.send_message(
            ConfigurationWriteTimeAndDate(
                command_sequence=0, date_time=dt_value,
            )
        )
        # Reflect the change locally; the panel may also broadcast a
        # NotificationDateTimeBroadcast within the next minute which
        # will overwrite this with the panel's own reading.
        self.panel_datetime = dt_value
        async_dispatcher_send(
            self.hass, f"{SIGNAL_CONNECTION_UPDATE}_{self.entry_id}",
        )

    def _set_reload_status(self, status: str, error: str | None = None) -> None:
        self.reload_status = status
        self.reload_error = error
        if status == "failed" and error != "cache_save_failed":
            # A failed read cannot confirm a previous change. Keep the baseline.
            previous = self.enrollment_changed
            self.enrollment_changed = {}
            for zone in previous:
                async_dispatcher_send(self.hass, f"{SIGNAL_ZONE_UPDATE}_{self.entry_id}_{zone}")
        async_dispatcher_send(self.hass, f"{SIGNAL_RELOAD_UPDATE}_{self.entry_id}")

    async def async_reload_panel_config(self) -> bool:
        """Accept a background or queued read. Reject only if no code is configured."""
        if not self.installer_code:
            _LOGGER.warning("Reload-panel-config requested but no installer code configured")
            return False
        self._reload_id += 1
        conn = self._active_conn
        self._force_reload_config = not (
            conn and conn.is_open and self.max_zones and self.max_partitions
        )
        if self._force_reload_config:
            self._set_reload_status("queued")
            if conn is None or not conn.is_open:
                _LOGGER.info("Reload-panel-config queued; will run on next panel connection")
                return True
            pull = self._initial_state_pull(conn)
        else:
            self._set_reload_status("running")
            pull = self._reload_pull(conn, self._reload_id)
        self._spawn(pull, name=f"dsc-reload-{conn.peer_addr[0]}")
        return True

    async def _reload_pull(self, conn: ITv2Connection, request_id: int) -> None:
        """Report only the most recent request, even if an older read finishes later."""
        try:
            error = await self._read_panel_config(
                conn, self.max_zones, self.max_partitions, read_wireless=True,
            )
        except asyncio.CancelledError:
            if request_id == self._reload_id:
                self._set_reload_status("failed", "cancelled")
            raise
        except Exception:
            _LOGGER.exception("Manual reload failed")
            error = "read_failed"
        if request_id == self._reload_id:
            self._set_reload_status("failed" if error else "completed", error)
        if error is None:
            for zone, changed in self.enrollment_changed.items():
                if changed:
                    report_enrollment_change(self.hass, self.entry_id, zone)

    # ---- helpers ----

    def _require_connected(self) -> ITv2Connection:
        if self._active_conn is None or not self._active_conn.is_open:
            raise RuntimeError("DSC panel is not currently connected")
        return self._active_conn

    def _spawn(self, coro, *, name: str) -> asyncio.Task:
        task = self.hass.async_create_background_task(coro, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    @callback
    def _schedule_label_cache_save(self) -> None:
        """Persist asynchronously received labels after a short debounce."""
        task = self._label_cache_save_task
        if task is not None and not task.done():
            task.cancel()
        self._label_cache_save_task = self._spawn(
            self._save_label_cache_after_delay(),
            name="dsc-label-cache-save",
        )

    async def _save_label_cache_after_delay(self) -> None:
        await asyncio.sleep(0.5)
        await self._save_cache_now()

    @callback
    def _update_connection_state(self, new_state: str, *, new_session: bool = False) -> None:
        if new_session or new_state != CONN_STATE_CONNECTED:
            for cancel in self._installer_notices.values():
                if cancel is not None:
                    cancel()
            self._installer_notices.clear()
        if new_state == self.connection_state and not new_session:
            return
        self.connection_state = new_state
        self.recorder.capture(self)
        async_dispatcher_send(
            self.hass, f"{SIGNAL_CONNECTION_UPDATE}_{self.entry_id}",
        )

    def programming_state(self, number: int) -> bool | None:
        """Combine installer notices with the independently reported status bit."""
        part = self.partitions.get(number)
        if part is None:
            return None
        if part.is_programming_mode:
            return True
        if number in self._installer_notices:
            return True if self._installer_notices[number] is not None else None
        return False if part.alarm_status_received else None

    @callback
    def _receive_installer_notice(self, msg: ProgrammingLeadInOut) -> None:
        number = msg.partition
        if (
            msg.mode != ProgrammingMode.InstallersProgramming
            or msg.programming not in (ProgrammingLeadInOutType.LeadIn, ProgrammingLeadInOutType.LeadOut)
            or not 1 <= number <= min(self.max_partitions or 8, 8)
            or not self.is_partition_enabled(number)
        ):
            return
        previous = self._installer_notices.pop(number, None)
        if previous is not None:
            previous()
        if msg.programming == ProgrammingLeadInOutType.LeadIn:
            self._touch_partition(number)

            @callback
            def expire(_now: Any) -> None:
                # A queued callback may outlive its entry or connection.
                if self._installer_notices.get(number) is cancel:
                    self._installer_notices[number] = None
                    self._send_partition_signal(number)

            cancel = async_call_later(self.hass, INSTALLER_NOTICE_TTL, expire)
            self._installer_notices[number] = cancel
        self._send_partition_signal(number)

    @callback
    def _send_zone_signal(self, zone_no: int) -> None:
        async_dispatcher_send(
            self.hass, f"{SIGNAL_ZONE_UPDATE}_{self.entry_id}_{zone_no}",
        )
        # Aggregates (open/bypassed zone counts) must follow the zone
        # itself, not wait for the next partition status.
        async_dispatcher_send(
            self.hass, f"{SIGNAL_ZONES_CHANGED}_{self.entry_id}",
        )

    @callback
    def _send_new_zone_signal(self, zone_no: int) -> None:
        async_dispatcher_send(
            self.hass, f"{SIGNAL_NEW_ZONE}_{self.entry_id}", zone_no,
        )

    # The panel announces "armed" a moment before "exit delay started", so
    # HA flashed "armed" before "arming" (B3). Right after an arm
    # notification the partition is shown as in exit delay until the
    # panel's exit-delay notification arrives; if none comes (a mode
    # without exit delay), the assumption is dropped after a short wait.
    _PROVISIONAL_EXIT_SECONDS = 2.0

    @callback
    def _start_provisional_exit(self, part: PartitionState) -> None:
        self._end_provisional_exit(part.number)
        part.is_exit_delay = True
        partition_no = part.number

        @callback
        def _expired(_now: Any) -> None:
            self._provisional_exit.pop(partition_no, None)
            current = self.partitions.get(partition_no)
            if current is not None:
                current.is_exit_delay = False
                self._send_partition_signal(partition_no)

        self._provisional_exit[partition_no] = async_call_later(
            self.hass, self._PROVISIONAL_EXIT_SECONDS, _expired,
        )

    @callback
    def _end_provisional_exit(self, partition_no: int) -> None:
        cancel = self._provisional_exit.pop(partition_no, None)
        if cancel is not None:
            cancel()

    @callback
    def _send_partition_signal(self, partition_no: int) -> None:
        async_dispatcher_send(
            self.hass, f"{SIGNAL_PARTITION_UPDATE}_{self.entry_id}_{partition_no}",
        )

    @callback
    def _send_trouble_signal(self) -> None:
        async_dispatcher_send(
            self.hass, f"{SIGNAL_TROUBLE_UPDATE}_{self.entry_id}",
        )

    @callback
    def _fire_event(self, event_type: str, data: dict[str, Any]) -> None:
        if self.discovering:
            return
        self.hass.bus.async_fire(event_type, {"entry_id": self.entry_id, **data})

    @callback
    def is_zone_enabled(self, zone_no: int) -> bool:
        """True if the zone is enabled (or we don't know yet).

        Without installer config, we have to assume every zone is
        enabled - better to over-expose than to hide real zones.
        """
        if not self.has_panel_config:
            return True
        return self.zone_definitions.get(zone_no, 0) != 0

    @callback
    def async_register_parent(self) -> None:
        """Register the parent before any child platform loads."""
        info = self.panel_device_info
        parent = dr.async_get(self.hass).async_get_or_create(
            config_entry_id=self.entry_id,
            **(info.as_dict() if hasattr(info, "as_dict") else info),
        )
        self.parent_device_id = parent.id

    @property
    def panel_device_info(self) -> DeviceInfo:
        """Parent for global entities and the zone and partition devices."""
        # A fixed name: entity ids are derived from the device name, so a
        # name that gained the Integration ID once the panel connected put
        # the ID into every entity id (B8). The ID stays visible as the
        # device's serial number.
        return DeviceInfo(
            identifiers={(DOMAIN, self.entry_id)},
            manufacturer=MANUFACTURER,
            model=MODEL,
            name="DSC Neo",
            serial_number=self.panel_session_id,
            sw_version=self.panel_firmware,
            # No ``configuration_url``: the panel is a TCP endpoint,
            # not a web UI, and HA's validator only accepts
            # http(s):// / homeassistant:// schemes. The host:port
            # is surfaced on the connection-state sensor and in
            # diagnostics for users who need it.
        )

    @callback
    def is_partition_enabled(self, partition_no: int) -> bool:
        """True if the partition is enabled (or we don't know yet)."""
        if not self.has_panel_config:
            return True
        return self.partition_enabled.get(partition_no, True)

    @callback
    def has_pgm_config(self) -> bool:
        """True when command outputs should follow the programmed PGMs.

        That is the case once PGM types are cached (also after the
        installer code was removed: the read result stays valid, so the
        output slots must not all come back), or while an installer code
        is set (the read is possible, so no slot is guessed).
        """
        return bool(self.pgm_types) or bool(self.installer_code)

    @callback
    def command_output_pgms(
        self, partition_no: int, output_no: int,
    ) -> list[tuple[int, int]]:
        """Return PGMs programmed for a command-output slot and partition."""
        triggering_types = COMMAND_OUTPUT_PGM_TYPES.get(output_no, frozenset())
        matches: list[tuple[int, int]] = []
        for pgm_no, type_code in sorted(self.pgm_types.items()):
            if type_code not in triggering_types:
                continue
            assigned_partition = self.pgm_partition_assignment.get(pgm_no, 1) or 1
            if assigned_partition == partition_no:
                matches.append((pgm_no, type_code))
        return matches

    @callback
    def zones_for_partition(self, partition_no: int) -> list[int]:
        """Return the zone numbers assigned to *partition_no*.

        Source order:
            1. Decoded partition-zone assignment table (sections [201]..[208])
               authoritative when present.
            2. Fallback heuristic for panels we haven't yet pulled the
               assignment table from: partition 1 owns every enabled zone,
               other partitions own none. This matches the common
               single-partition install and is harmless for multi-partition
               setups (the first read pass will replace it).
        """
        assigned = self.zone_partition_assignment.get(partition_no)
        if assigned is not None:
            return list(assigned)
        if partition_no == 1:
            return sorted(self.zones)
        return []

    @callback
    def has_zone_snapshot(self, zone_no: int) -> bool:
        """Whether a complete zone record arrived during this connection."""
        return zone_no in self._zone_snapshots

    def zone_bypass_state(self, number: int) -> bool | None:
        """Return the latest bypass report without creating a zone."""
        zone = self.zones.get(number)
        if zone is not None:
            return zone.is_bypassed if zone.bypass_reported else None
        if self.max_zones and number > self.max_zones:
            return None
        return self._pending_bypasses.get(number)

    @callback
    def zone_count_members(self, partition_no: int) -> list[int] | None:
        """Return countable members only after complete current-session records."""
        assigned = self.zone_partition_assignment.get(partition_no)
        if assigned is None:
            # Preserve the partition-one fallback, but never infer completeness
            # from just the zones that happened to report first.
            if partition_no != 1:
                return None
            if self.has_panel_config and self.zone_definitions:
                assigned = list(self.zone_definitions)
            else:
                # Match the startup request when capabilities are unavailable.
                assigned = list(range(1, (self.max_zones or 128) + 1))
        members = [
            zn for zn in assigned
            if not self.has_panel_config or self.zone_definitions.get(zn) != 0
        ]
        if any(zn not in self._zone_snapshots or zn not in self.zones for zn in members):
            return None
        return members

    @callback
    def _touch_zone(self, zone_no: int) -> ZoneState:
        zone = self.zones.get(zone_no)
        if zone is None:
            zone = ZoneState(number=zone_no, label=self.zone_labels.get(zone_no))
            pending = self._pending_bypasses.pop(zone_no, None)
            if pending is not None and zone_no <= (self.max_zones or 128):
                zone.bypass_reported = True
                zone.is_bypassed = pending
                if pending:
                    zone.raw_status |= int(ZoneStatusFlags.Bypass)
            self.zones[zone_no] = zone
            # Only surface as a new HA entity if the zone is enabled.
            if self.is_zone_enabled(zone_no):
                self._send_new_zone_signal(zone_no)
        elif zone.label is None and zone_no in self.zone_labels:
            zone.label = self.zone_labels[zone_no]
        return zone

    @callback
    def _touch_partition(self, partition_no: int) -> PartitionState:
        part = self.partitions.get(partition_no)
        if part is None:
            part = PartitionState(
                number=partition_no,
                label=self.partition_labels.get(partition_no),
            )
            self.partitions[partition_no] = part
        return part

    @callback
    def _record_failure(self, reason: str) -> None:
        """Log handshake failures while dampening reconnect-storm spam.

        First failure in a quiet window logs at WARNING. Subsequent
        failures within ``FAILURE_WINDOW`` seconds are counted; we only
        emit another WARNING every ``FAILURE_WARN_EVERY`` failures
        (with the running count). Detailed messages always go to DEBUG.
        """
        now = time.monotonic()
        _LOGGER.debug("DSC connection failed: %s", reason)
        if now - self._failure_window_start > self.FAILURE_WINDOW:
            self._failure_count_in_window = 1
            self._failure_window_start = now
            _LOGGER.warning("DSC connection failed: %s", reason)
            return
        self._failure_count_in_window += 1
        if self._failure_count_in_window % self.FAILURE_WARN_EVERY == 0:
            _LOGGER.warning(
                "DSC connection still failing (%d times in last %ds): %s",
                self._failure_count_in_window,
                int(now - self._failure_window_start),
                reason,
            )

    async def _heartbeat_loop(self, conn: ITv2Connection) -> None:
        """Send :class:`ConnectionPoll` periodically to keep the panel
        from idling the session out.

        The DSC panel closes the ITv2 session after a long silence; a
        periodic empty ``Connection_Poll`` (0x0600) message resets that
        timer. Loop exits when the connection closes or we're cancelled.
        """
        try:
            while conn.is_open and self._active_conn is conn:
                await asyncio.sleep(self.HEARTBEAT_INTERVAL)
                if not conn.is_open or self._active_conn is not conn:
                    return
                try:
                    await conn.send_message(ConnectionPoll())
                except Exception:  # pragma: no cover (best-effort)
                    _LOGGER.debug("Heartbeat send failed", exc_info=True)
                    return
        except asyncio.CancelledError:
            raise

    def connection_timing(self) -> dict[str, int | None]:
        """Report listener and current session durations without peer identifiers."""
        def elapsed(start: float | None, end: float | None) -> int | None:
            if start is None or end is None:
                return None
            return round((end - start) * 1000)

        online = self.connection_state == CONN_STATE_CONNECTED
        return {
            "listener_setup_ms": self._listener_setup_ms,
            "incoming_count": self._incoming_count,
            "first_incoming_ms": elapsed(self._listener_ready, self._first_incoming),
            "session_start_ms": elapsed(self._listener_ready, self._session_started) if online else None,
            "handshake_ms": elapsed(self._session_started, self._session_ready) if online else None,
            "coverage_ms": self._coverage_ms if online else None,
        }

    def _record_coverage(self) -> None:
        """Freeze the first complete result observed after a status report."""
        if self._session_ready is None or self._coverage_ms is not None:
            return
        if self.synchronization_summary()["status"] == "complete":
            self._coverage_ms = round((time.monotonic() - self._session_ready) * 1000)

    def synchronization_summary(self) -> dict[str, Any]:
        """Report status received since connection, independent of entity creation."""
        if self.connection_state != CONN_STATE_CONNECTED:
            return {"status": "offline"}

        def coverage(enabled: set[int] | None, received: set[int]) -> dict[str, Any]:
            if enabled is None:
                return {"expected": None, "received": len(received), "missing": None}
            return {
                "expected": len(enabled),
                "received": len(enabled & received),
                "missing": sorted(enabled - received),
            }

        zones = coverage(
            {z for z, kind in self.zone_definitions.items() if kind}
            if self.has_panel_config and self.zone_definitions else None,
            self._zone_snapshots,
        )
        partitions = coverage(
            {n for n, enabled in self.partition_enabled.items() if enabled}
            if self.has_panel_config and self.partition_enabled else None,
            {n for n, part in self.partitions.items() if part.alarm_status_received},
        )
        if zones["missing"] or partitions["missing"]:
            status = "incomplete"
        elif zones["expected"] is None or partitions["expected"] is None:
            status = "unknown"
        else:
            status = "complete"
        return {"status": status, "zones": zones, "partitions": partitions}

    async def _refresh_partition_snapshots(self, conn: ITv2Connection) -> None:
        """Retry missing startup data once, then reconcile known partitions."""
        await self._initial_state_pull(conn)
        if self.discovering and self._active_conn is conn and conn.is_open:
            self.discovery_ready.set()
        retry = True
        seq = 32
        while self._active_conn is conn and conn.is_open:
            await asyncio.sleep(5 if retry else 60)
            if self._active_conn is not conn or not conn.is_open:
                return
            if self._bypass_lock.locked():
                continue
            seq = await self._refresh_status_pass(conn, seq, retry=retry)
            retry = False

    def _require_partition_refresh(self) -> None:
        """A panel-wide change can affect every partition's trouble flag."""
        for part in self.partitions.values():
            part.quiet_since = None

    @staticmethod
    def _defer_quiet_partition(part: PartitionState) -> bool:
        """Skip the first two minute passes after a clean, complete report."""
        # Halfway between passes two and three allows for pacing and jitter.
        return (
            part.quiet_since is not None
            and time.monotonic() - part.quiet_since < 150
            and part.is_ready
            and not any((
                part.is_armed, part.is_entry_delay, part.is_exit_delay,
                part.is_trouble, part.is_bypassed, part.is_programming_mode,
                part.is_in_alarm, part.is_alarm_in_memory, part.is_fire_alarm,
                part.is_fire_pre_alert, part.is_audible_bell,
            ))
        )

    async def _refresh_status_pass(
        self, conn: ITv2Connection, seq: int, *, retry: bool,
    ) -> int:
        """Reserve sequence 66 for zone recovery and 32..63 for partition reads."""
        def ready() -> bool:
            return self._active_conn is conn and conn.is_open and not self._bypass_lock.locked()

        limit = self.max_zones or 128
        # A busy session or missing reply can leave an omission unresolved.
        # Retry on the normal minute pass, sharing any pending recovery read.
        if not retry and ready() and self._zone_alarm_checks:
            self._schedule_zone_status_refresh("unconfirmed zone alarm")
        if retry and ready() and any(
            self.is_zone_enabled(z) and z not in self._zone_snapshots
            for z in range(1, limit + 1)
        ):
            try:
                await conn.send_message(CommandRequestMessage(
                    command_sequence=66,
                    request=ModuleZoneStatus(zone_start=1, zone_count=limit),
                ))
            except Exception:
                _LOGGER.warning("DSC startup zone retry failed", exc_info=True)
            await asyncio.sleep(0.6)

        for number in range(1, min(self.max_partitions or 8, 8) + 1):
            if not ready():
                break
            if not self.is_partition_enabled(number):
                continue
            part = self.partitions.get(number)
            if retry:
                if part is not None and part.alarm_status_received:
                    continue
            elif not self.partition_enabled.get(number, False) and part is None:
                # Without installer data, a notification can establish membership.
                # Avoid polling every unused slot indefinitely.
                continue
            elif part is not None and self._defer_quiet_partition(part):
                continue
            try:
                await conn.send_message(CommandRequestMessage(
                    command_sequence=seq,
                    request=ModulePartitionStatus(partition=1 << (number - 1)),
                ))
            except Exception:
                _LOGGER.warning("DSC partition refresh failed for %d", number, exc_info=True)
                break
            seq = 32 if seq == 63 else seq + 1
            await asyncio.sleep(0.6)
        return seq

    async def _initial_state_pull(self, conn: ITv2Connection) -> None:
        """Proactively request system state after handshake completes.

        Sequence:
          1. Wait 2s for the panel's initial post-handshake burst.
          2. Request system capabilities (max zones/partitions/users).
          3. If installer code provided, enter installer programming
             mode and read sections [001]/[200] for zone definitions
             and partition enables. Lets us filter out disabled items.
          4. Request zone status (full range).
          5. Request partition status (each partition).
          6. Request labels that are not already present in the panel-config
             cache.

        Each request is throttled by REQUEST_GAP seconds to keep the
        panel's input buffer from overflowing.
        """
        LABEL_BATCH = 8     # request labels in groups of 8
        REQUEST_GAP = 0.10  # 100ms between requests (panel buffer-friendly)

        async def _send(msg, what: str) -> bool:
            if self._active_conn is not conn or not conn.is_open:
                return False
            try:
                await conn.send_message(msg)
                await asyncio.sleep(REQUEST_GAP)
                return True
            except Exception:  # pragma: no cover (best-effort)
                _LOGGER.debug("Initial-state request %s failed", what, exc_info=True)
                return False

        try:
            await asyncio.sleep(2.0)
            if not conn.is_open:
                return

            # Installer reads need both dimensions. Never use a guessed
            # 128-zone range to build a new configuration snapshot.
            needs_config = bool(
                self.installer_code and (not self.has_panel_config or self._force_reload_config)
            )
            for _attempt in range(2 if needs_config else 1):
                if not await _send(
                    CommandRequestMessage(
                        command_sequence=0, request=ConnectionSystemCapabilities(),
                    ),
                    "capabilities",
                ):
                    return
                for _ in range(50 if needs_config else 20):
                    if self._active_conn is not conn or not conn.is_open:
                        return
                    if self.max_zones and self.max_partitions:
                        break
                    await asyncio.sleep(0.1)
                if self.max_zones and self.max_partitions:
                    break
            if needs_config and not (self.max_zones and self.max_partitions):
                _LOGGER.warning("Missing panel capabilities, skipping installer configuration")
                if self.discovering:
                    return
            max_zones = self.max_zones or 128
            max_partitions = self.max_partitions or 8

            # Try installer-mode config read on first install OR when the
            # user clicked the Reload Panel Config button. Subsequent
            # reconnects skip this: we rely on the cached snapshot.
            should_read_config = (
                self.installer_code
                and conn.is_open
                and (not self.has_panel_config or self._force_reload_config)
            )
            if should_read_config and self.max_zones and self.max_partitions:
                if self._force_reload_config:
                    self._force_reload_config = False
                    self._set_reload_status("running")
                    await self._reload_pull(conn, self._reload_id)
                else:
                    try:
                        await self._read_panel_config(
                            conn, max_zones, max_partitions, read_wireless=True,
                        )
                    except Exception:  # pragma: no cover (best-effort)
                        _LOGGER.exception("Installer-mode config read failed")
            elif self.has_panel_config:
                _LOGGER.info(
                    "Using cached panel config (fetched %s); skipping installer-mode read",
                    self.panel_config_fetched_at,
                )

            if self.discovering and needs_config and not self.has_panel_config:
                return

            # Zone status: covers all physically-defined zones.
            _LOGGER.debug("Requesting zone status for zones 1..%d", max_zones)
            await _send(
                CommandRequestMessage(
                    command_sequence=64,
                    request=ModuleZoneStatus(
                        zone_start=1, zone_count=max_zones,
                        status_size_in_bytes=1, zone_status_bytes=b"",
                    ),
                ),
                "zone status",
            )

            for partition in range(1, max_partitions + 1):
                if (
                    self.has_panel_config
                    and not self.partition_enabled.get(partition, True)
                ):
                    continue   # skip disabled partitions
                # _send already waits 100 ms. Allow 300 ms between requests.
                await asyncio.sleep(0.20)
                if self._active_conn is not conn or not conn.is_open:
                    return
                # TL280 5.61: status selectors are one-hot, unlike arm events.
                selector = 1 << (partition - 1)
                _LOGGER.debug("DSC sync request p=%d selector=%d", partition, selector)
                if not await _send(
                    CommandRequestMessage(
                        command_sequence=partition + 1,
                        request=ModulePartitionStatus(partition=selector),
                    ),
                    f"partition {partition} status",
                ):
                    _LOGGER.warning("DSC sync send failed p=%d", partition)

            # System-wide trouble polling intentionally omitted. Empirical
            # evidence (TL280 fw 5.61 logs, 2026-05-21) shows the panel
            # rejects all four ITv2 trouble-query opcodes: 0x0814 /
            # 0x0817 / 0x0821 / 0x0822: with Command_Response code=1
            # ("Invalid Type" per NeoHub CommandResponseCode.cs). We
            # rely on (a) the per-partition `TroublesPresent` bit in
            # ModulePartitionStatus, and (b) unsolicited cmd 0x023F
            # (NotificationPartitionTroubleStatus) pushes; the keypad
            # `[*][2]` menu remains the only source for system-level
            # detail (cellular, AC, battery, ...). The inbound handler
            # for 0x0822 is still wired up in case a newer panel ever
            # pushes one unsolicited.

            # Repair missing labels even when installer configuration came
            # from cache. Older/incomplete caches could contain definitions
            # but only the first few asynchronous label responses.
            for start in range(1, max_zones + 1, LABEL_BATCH):
                end = min(start + LABEL_BATCH - 1, max_zones)
                if self.has_panel_config:
                    expected = [
                        zone
                        for zone in range(start, end + 1)
                        if self.zone_definitions.get(zone, 0) != 0
                    ]
                    if not any(zone not in self.zone_labels for zone in expected):
                        continue
                _LOGGER.debug("Requesting zone labels %d-%d", start, end)
                await _send(
                    CommandRequestMessage(
                        command_sequence=0,
                        request=NotificationLabelText(
                            collection=0xD1, start=start, end=end, labels=(),
                        ),
                    ),
                    f"zone labels {start}-{end}",
                )

            if max_partitions:
                expected_partitions = (
                    [
                        partition
                        for partition in range(1, max_partitions + 1)
                        if self.partition_enabled.get(partition, True)
                    ]
                    if self.has_panel_config
                    else list(range(1, max_partitions + 1))
                )
                if any(
                    partition not in self.partition_labels
                    for partition in expected_partitions
                ):
                    _LOGGER.debug(
                        "Requesting partition labels (1..%d)", max_partitions,
                    )
                    await _send(
                        CommandRequestMessage(
                            command_sequence=0,
                            request=NotificationLabelText(
                                collection=0xD3,
                                start=1,
                                end=max_partitions,
                                labels=(),
                            ),
                        ),
                        "partition labels",
                    )

            _LOGGER.info(
                "Initial-state pull complete (panel config: %s, enabled zones: %d, enabled partitions: %d)",
                "yes" if self.has_panel_config else "no",
                sum(1 for d in self.zone_definitions.values() if d != 0)
                if self.has_panel_config else max_zones,
                sum(1 for e in self.partition_enabled.values() if e)
                if self.has_panel_config else max_partitions,
            )
        except asyncio.CancelledError:
            raise
        except Exception:  # pragma: no cover (defensive)
            _LOGGER.exception("Initial-state pull crashed")

    async def _read_panel_config(
        self, conn: ITv2Connection, max_zones: int, max_partitions: int,
        *, read_wireless: bool = False,
    ) -> str | None:
        """Read and cache installer data. Return a safe error code on failure.

        Reads:
          * [001][zone]: zone type byte (0 = NullZone)
          * [200][1]: enabled-partition bitmap (LSB = partition 1)
          * Zone labels: via wildcard NotificationLabelText request
            (faster than section reads and works without leaving installer mode)
          * Partition labels: same as above

        Persists everything to :class:`PanelConfigStore` so subsequent
        connects can skip installer-mode entry entirely.

        Requires :attr:`installer_code`.
        """
        if not self.installer_code:
            return "missing_installer_code"

        async with self._bypass_lock:
            if self._active_conn is not conn or not conn.is_open:
                return "disconnected"
            replies: dict[tuple[int, int], SectionReadResponse | None] = {}
            observations: dict[int, tuple[str, str]] = {}
            self._pending_config = replies
            try:
                await conn.send_message(ConfigurationEnter(
                    command_sequence=0, partition=1,
                    programming_mode=int(ProgrammingMode.InstallersProgramming),
                    access_code=self.installer_code, read_write=0,
                ))
                try:
                    await asyncio.sleep(0.5)
                    await self._request_panel_sections(conn, max_zones, max_partitions, replies)
                    if read_wireless:
                        zones = [
                            z for z in range(1, min(max_zones, 128) + 1)
                            if (reply := replies.get((1, z))) and reply.section_data
                            and reply.section_data[0]
                        ]
                        observations = await self._read_enrollments(conn, zones)
                finally:
                    if conn.is_open:
                        await conn.send_message(ConfigurationExit(command_sequence=0, partition=1))
                await asyncio.sleep(0.2)
            finally:
                self._pending_config = None

            if self._active_conn is not conn or not conn.is_open:
                _LOGGER.warning("Panel disconnected during config read, discarding partial data")
                return "disconnected"
            if self._commit_panel_sections(replies, max_zones, max_partitions):
                self._apply_enrollments(observations)
                return await self._publish_panel_config()
            return "incomplete_configuration"

    def _apply_enrollments(self, observations: dict[int, tuple[str, str]]) -> None:
        """Publish only current profiles, retaining comparison history for missed slots."""
        previous = self._enrollment_fingerprints
        self._enrollment_fingerprints = {
            z: value for z, value in previous.items() if self.zone_definitions.get(z)
        }
        self.wireless_prefixes = {}
        self.enrollment_changed = {}
        for zone, (prefix, fingerprint) in observations.items():
            if not self.zone_definitions.get(zone):
                continue
            self.wireless_prefixes[zone] = prefix
            if zone in previous:
                self.enrollment_changed[zone] = previous[zone] != fingerprint
            self._enrollment_fingerprints[zone] = fingerprint

    async def _read_enrollments(
        self, conn: ITv2Connection, zones: list[int], *, timeout: float = 2.0,
    ) -> dict[int, tuple[str, str]]:
        """Stage family and fingerprint until the required map passes validation."""
        observations = {}
        loop = asyncio.get_running_loop()
        for zone in zones:
            if not conn.is_open or self._active_conn is not conn:
                break
            address = (804, 0, zone)
            future: asyncio.Future[SectionReadResponse] = loop.create_future()
            self._section_waiters[address] = future
            try:
                await conn.send_message(SectionRead(command_sequence=0, section_address=address, count=1))
                try:
                    reply = await asyncio.wait_for(future, timeout)
                except TimeoutError:
                    # Bound the delay on panels without wireless support.
                    _LOGGER.debug("Wireless identification timed out at zone %d", zone)
                    break
            finally:
                self._section_waiters.pop(address, None)
            record = bytes(reply.section_data or b"")
            prefix = decode_wireless_prefix(record)
            if prefix is not None:
                previous = self._enrollment_fingerprints.get(zone)
                observations[zone] = (prefix, enrollment_fingerprint(record, previous))
        return observations

    async def _request_panel_sections(
        self, conn: ITv2Connection, max_zones: int, max_partitions: int,
        replies: dict[tuple[int, int], SectionReadResponse | None],
    ) -> None:
        async def request(section: int, index: int) -> None:
            address = (section, index)
            replies[address] = None
            await conn.send_message(SectionRead(command_sequence=0, section_address=address))

        def first(section: int, index: int, default: int = 0) -> int:
            reply = replies.get((section, index))
            return default if reply is None else reply.section_data[0]

        # --- Zone definitions: [001][zone] ---
        for zone in range(1, max_zones + 1):
            if not conn.is_open or self._active_conn is not conn:
                break
            await request(1, zone)
            await asyncio.sleep(0.05)
            if replies.get((1, zone)) is None:
                await asyncio.sleep(0.05)

        # --- Zone attributes: [002][zone] (2 bytes: functional, physical) ---
        for zone in range(1, max_zones + 1):
            if not conn.is_open or self._active_conn is not conn:
                break
            # Skip zones we've already established are disabled. Saves
            # ~32 unnecessary section reads on a typical install.
            if first(1, zone) == 0:
                continue
            await request(2, zone)
            await asyncio.sleep(0.05)

        # --- Zone event reporting: [307][zone] (1 byte) ---
        for zone in range(1, max_zones + 1):
            if not conn.is_open or self._active_conn is not conn:
                break
            if first(1, zone) == 0:
                continue
            await request(307, zone)
            await asyncio.sleep(0.05)

        # --- Partition enables: [200][1] is one LSB-first bitmap ---
        if conn.is_open and self._active_conn is conn:
            await request(200, 1)
            await asyncio.sleep(0.05)
            if replies.get((200, 1)) is None:
                await asyncio.sleep(0.05)

        # --- Partition-zone assignment bitmap: [200 + partition][byteIdx]
        #     Each byte covers 8 zones (LSB-first). For HS2032 with 32 zones
        #     we need 4 byte reads per partition (sections [201][001..004],
        #     [202][001..004], ..., [208][001..004]).
        bytes_per_partition = (max_zones + 7) // 8
        for partition in range(1, max_partitions + 1):
            if not conn.is_open or self._active_conn is not conn:
                break
            # Skip disabled partitions: saves a few keypad chirps.
            if not (first(200, 1, 255) & (1 << (partition - 1))):
                continue
            for byte_idx in range(1, bytes_per_partition + 1):
                if not conn.is_open or self._active_conn is not conn:
                    break
                await request(200 + partition, byte_idx)
                await asyncio.sleep(0.05)

        # --- PGM programming: [009][pgm_no] is the type code, [007][pgm_no]
        # is the partition assignment (1-8). PGM numbering is global across
        # onboard outputs and HSM2208/HSM2204 expanders. Scan up to
        # ``MAX_PGM_TO_PROBE`` PGMs; the [007] pass skips null PGMs so cost
        # scales with the [009] pass only (~50ms * MAX_PGM_TO_PROBE).
        for pgm_no in range(1, MAX_PGM_TO_PROBE + 1):
            if not conn.is_open or self._active_conn is not conn:
                break
            await request(9, pgm_no)
            await asyncio.sleep(0.05)
        for pgm_no in range(1, MAX_PGM_TO_PROBE + 1):
            if not conn.is_open or self._active_conn is not conn:
                break
            # Only ask for the partition byte once we know the PGM is
            # programmed: saves N reads for installs that don't use
            # expansion modules. If the [009] read raced, we'll just miss
            # the [007] byte for that PGM and the button falls back to
            # "partition 1" attribution.
            if first(9, pgm_no, 100) == 100:
                continue
            await request(7, pgm_no)
            await asyncio.sleep(0.05)

        # --- Labels: use the CommandRequestMessage(NotificationLabelText)
        # path while still in installer mode. It works inside or outside
        # installer mode but we already have the connection warmed up.
        LABEL_BATCH = 8
        for start in range(1, max_zones + 1, LABEL_BATCH):
            if not conn.is_open or self._active_conn is not conn:
                break
            end = min(start + LABEL_BATCH - 1, max_zones)
            if not any(
                first(1, zone) != 0
                for zone in range(start, end + 1)
            ):
                continue
            await conn.send_message(CommandRequestMessage(
                command_sequence=0,
                request=NotificationLabelText(
                    collection=0xD1, start=start, end=end, labels=(),
                ),
            ))
            await asyncio.sleep(0.10)

        if max_partitions and conn.is_open and self._active_conn is conn:
            await conn.send_message(CommandRequestMessage(
                command_sequence=0,
                request=NotificationLabelText(
                    collection=0xD3, start=1, end=max_partitions, labels=(),
                ),
            ))
            await asyncio.sleep(0.10)

    def _commit_panel_sections(
        self, replies: dict[tuple[int, int], SectionReadResponse | None],
        max_zones: int, max_partitions: int,
    ) -> bool:
        """Publish only a complete zone map. Optional PGM sections vary by model."""
        bitmap = replies.get((200, 1))
        if not bitmap or not bitmap.section_data or not max_zones or not max_partitions:
            _LOGGER.warning("Missing panel dimensions or [200][1], keeping previous configuration")
            return False
        enabled = [
            p for p in range(1, min(8, max_partitions) + 1)
            if bitmap.section_data[0] & (1 << (p - 1))
        ]
        if not enabled:
            _LOGGER.warning("No enabled partitions reported, keeping previous configuration")
            return False
        required = [(1, z) for z in range(1, max_zones + 1)]
        required.extend(
            (200 + p, index) for p in enabled
            for index in range(1, (max_zones + 7) // 8 + 1)
        )
        missing = [key for key in required if replies.get(key) is None or not replies[key].section_data]
        if missing:
            _LOGGER.warning(
                "Missing %d config replies (first %s), keeping previous configuration",
                len(missing), missing[0],
            )
            return False

        # No awaits between validation and replacement. Ignore stale chunks for
        # partitions which the final enable bitmap marks disabled.
        self.zone_definitions = {}
        self.zone_partition_assignment = {}
        # A slot can be reused even when the definition is unchanged. Only
        # bytes confirmed by this validated refresh belong in the new cache.
        self.zone_attributes_functional = {}
        self.zone_attributes_physical = {}
        self.zone_event_reporting = {}
        for (primary, index), reply in replies.items():
            if not reply or not reply.section_data:
                continue
            if 201 <= primary <= 208 and primary - 200 not in enabled:
                continue
            if primary in (2, 307) and (
                not 1 <= index <= max_zones or not replies[(1, index)].section_data[0]
            ):
                continue
            self._decode_panel_section(reply)
        self.assignment_encoding = "lsb-first-v1"
        return True

    async def _publish_panel_config(self) -> str | None:
        n_enabled_zones = sum(1 for d in self.zone_definitions.values() if d != 0)
        n_enabled_parts = sum(1 for e in self.partition_enabled.values() if e)
        if n_enabled_zones > 0 or n_enabled_parts > 0:
            self.has_panel_config = True
            _LOGGER.info(
                "Panel config read: %d enabled zones, %d enabled partitions",
                n_enabled_zones, n_enabled_parts,
            )
            # Only a validated full read establishes the configuration fetch time.
            saved = await self._save_cache_now(refresh_timestamp=True)
            # Drop entities for any zone/partition that was previously enabled
            # but is now disabled in the freshly-read panel config.
            self.async_prune_stale_entities()
            for zone_no, definition in self.zone_definitions.items():
                if definition:
                    refresh_child(self, zone_device(self, self.entry_id, zone_no))
                    # An earlier status may have arrived while this slot was disabled.
                    if zone_no in self.zones:
                        self._send_new_zone_signal(zone_no)
            # Wake any already-existing entities so their `available`
            # property re-evaluates against the freshly-loaded enable
            # bitmap. Without this, entities for newly-disabled zones
            # stay at their last-known value instead of flipping to
            # unavailable.
            async_dispatcher_send(
                self.hass, f"{SIGNAL_CONNECTION_UPDATE}_{self.entry_id}",
            )
            for zone_no in self.zone_definitions:
                async_dispatcher_send(
                    self.hass,
                    f"{SIGNAL_ZONE_UPDATE}_{self.entry_id}_{zone_no}",
                )
            for partition_no in self.partition_enabled:
                async_dispatcher_send(
                    self.hass,
                    f"{SIGNAL_PARTITION_UPDATE}_{self.entry_id}_{partition_no}",
                )
            return None if saved else "cache_save_failed"
        else:
            _LOGGER.warning(
                "Panel config read returned no data: installer code may be wrong, "
                "or panel didn't accept ConfigurationEnter. Falling back to all-zones mode.",
            )
            return "incomplete_configuration"

    @callback
    def _apply_cached_config(self, cached: CachedPanelConfig) -> None:
        """Hydrate live state from a :class:`CachedPanelConfig` on startup."""
        if cached.max_zones:
            self.max_zones = cached.max_zones
        if cached.max_partitions:
            self.max_partitions = cached.max_partitions
        if cached.max_users:
            self.max_users = cached.max_users
        self.zone_definitions = {int(k): v for k, v in cached.zone_definitions.items()}
        self.partition_enabled = {int(k): v for k, v in cached.partition_enabled.items()}
        self.assignment_encoding = cached.assignment_encoding
        self.enrollment_changed = {}
        self._enrollment_fingerprints = {
            int(k): v for k, v in cached.enrollment_fingerprints.items()
            if self.zone_definitions.get(int(k))
        }
        self.wireless_prefixes = {
            int(k): v for k, v in cached.wireless_prefixes.items() if self.zone_definitions.get(int(k))
        }
        self.zone_partition_assignment = {
            int(k): sorted(int(z) for z in v)
            for k, v in cached.zone_partition_assignment.items()
        }
        self.zone_attributes_functional = {
            int(k): int(v) & 0xFF for k, v in cached.zone_attributes_functional.items()
        }
        self.zone_attributes_physical = {
            int(k): int(v) & 0xFF for k, v in cached.zone_attributes_physical.items()
        }
        self.zone_event_reporting = {
            int(k): int(v) & 0xFF for k, v in cached.zone_event_reporting.items()
        }
        self.pgm_types = {
            int(k): int(v) & 0xFF for k, v in cached.pgm_types.items()
        }
        self.pgm_partition_assignment = {
            int(k): int(v) & 0xFF
            for k, v in cached.pgm_partition_assignment.items()
        }
        self.zone_labels = {int(k): clean_label(v) for k, v in cached.zone_labels.items()}
        self.partition_labels = {
            int(k): clean_label(v) for k, v in cached.partition_labels.items()
        }
        self.panel_config_fetched_at = cached.fetched_at
        if self.zone_definitions or self.partition_enabled:
            self.has_panel_config = True
        # Materialise enabled cached zones/partitions before the first panel
        # status pull. Platforms can then create correctly named entities as
        # soon as the config entry loads instead of waiting several seconds.
        for zone_no, definition in self.zone_definitions.items():
            if definition != 0:
                self.zones[zone_no] = ZoneState(
                    number=zone_no,
                    label=self.zone_labels.get(zone_no),
                )
        for partition_no, enabled in self.partition_enabled.items():
            if enabled:
                self.partitions[partition_no] = PartitionState(
                    number=partition_no,
                    label=self.partition_labels.get(partition_no),
                )

    @callback
    def async_prune_stale_entities(self) -> int:
        """Remove entity-registry entries no longer backed by panel config.

        Walks every entity registered against this config entry and drops the
        ones whose unique_id encodes a zone, partition or command output the
        panel has since marked unavailable.
        Globals (firmware, connection, panel_time, trouble_* ...) are never
        touched. Returns the number of entries removed.
        """
        if self.discovering:
            return 0
        registry = er.async_get(self.hass)
        entries = er.async_entries_for_config_entry(registry, self.entry_id)
        prefix = f"{self.entry_id}_"
        removed = 0
        pruned_zones: set[int] = set()
        for ent in list(entries):
            uid = ent.unique_id or ""
            if not uid.startswith(prefix):
                continue
            tail = uid[len(prefix):]
            parts = tail.split("_")
            zone_no: int | None = None
            partition_no: int | None = None
            command_output_no: int | None = None
            if (
                len(parts) == 5
                and parts[0] == "partition"
                and parts[1].isdigit()
                and parts[2:4] == ["command", "output"]
                and parts[4].isdigit()
            ):
                partition_no = int(parts[1])
                command_output_no = int(parts[4])
            elif len(parts) >= 2 and parts[0] == "zone" and parts[1].isdigit():
                zone_no = int(parts[1])
            elif len(parts) >= 2 and parts[0] == "partition" and parts[1].isdigit():
                partition_no = int(parts[1])
            else:
                continue  # global entity: never prune
            if zone_no is not None:
                # Only prune if the panel told us about this zone AND it's disabled.
                if zone_no in self.zone_definitions and self.zone_definitions[zone_no] == 0:
                    registry.async_remove(ent.entity_id)
                    pruned_zones.add(zone_no)
                    removed += 1
            elif partition_no is not None and command_output_no is not None:
                partition_disabled = (
                    partition_no in self.partition_enabled
                    and not self.partition_enabled[partition_no]
                )
                output_unavailable = (
                    self.has_pgm_config()
                    and not self.command_output_pgms(
                        partition_no, command_output_no,
                    )
                )
                if partition_disabled or output_unavailable:
                    registry.async_remove(ent.entity_id)
                    removed += 1
            elif partition_no is not None:
                if (
                    partition_no in self.partition_enabled
                    and not self.partition_enabled[partition_no]
                ):
                    registry.async_remove(ent.entity_id)
                    removed += 1
        if pruned_zones:
            async_dispatcher_send(
                self.hass, f"{SIGNAL_ZONES_PRUNED}_{self.entry_id}", pruned_zones,
            )
        if removed:
            _LOGGER.info("Pruned %d stale entity registry entries", removed)
        return removed

    async def _save_cache_now(self, *, refresh_timestamp: bool = False) -> bool:
        """Persist a snapshot without dating older programming as newly fetched."""
        cached = CachedPanelConfig(
            fetched_at=self.panel_config_fetched_at,
            assignment_encoding=self.assignment_encoding,
            enrollment_fingerprints={
                str(z): v for z, v in self._enrollment_fingerprints.items() if self.zone_definitions.get(z)
            },
            wireless_prefixes={
                str(z): v for z, v in self.wireless_prefixes.items() if self.zone_definitions.get(z)
            },
            max_zones=self.max_zones,
            max_partitions=self.max_partitions,
            max_users=self.max_users,
            zone_definitions={str(k): v for k, v in self.zone_definitions.items()},
            partition_enabled={str(k): v for k, v in self.partition_enabled.items()},
            zone_partition_assignment={
                str(k): list(v) for k, v in self.zone_partition_assignment.items()
            },
            zone_labels={str(k): v for k, v in self.zone_labels.items()},
            partition_labels={str(k): v for k, v in self.partition_labels.items()},
            zone_attributes_functional={
                str(k): v for k, v in self.zone_attributes_functional.items()
            },
            zone_attributes_physical={
                str(k): v for k, v in self.zone_attributes_physical.items()
            },
            zone_event_reporting={
                str(k): v for k, v in self.zone_event_reporting.items()
            },
            pgm_types={
                str(k): v for k, v in self.pgm_types.items()
            },
            pgm_partition_assignment={
                str(k): v for k, v in self.pgm_partition_assignment.items()
            },
        )
        if refresh_timestamp:
            cached.stamp()
            self.panel_config_fetched_at = cached.fetched_at
        if self.discovering:
            # async_adopt persists this fetch time under the permanent entry.
            return True
        try:
            await self._store.async_save(cached)
            _LOGGER.debug("Panel config cache saved")
            return True
        except Exception:  # pragma: no cover (best-effort)
            _LOGGER.exception("Failed to save panel config cache")
            return False

    # ---- accept / connection event loop ----

    async def _accept_loop(self) -> None:
        assert self._server is not None
        try:
            async for conn in self._server.connections():
                self._spawn(
                    self._handle_connection(conn),
                    name=f"dsc-conn-{conn.peer_addr[0]}",
                )
        except asyncio.CancelledError:
            return
        except Exception:  # pragma: no cover (defensive)
            _LOGGER.exception("DSC accept loop crashed")

    async def _handle_connection(self, conn: ITv2Connection) -> None:
        incoming = time.monotonic()
        self._incoming_count += 1
        attempt = None
        if (
            self._listener_ready is not None
            and 0 <= incoming - self._listener_ready < 300
            and len(self.startup_attempts) < 16
        ):
            attempt = StartupAttempt(round((incoming - self._listener_ready) * 1000))
            self.startup_attempts.append(attempt)
        if self._first_incoming is None:
            self._first_incoming = incoming
        pending = True
        self._pending_handshakes += 1
        try:
            if self._active_conn is None or not self._active_conn.is_open:
                self._update_connection_state(CONN_STATE_HANDSHAKING)
            async for event in conn.events():
                if pending and isinstance(event, (Connected, Closed, Failed)):
                    pending = False
                    self._pending_handshakes -= 1
                    if attempt is not None:
                        attempt.finish(event)
                self._dispatch_event(conn, event, incoming=incoming)
            if pending and attempt is not None:
                attempt.outcome = "eof"
        except asyncio.CancelledError:
            if pending and attempt is not None:
                attempt.outcome = "cancelled"
            raise
        except Exception:  # pragma: no cover (defensive)
            if pending and attempt is not None:
                attempt.outcome = "error"
            _LOGGER.exception("DSC connection handler crashed")
        finally:
            # Transport EOF can end the stream without a terminal codec event.
            if pending:
                self._pending_handshakes -= 1
            if self._active_conn is conn:
                self._clear_arm_timers()
                self._active_conn = None
                self._update_inactive_state(CONN_STATE_DISCONNECTED)
            elif (
                pending and not self._pending_handshakes
                and self.connection_state == CONN_STATE_HANDSHAKING
            ):
                self._update_connection_state(CONN_STATE_DISCONNECTED)

    def _update_inactive_state(self, outcome: str) -> None:
        """Keep showing progress while another socket is authenticating."""
        self._update_connection_state(CONN_STATE_HANDSHAKING if self._pending_handshakes else outcome)

    @callback
    def _dispatch_event(
        self, conn: ITv2Connection, event: Any, *, incoming: float | None = None,
    ) -> None:
        if isinstance(event, Connected):
            self._clear_arm_timers()
            # A sleeping refresh must not consume the next session's checks.
            if self._zone_refresh_task is not None:
                if self._zone_refresh_task.cancel():
                    self.recorder.capture(self, TraceStep.RECOVERY_CANCEL_REQUESTED)
                self._zone_refresh_task = None
            self.discovery_ready.clear()
            self._active_conn = conn
            self._session_started = incoming
            self._session_ready = time.monotonic()
            self._coverage_ms = None
            self.panel_session_id = event.session_id
            self.encryption_type = event.encryption_type
            self.panel_firmware = (
                f"{event.panel_firmware_major}.{event.panel_firmware_minor:02d}"
            )
            # Wipe stale per-session state (zone open/closed, partition
            # status, capabilities: these will be re-pushed by the panel
            # within seconds). DO NOT wipe installer-mode-derived data
            # (zone_definitions, partition_enabled, labels, has_panel_config);
            # that's loaded from cache and survives reconnects.
            self.zones.clear()
            self._zone_snapshots.clear()
            self._pending_bypasses.clear()
            self.trouble = TroubleState()
            self._timing_start = None
            self._clear_map_at = None
            self._disarm_checks.clear()
            self._bypass_checks.clear()
            self._zone_alarm_checks.clear()
            self.partitions.clear()
            self.max_zones = 0
            self.max_partitions = 0
            self.max_users = 0
            # A new owner invalidates entity states even if the old session was still live.
            self._update_connection_state(CONN_STATE_CONNECTED, new_session=True)
            # A clean handshake means whatever credential issue was
            # previously surfaced (if any) is resolved.
            clear_auth_failed_issue(self.hass, self.entry_id)
            # Spawn the heartbeat keepalive...
            self._spawn(
                self._heartbeat_loop(conn),
                name=f"dsc-heartbeat-{conn.peer_addr[0]}",
            )
            self._spawn(
                self._refresh_partition_snapshots(conn),
                name=f"dsc-pull-{conn.peer_addr[0]}",
            )
            return
        # A previous socket can drain even after its replacement disconnects.
        # Handshake failures may arrive without an owner, notifications may not.
        if conn is not self._active_conn:
            if isinstance(event, Notification):
                self.recorder.capture(self, TraceStep.STALE_NOTIFICATION_IGNORED)
                return
            if self._active_conn is not None and self._active_conn.is_open:
                return
        if isinstance(event, Closed):
            self._update_inactive_state(CONN_STATE_DISCONNECTED)
            return
        if isinstance(event, Failed):
            self._record_failure(event.reason)
            self._update_inactive_state(CONN_STATE_FAILED)
            # If the failure wording matches an authentication problem
            # (decryption failure or panel-side rejection), surface a
            # Repairs issue so the user sees "needs attention" in the UI
            # instead of just a quiet "failed" sensor state.
            if is_auth_failure_reason(event.reason):
                if self.discovering:
                    self.discovery_auth_failed = True
                    self.discovery_ready.set()
                    return
                set_auth_failed_issue(self.hass, self.entry_id, event.reason)
                # Also kick off HA's first-class reauthentication flow so
                # the user gets a "Reconfigure required" prompt directly
                # on the integration card (not just under Repairs).
                entry = self.hass.config_entries.async_get_entry(self.entry_id)
                start_reauth = getattr(entry, "async_start_reauth", None) if entry else None
                if start_reauth is not None:
                    start_reauth(self.hass, context={"reason": event.reason})
            return
        if isinstance(event, Notification):
            if _LOGGER.isEnabledFor(logging.DEBUG):
                detail = (
                    f"bytes={len(event.body)}" if event.command in METADATA_ONLY_COMMANDS
                    else f"body={event.body.hex(' ')} decoded={event.decoded!r}"
                )
                _LOGGER.debug(
                    "Panel message %s (0x%04x) %s", event.command_name, event.command, detail,
                )
            self._handle_notification(event)

    @callback
    def _handle_notification(self, event: Notification, *, starts_exit: bool = False) -> None:
        msg = event.decoded
        # MultipleMessagePacket: expand and dispatch each sub-message
        # recursively so they're processed exactly as if the panel had
        # sent them individually.
        if isinstance(msg, MultipleMessagePacket):
            for index, sub in enumerate(msg.messages):
                sub_event = Notification(
                    command=(
                        sub.command if isinstance(sub, DefaultMessage)
                        else getattr(sub, "COMMAND", 0)
                    ),
                    command_name=type(sub).__name__,
                    body=b"",
                    decoded=sub,
                )
                # The initial arm report precedes the exit timer in one packet.
                following = msg.messages[index + 1] if index + 1 < len(msg.messages) else None
                paired = (
                    isinstance(sub, NotificationArmDisarm)
                    and isinstance(following, NotificationExitDelay)
                    and following.partition == sub.partition
                    and bool(following.delay_flags & 0x80)
                    and following.duration_in_seconds > 0
                )
                self._handle_notification(sub_event, starts_exit=paired)
            return
        if self._timing_start is not None:
            self._timing_received(msg)
        # Count each leaf once, including children of MultipleMessagePacket.
        command = msg.command if isinstance(msg, DefaultMessage) else event.command
        self.messages_seen += 1
        if command == Command.Notification_Enrolment_Status:
            self.enrollment_status_seen += 1
        elif command == Command.Connection_Device_Enrolment:
            self.device_enrollment_seen += 1
        elif command == Command.Response_Installers_Section_Read:
            self.section_replies_seen += 1
        if self._probe_capture is not None and len(self._probe_capture) < PROBE_CAPTURE_MAX:
            self._probe_capture.append(_capture_row(event))
        waiter = self._msg_waiters.get(type(msg))
        if waiter is not None and not waiter.done():
            waiter.set_result(msg)   # and handled as usual below
        if isinstance(msg, ConnectionSystemCapabilities):
            self.max_zones = msg.max_zones
            self.max_partitions = msg.max_partitions
            self.max_users = msg.max_users
            _LOGGER.info(
                "Panel capabilities: %d zones, %d partitions, %d users",
                msg.max_zones, msg.max_partitions, msg.max_users,
            )
            async_dispatcher_send(
                self.hass, f"{SIGNAL_CONNECTION_UPDATE}_{self.entry_id}",
            )
            return
        if isinstance(msg, (
            ModuleStatusTroubleDetailNotification, ModuleStatusSystemTroubleStatusNew,
            NotificationPartitionTroubleStatus, ProgrammingLeadInOut,
            NotificationBufferOverload, ModuleStatusZoneAlarmStatus,
            SingleZoneBypassStatus, ModuleStatusZoneBypassStatus,
        )):
            self._require_partition_refresh()
        if isinstance(msg, ModuleZoneStatus):
            self._clear_map_at = None
            self._update_zones(msg)
            self.recorder.capture(self, msg)
            self._record_coverage()
            return
        if isinstance(msg, NotificationLifestyleZoneStatus):
            # The Neo panel pushes zone open/close transitions via this
            # message in real time. Status: 0 = restored (closed),
            # 1 = open, 0xFF = unknown.
            zone = self._touch_zone(msg.zone_number)
            old_open = zone.is_open
            if msg.status in (0, 1):
                zone.open_reported = True
                zone.is_open = bool(msg.status)
            self._send_zone_signal(zone.number)
            self.recorder.capture(self, msg)
            if zone.is_open != old_open:
                self._fire_event(EVENT_ZONE_CHANGE, {
                    "zone": zone.number,
                    "label": zone.label,
                    "is_open": zone.is_open,
                })
            return
        if isinstance(msg, SingleZoneBypassStatus):
            self._clear_map_at = None
            if msg.bypass_status in (0, 1) and 1 <= msg.zone_number <= (self.max_zones or 128):
                self._apply_bypass_delta(msg.zone_number, bool(msg.bypass_status))
            self.recorder.capture(self, msg)
            return
        if isinstance(msg, ModuleStatusZoneBypassStatus):
            mask = msg.bypass_mask()
            self._clear_map_at = time.monotonic() if mask == 0 else None
            if mask is None:
                _LOGGER.debug("Unmapped bypass bitmap (%d bytes)", len(msg.raw_body))
                self.recorder.capture(self, msg)
                return
            self._apply_bypass_map(mask)
            self.recorder.capture(self, msg)
            return
        if isinstance(msg, ModuleStatusDoorChimeStatus):
            mask = msg.chime_mask()
            if mask is None:
                return
            # A chime report covers all partitions but carries no alarm flags.
            for number, part in list(self.partitions.items()):
                if not 1 <= number <= 8 or not self.is_partition_enabled(number):
                    continue
                enabled = bool(mask & (1 << (number - 1)))
                known = part.chime_reported or part.alarm_status_received
                if not known or part.is_door_chime_enabled != enabled:
                    part.is_door_chime_enabled = enabled
                    part.chime_reported = True
                    self._send_partition_signal(number)
            return
        if isinstance(msg, ModulePartitionStatus):
            self._update_partition_status(msg)
            self.recorder.capture(self, msg)
            self._record_coverage()
            return
        if isinstance(msg, NotificationPartitionReadyStatus):
            part = self._touch_partition(msg.partition_number)
            part.readiness = self.reported_readiness(msg)
            part.is_ready = part.readiness in ("ready", "ready_to_force_arm")
            self.recorder.capture(self, msg)
            self._send_partition_signal(part.number)
            return
        if isinstance(msg, NotificationPartitionTroubleStatus):
            self.recorder.capture(self, msg)
            part = self._touch_partition(msg.partition)
            part.is_trouble = bool(msg.value)
            self._send_partition_signal(part.number); return
        if isinstance(msg, ModuleStatusTroubleDetailNotification):
            self.recorder.capture(self, msg)
            power = self.power_detail(msg)
            if power is not None:
                fault, active = power
                if fault == PowerFault.AC_FAILURE:
                    if self.trouble.ac_failure is active:
                        return
                    self.trouble.ac_failure = active
                else:
                    if self.trouble.battery_missing is active:
                        return
                    self.trouble.battery_missing = active
                self._send_trouble_signal()
                return
            detail = msg.zone_detail()
            if detail is None:
                _LOGGER.debug("Unmapped trouble detail (%d bytes)", len(msg.raw_body))
                return
            number, kind, active = detail
            zone = self.zones.get(number)
            if zone is None or not self.is_zone_enabled(number):
                return
            # A delta is neither a complete snapshot nor a system trouble bitmap.
            if kind == 1:
                zone.tamper_reported = True
                zone.is_tamper = active
                mask = int(ZoneStatusFlags.Tamper)
            elif kind == 3:
                zone.battery_reported = True
                zone.is_low_battery = active
                mask = int(ZoneStatusFlags.LowBattery)
            else:
                return
            zone.raw_status = (zone.raw_status & ~mask) | (mask if active else 0)
            self._send_zone_signal(number)
            return
        if isinstance(msg, ModuleStatusSystemTroubleStatusNew):
            self.recorder.capture(self, msg)
            self._update_system_trouble(msg); return
        if isinstance(msg, NotificationPartitionBypassStatus):
            part = self._touch_partition(msg.partition)
            part.quiet_since = None
            changed = part.is_bypassed != bool(msg.value)
            part.is_bypassed = bool(msg.value)
            if changed:
                self._check_partition_bypass(part.number)
            self._send_partition_signal(part.number); return
        if isinstance(msg, NotificationPartitionAlarmMemory):
            part = self._touch_partition(msg.partition)
            part.quiet_since = None
            self._apply_alarm_memory(part, bool(msg.value))
            self._recompute_alarm(part)
            self.recorder.capture(self, msg)
            self._send_partition_signal(part.number); return
        if isinstance(msg, ModuleStatusZoneAlarmStatus):
            self._handle_zone_alarm_status(msg)
            self.recorder.capture(self, msg)
            return
        if isinstance(msg, NotificationArmDisarm):
            self._handle_arm_disarm(msg, starts_exit=starts_exit)
            self.recorder.capture(self, msg)
            return
        if isinstance(msg, NotificationExitDelay):
            part = self._touch_partition(msg.partition)
            self._end_provisional_exit(msg.partition)
            part.quiet_since = None
            part.is_exit_delay = bool(msg.delay_flags & 0x80)
            part.exit_ended_at = (
                time.monotonic()
                if msg.delay_flags == 0 and msg.duration_in_seconds == 0
                else None
            )
            part.exit_delay_seconds = msg.duration_in_seconds
            self._flush_arm_event(
                part.number,
                "exit_start" if part.is_exit_delay and part.exit_delay_seconds > 0 else "unclassified",
            )
            self._send_partition_signal(part.number); return
        if isinstance(msg, NotificationEntryDelay):
            part = self._touch_partition(msg.partition)
            # TL280 5.63 sends 0x01 with a positive duration on entry.
            part.quiet_since = None
            part.is_entry_delay = bool(msg.delay_flags & 0x80) or (
                msg.delay_flags == 0x01 and msg.duration_in_seconds > 0
            )
            part.entry_delay_seconds = msg.duration_in_seconds
            self._send_partition_signal(part.number); return
        if isinstance(msg, NotificationLabelText):
            self._update_labels(msg); return
        if isinstance(msg, SectionReadResponse):
            # A delayed reply after exit must not mutate a validated map.
            if self._pending_config is not None or self._section_capture is not None or self._section_waiters:
                self._handle_section_read_response(msg)
            return
        if isinstance(msg, ResponseTimeAndDate):
            self.panel_datetime = msg.date_time
            async_dispatcher_send(
                self.hass, f"{SIGNAL_CONNECTION_UPDATE}_{self.entry_id}",
            )
            return
        if isinstance(msg, NotificationDateTimeBroadcast):
            # The panel pushes its current date/time periodically. Cache
            # it so the diagnostic panel-time sensor stays fresh.
            dt_value = getattr(msg, "date_time", None)
            if dt_value is not None:
                self.panel_datetime = dt_value
                async_dispatcher_send(
                    self.hass, f"{SIGNAL_CONNECTION_UPDATE}_{self.entry_id}",
                )
            return
        # During the probe a Command_Error (the panel rejecting a request,
        # e.g. a wrong body length) answers the waiting step at once.
        if isinstance(msg, CommandError) and self._probe_capture is not None:
            for pending in self._msg_waiters.values():
                if not pending.done():
                    pending.set_result(("nack", msg.nack_code))
            return
        if isinstance(msg, ProgrammingLeadInOut):
            self._receive_bypass_menu(msg)
            self._receive_installer_notice(msg)
            self.recorder.capture(self, msg)
            return
        # Known-but-uninteresting noise: silently absorb so we don't
        # spam the log with "Unhandled" warnings.
        if isinstance(
            msg,
            NotificationChimeBroadcast
            | NotificationBufferOverload
            | CommandError,
        ):
            return
        # Command_Response from installer-mode interactions arrives as
        # an inbound notification too: log at debug, don't spam.
        if isinstance(msg, CommandResponse):
            if msg.response_code and self._response_capture is not None:
                self._response_capture.append(msg.response_code)
            if msg.response_code:
                for pending in self._msg_waiters.values():
                    if not pending.done():
                        pending.set_result(msg.response_code)
            # A non-zero code is the panel rejecting a command: surface it.
            # Refusals are the point of the probe: not warnings there.
            (_LOGGER.warning if msg.response_code and self._probe_capture is None
             else _LOGGER.debug)(
                "CommandResponse cmd_seq=%d code=%d",
                msg.command_sequence, msg.response_code,
            )
            return
        # Unknown payloads and decoder errors may contain private information.
        _LOGGER.info("Unhandled message cmd=0x%04X", command)

    @staticmethod
    def reported_readiness(msg: NotificationPartitionReadyStatus | ModulePartitionStatus) -> str:
        """Decode just this report, without carrying forward a prior ready state."""
        if isinstance(msg, NotificationPartitionReadyStatus):
            return _READY_NOTIFICATION.get(msg.status, "unknown")
        if not msg.partition_status:
            return "unknown"
        return _READY_SNAPSHOT.get(msg.partition_status[0] & 0x1F, "unknown")

    @callback
    def power_detail(
        self, msg: ModuleStatusTroubleDetailNotification,
    ) -> tuple[PowerFault, bool] | None:
        """Keep unverified session formats opaque."""
        if self.encryption_type != 2 or self.panel_firmware != "5.63":
            return None
        return msg.power_detail()

    @callback
    def _update_system_trouble(
        self, msg: ModuleStatusSystemTroubleStatusNew,
    ) -> None:
        """Merge a system-trouble snapshot into ``self.trouble`` and fire events.

        Each byte in ``msg.group_bytes`` is the bitmap for the
        corresponding 1-based trouble group (Trouble 01..Trouble 12,
        plus any panel-specific tail bytes which we preserve under
        higher group IDs for diagnostics).
        """
        new_groups: dict[int, int] = {
            i + 1: b for i, b in enumerate(msg.group_bytes)
        }
        # Log the raw snapshot every time the panel sends one (DEBUG, so
        # it's quiet in normal operation). Critical for diagnosing
        # firmware-specific cases where the keypad's [*][2] menu shows a
        # trouble that none of our per-group entities reflect.
        _LOGGER.debug(
            "System trouble snapshot: %s",
            " ".join(f"{i + 1:02d}=0x{b:02X}" for i, b in enumerate(msg.group_bytes)),
        )
        old_groups = self.trouble.groups
        # Detect per-group transitions so automations can listen for
        # exactly the trouble that changed without diffing themselves.
        changes: list[tuple[int, int, int]] = []
        # Coverage changes must wake entities even if all reported bytes are zero.
        # An omitted group is unknown, never a restoration.
        if old_groups == new_groups:
            return
        for gid in sorted(new_groups):
            old = old_groups.get(gid, 0)
            new = new_groups[gid]
            if old != new:
                changes.append((gid, old, new))
        # Group snapshots carry no individual system-area detail transitions.
        self.trouble.groups = new_groups
        for gid, old, new in changes:
            label = TROUBLE_GROUP_LABELS.get(gid, f"Trouble {gid:02d}")
            self._fire_event(EVENT_TROUBLE_CHANGE, {
                "group": gid,
                "label": label,
                "active": bool(new),
                "old_bitmap": old,
                "new_bitmap": new,
            })
            _LOGGER.info(
                "Trouble group %d (%s) %s (0x%02X -> 0x%02X)",
                gid, label, "ACTIVE" if new else "RESTORED", old, new,
            )
        self._send_trouble_signal()

        # Update HA Repairs issues so actionable troubles get a
        # user-facing prompt (cellular trouble, AC loss, battery, ...).
        active_groups = {gid for gid, val in new_groups.items() if val != 0}
        if not self.discovering:
            sync_trouble_issues(self.hass, self.entry_id, active_groups, reported=set(new_groups))

    @callback
    def _handle_section_read_response(self, msg: SectionReadResponse) -> None:
        """Stash zone-definition / partition-enable bytes by section address.

        Section [001][N]         -> zone N's type byte (0 = NullZone = disabled)
        Section [200][1]         -> enabled-partition bitmap (LSB = partition 1)
        Section [200+P][byteIdx] -> partition P's zone-assignment bitmap chunk
                                    (8 zones per byte, LSB-first; byteIdx is
                                    1-based).
        """
        if self._section_capture is not None:
            self._section_capture.append(
                (tuple(msg.section_address or ()), bytes(msg.section_data or b"")),
            )
        waiter = self._section_waiters.get(tuple(msg.section_address or ()))
        if waiter is not None and not waiter.done():
            waiter.set_result(msg)
        if not msg.section_address or not msg.section_data:
            return
        if self._pending_config is not None:
            address = tuple(msg.section_address)
            if address in self._pending_config:
                self._pending_config[address] = msg
            return
        # Targeted reads are applied together once the session succeeds.
        if self._section_capture is not None and msg.section_address[0] in (1, 2, 307):
            return
        # A sidebar query cannot establish a complete partition assignment map.
        if 200 <= msg.section_address[0] <= 208 and (
            self._section_capture is not None or self._section_waiters
        ):
            return
        self._decode_panel_section(msg)

    def _update_zone_options(self, primary: int, zone: int, data: bytes | None) -> bool:
        """Keep zeroes and remove only missing bytes of the requested section."""
        fields = (
            (self.zone_attributes_functional, self.zone_attributes_physical)
            if primary == 2 else (self.zone_event_reporting,)
        )
        changed = False
        for offset, values in enumerate(fields):
            if data and offset < len(data) and self.zone_definitions.get(zone) != 0:
                if values.get(zone) != data[offset]:
                    values[zone] = data[offset]
                    changed = True
            elif values.pop(zone, None) is not None:
                changed = True
        return changed

    def _decode_panel_section(self, msg: SectionReadResponse) -> None:
        primary = msg.section_address[0]
        index = msg.section_address[1] if len(msg.section_address) > 1 else 0
        # First byte of section_data is the value for this item
        value = msg.section_data[0]
        if primary == 1 and index > 0:
            self.zone_definitions[index] = value
            _LOGGER.debug("Section [001][%d] = 0x%02x (zone definition)", index, value)
        elif primary == 7 and index > 0:
            # PGM-to-partition assignment for PGM `index`. Values 1-8 are
            # the assigned partition; 0 means unassigned. Only meaningful
            # for PGM types that support multi-partition operation.
            self.pgm_partition_assignment[index] = value
            _LOGGER.debug(
                "Section [007][%d] = 0x%02x (PGM %d partition assignment)",
                index, value, index,
            )
        elif primary == 9 and index > 0:
            # PGM type code for PGM `index`. 100 = Null PGM (unassigned).
            self.pgm_types[index] = value
            _LOGGER.debug(
                "Section [009][%d] = 0x%02x (PGM %d type code)",
                index, value, index,
            )
        elif primary in (2, 307) and index > 0:
            self._update_zone_options(primary, index, msg.section_data)
        elif primary == 200 and index > 0:
            partition_count = min(self.max_partitions or 8, 8)
            self.partition_enabled = {
                partition: bool(value & (1 << (partition - 1)))
                for partition in range(1, partition_count + 1)
            }
            _LOGGER.debug(
                "Section [200][%d] = 0x%02x (enabled partitions=%s)",
                index, value,
                [p for p, enabled in self.partition_enabled.items() if enabled],
            )
        elif 201 <= primary <= 208 and index > 0:
            partition_no = primary - 200
            # byteIdx is 1-based in the section address; bit 0x01 maps to
            # the first zone in that group of 8.
            existing = set(self.zone_partition_assignment.get(partition_no, []))
            base_zone = (index - 1) * 8 + 1
            for bit in range(8):
                zone_no = base_zone + bit
                if zone_no > self.max_zones and self.max_zones:
                    break
                if value & (1 << bit):
                    existing.add(zone_no)
            self.zone_partition_assignment[partition_no] = sorted(existing)
            _LOGGER.debug(
                "Section [%d][%d] = 0x%02x (partition %d zones=%s)",
                primary, index, value, partition_no,
                self.zone_partition_assignment[partition_no],
            )

    @callback
    def _clear_arm_timers(self) -> None:
        for _, cancel in self._pending_arm_events.values():
            cancel()
        self._pending_arm_events.clear()
        for cancel in self._provisional_exit.values():
            cancel()
        self._provisional_exit.clear()

    @callback
    def _emit_arm_events(self, msg: NotificationArmDisarm, phase: str) -> None:
        data = {
            "partition": msg.partition,
            "user_id": msg.user_id,
            "arm_mode": msg.arm_mode,
            "arm_phase": phase,
            "method": msg.method,
        }
        self._fire_event(EVENT_ARM, data)
        self._fire_event(EVENT_USER_ACTIVITY, {**data, "action": "arm"})

    @callback
    def _flush_arm_event(self, number: int, phase: str = "unclassified") -> None:
        pending = self._pending_arm_events.pop(number, None)
        if pending is not None:
            msg, cancel = pending
            cancel()
            self._emit_arm_events(msg, phase)

    @callback
    def _handle_arm_disarm(
        self, msg: NotificationArmDisarm, *, starts_exit: bool = False,
    ) -> None:
        part = self._touch_partition(msg.partition)
        part.quiet_since = None
        part.last_user_id = msg.user_id
        # An arm/disarm transition supersedes the last explicit readiness report.
        part.readiness = "unknown"
        self._flush_arm_event(part.number)
        ended, part.exit_ended_at = part.exit_ended_at, None
        if msg.arm_mode == int(ArmingMode.Disarm):
            self._end_provisional_exit(msg.partition)
            if part.is_armed or part.is_bypassed:
                self._check_partition_bypass(part.number, disarmed=True)
            part.is_armed = False
            part.arm_state_received = True
            _LOGGER.debug("DSC sync disarm event p=%d", msg.partition)
            part.arming_mode = int(ArmingMode.Disarm)
            part.is_exit_delay = False
            part.exit_delay_seconds = 0
            part.is_entry_delay = False
            part.entry_delay_seconds = 0
            # Disarming silences the alarm: drop a latched alarm (a real
            # status bit, if the panel sets one, still wins).
            part.alarm_latched = False
            self._recompute_alarm(part)
            self._fire_event(EVENT_DISARM, {
                "partition": msg.partition,
                "user_id": msg.user_id,
                "method": msg.method,
            })
            self._fire_event(EVENT_USER_ACTIVITY, {
                "partition": msg.partition,
                "user_id": msg.user_id,
                "action": "disarm",
                "method": msg.method,
            })
        else:
            self._clear_map_at = None
            phase = "unclassified"
            if starts_exit:
                phase = "exit_start"
            elif ended is not None and time.monotonic() - ended <= ARM_COMPLETION_WINDOW:
                phase = "exit_complete"
            initial = not part.is_armed and not part.is_exit_delay
            if phase != "exit_complete" and initial:
                self._start_provisional_exit(part)
            part.is_armed = True
            part.arm_state_received = True
            _LOGGER.debug("DSC sync arm event p=%d mode=%d", msg.partition, msg.arm_mode)
            part.arming_mode = msg.arm_mode
            if initial and phase == "unclassified":
                # Separate frames can arrive ~107 ms apart. Only hold bus events.
                @callback
                def expire(_now: Any) -> None:
                    self._flush_arm_event(msg.partition)

                cancel = async_call_later(self.hass, ARM_START_WINDOW, expire)
                self._pending_arm_events[msg.partition] = (msg, cancel)
            else:
                self._emit_arm_events(msg, phase)
        self._send_partition_signal(part.number)

    @callback
    def _update_zones(self, msg: ModuleZoneStatus) -> None:
        size = msg.status_size_in_bytes
        if size <= 0:
            return
        changed_alarms: set[int] = set()
        for i in range(msg.zone_count):
            zone_no = msg.zone_start + i
            offset = i * size
            if offset + size > len(msg.zone_status_bytes):
                break
            self._zone_snapshots.add(zone_no)
            self._zone_alarm_checks.discard(zone_no)
            raw = msg.zone_status_bytes[offset]
            zone = self._touch_zone(zone_no)
            old_open = zone.is_open
            old_alarm = zone.is_alarm
            zone.raw_status = raw
            zone.open_reported = zone.bypass_reported = True
            zone.is_open        = bool(raw & ZoneStatusFlags.Open)
            zone.is_tamper      = bool(raw & ZoneStatusFlags.Tamper)
            zone.is_trouble     = bool(raw & ZoneStatusFlags.Fault)
            zone.is_low_battery = bool(raw & ZoneStatusFlags.LowBattery)
            zone.is_alarm       = bool(raw & ZoneStatusFlags.Alarm)
            zone.is_bypassed    = bool(raw & ZoneStatusFlags.Bypass)
            if old_alarm != zone.is_alarm:
                changed_alarms.add(zone_no)
            self._confirm_bypass_report(zone_no, zone.is_bypassed)
            self._send_zone_signal(zone_no)
            if zone.is_open != old_open:
                self._fire_event(EVENT_ZONE_CHANGE, {
                    "zone": zone_no,
                    "label": zone.label,
                    "is_open": zone.is_open,
                })
        self._refresh_alarm_types(changed_alarms)

    @callback
    def _update_partition_status(self, msg: ModulePartitionStatus) -> None:
        # Decode only ModulePartitionStatus. Notifications use ordinary numbers.
        selector = msg.partition
        if not (1 <= selector <= 128) or selector & (selector - 1):
            _LOGGER.warning("DSC sync ignored ambiguous status selector=%d", selector)
            return
        partition_no = selector.bit_length()
        if self.has_panel_config and self.partition_enabled.get(partition_no) is False:
            return
        if not msg.partition_status:
            if partition_no in self.partitions:
                self.partitions[partition_no].quiet_since = None
            _LOGGER.warning("DSC sync empty status p=%d", partition_no)
            return
        part = self._touch_partition(partition_no)
        s1 = msg.partition_status[0] if msg.partition_status else 0
        s2 = msg.partition_status[1] if len(msg.partition_status) > 1 else 0
        s3 = msg.partition_status[2] if len(msg.partition_status) > 2 else 0
        _LOGGER.debug("DSC sync status p=%d selector=%d s1=%#04x", partition_no, selector, s1)
        # Observed idle HS2064 replies include 02 00 10. Preserve the
        # undocumented 0x10 bit and reject all other nonzero status3 values.
        part.quiet_since = (
            time.monotonic()
            if len(msg.partition_status) == 3 and s1 == 2 and s2 in (0, 0x20) and s3 in (0, 0x10)
            else None
        )
        old_fire_pre_alert = part.is_fire_pre_alert
        old_armed = part.is_armed
        old_bypassed = part.is_bypassed
        part.raw_status1 = s1

        # Status1 - the low 5 bits encode the arm-state value (mixed
        # numeric/flag enum per NeoHub PartitionStatus1); the top three
        # bits are independent timing flags.
        mode_value = s1 & 0x1F
        # Per NeoHub: 0x01 Armed, 0x03 StayArmed, 0x05 ArmedAway,
        # 0x09 NightArmed, 0x11 ArmedWithNoEntryDelay, 0x10 WalkTest
        armed_values = {0x01, 0x03, 0x05, 0x09, 0x11}
        part.arm_state_received = True
        part.is_armed = mode_value in armed_values
        # Mode-value -> ArmingMode mapping (best-effort)
        mode_map = {
            0x01: ArmingMode.AwayArm,
            0x03: ArmingMode.StayArm,
            0x05: ArmingMode.AwayArm,
            0x09: ArmingMode.NightArm,
            0x11: ArmingMode.ArmWithNoEntryDelay,
        }
        if part.is_armed:
            part.arming_mode = int(mode_map.get(mode_value, ArmingMode.AwayArm))
        else:
            part.arming_mode = int(ArmingMode.Disarm)
        part.readiness = self.reported_readiness(msg)
        part.is_ready = part.readiness in ("ready", "ready_to_force_arm")
        part.is_walk_test   = (mode_value == 0x10)
        # Top three bits of status1 are timing flags
        if s1 & 0x20:
            self._end_provisional_exit(part.number)
            part.is_exit_delay = True
        elif part.number not in self._provisional_exit:
            # While an assumed exit delay is pending, a status without the
            # flag may simply predate the panel's exit-delay notification.
            part.is_exit_delay = False
        part.is_entry_delay = bool(s1 & 0x40)
        part.is_quick_exit  = bool(s1 & 0x80)

        # Short replies carry arm state but cannot clear omitted alarm flags.
        if len(msg.partition_status) >= 2:
            part.alarm_status_received = True
            part.raw_status2 = s2
            # Status2 - pure flag byte (NeoHub PartitionStatus2)
            part.alarm_bit             = bool(s2 & 0x01)
            part.is_trouble            = bool(s2 & 0x02)
            part.is_bypassed           = bool(s2 & 0x04)
            part.is_programming_mode   = bool(s2 & 0x08)
            self._apply_alarm_memory(part, bool(s2 & 0x10))
            part.is_door_chime_enabled = bool(s2 & 0x20)
            part.is_audible_bell       = bool(s2 & 0x40)

        # Status3 - fire pre-alert window (verify time before full alarm)
        if len(msg.partition_status) >= 3:
            part.pre_alert_status_received = True
            part.raw_status3 = s3
            part.is_fire_pre_alert = bool(s3 & 0x01)

        if (old_armed and not part.is_armed) or part.is_bypassed != old_bypassed:
            self._check_partition_bypass(
                part.number, disarmed=old_armed and not part.is_armed,
            )

        self._recompute_alarm(part)
        if part.is_fire_pre_alert != old_fire_pre_alert:
            self._fire_event(EVENT_FIRE_PRE_ALERT, {
                "partition": part.number,
                "active": part.is_fire_pre_alert,
            })
        self._send_partition_signal(part.number)
        if not part.snapshot_received:
            part.snapshot_received = True
            # Sensor platforms discover partitions on the shared update signal.
            async_dispatcher_send(
                self.hass, f"{SIGNAL_CONNECTION_UPDATE}_{self.entry_id}",
            )

    @callback
    def _apply_alarm_memory(self, part: PartitionState, value: bool) -> None:
        """Track Alarm in memory; its fresh off -> on is a new alarm.

        Some Neo panels never set the in-alarm bit of ModulePartitionStatus
        (status2 & 0x01): during a real burglary alarm (instant zone, armed
        Night) only Alarm in memory turned on, so HA never showed the alarm
        (upstream #9). A rising edge while connected is latched as an alarm
        until disarm, or until the memory clears (arming clears it). The
        first value after startup is a restore of an earlier alarm, not a
        new one.
        """
        rising = part.memory_known and value and not part.is_alarm_in_memory
        part.is_alarm_in_memory = value
        part.memory_known = True
        if rising and not part.alarm_latched:
            part.alarm_latched = True
            _LOGGER.warning(
                "Partition %d: alarm (Alarm in memory turned on)", part.number,
            )
        elif not value:
            part.alarm_latched = False

    @callback
    def _refresh_alarm_types(self, changed_zones: set[int]) -> None:
        """Apply a whole zone report before notifying active, assigned partitions."""
        if not changed_zones:
            return
        for part in self.partitions.values():
            if not part.is_in_alarm or changed_zones.isdisjoint(
                self.zone_partition_assignment.get(part.number, ())
            ):
                continue
            before = part.is_fire_alarm, part.is_burglary_alarm
            self._update_alarm_type(part)
            if before != (part.is_fire_alarm, part.is_burglary_alarm):
                self._send_partition_signal(part.number)

    @callback
    def _update_alarm_type(self, part: PartitionState) -> None:
        """Zone evidence can change either flag without starting or restoring an alarm."""
        # Only explicit membership is evidence. The display fallback for
        # partition 1 can include zones belonging to other partitions.
        active_definitions = set()
        if part.is_in_alarm:
            for number in self.zone_partition_assignment.get(part.number, ()):
                zone = self.zones.get(number)
                if zone and zone.is_alarm:
                    active_definitions.add(self.zone_definitions.get(number, 0))
        part.is_fire_alarm = not FIRE_DEFINITIONS.isdisjoint(active_definitions)
        part.is_burglary_alarm = not BURGLARY_DEFINITIONS.isdisjoint(active_definitions)

    @callback
    def _recompute_alarm(self, part: PartitionState) -> None:
        """Derive is_in_alarm and fire/burglary; fire EVENT_PARTITION_ALARM on change."""
        old_in_alarm = part.is_in_alarm
        part.is_in_alarm = part.alarm_bit or part.alarm_latched
        self._update_alarm_type(part)
        if part.is_in_alarm != old_in_alarm:
            self._fire_event(EVENT_PARTITION_ALARM, {
                "partition": part.number,
                "active": part.is_in_alarm,
                "kind": (
                    "fire" if part.is_fire_alarm
                    else "burglary" if part.is_burglary_alarm
                    else "unknown" if part.is_in_alarm
                    else "restored"
                ),
            })

    @callback
    def _handle_zone_alarm_status(self, msg: ModuleStatusZoneAlarmStatus) -> None:
        """ModuleStatus_Zone_Alarm_Status (0x0840): body format unverified.

        Log only the size, even when unpacking a bundled notification.
        Upstream #9 reads it as ``[count][zone]...``; that is applied to the zones'
        alarm flags only when the body has exactly that shape. The scope of
        the list is unknown. Confirm omissions with per-zone status.
        """
        raw = bytes(getattr(msg, "raw_body", b"") or b"")
        (_LOGGER.warning if any(raw) else _LOGGER.debug)(
            "Zone alarm status (0x0840, unverified format) bytes=%d", len(raw),
        )
        max_zone = self.max_zones or 255
        if not raw or raw[0] != len(raw) - 1 or not all(1 <= z <= max_zone for z in raw[1:]):
            return
        listed = set(raw[1:])
        self._zone_alarm_checks.difference_update(listed)
        changed_alarms: set[int] = set()
        for zn in listed:
            zone = self._touch_zone(zn)
            if not zone.is_alarm:
                zone.is_alarm = True
                changed_alarms.add(zn)
                self._send_zone_signal(zn)
        self._refresh_alarm_types(changed_alarms)
        omitted = {zn for zn, zone in self.zones.items() if zone.is_alarm and zn not in listed}
        if omitted - self._zone_alarm_checks:
            self._zone_alarm_checks.update(omitted)
            self._schedule_zone_status_refresh("zone omitted from alarm list")

    @callback
    def _update_labels(self, msg: NotificationLabelText) -> None:
        # LabelCollection: Zone = 0xD1, Partition = 0xD3, User = 0xD9
        changed = False
        for i, label in enumerate(msg.labels):
            number = msg.start + i
            if number > msg.end:
                break
            label_str = clean_label(label)
            if msg.collection == 0xD1:    # Zone
                renamed = self.zone_labels.get(number) != label_str
                changed |= renamed
                self.zone_labels[number] = label_str
                if number in self.zones:
                    self.zones[number].label = label_str
                    self._send_zone_signal(number)
                if renamed:
                    refresh_child(self, zone_device(self, self.entry_id, number))
            elif msg.collection == 0xD3:  # Partition
                renamed = self.partition_labels.get(number) != label_str
                changed |= renamed
                self.partition_labels[number] = label_str
                if number in self.partitions:
                    self.partitions[number].label = label_str
                    self._send_partition_signal(number)
                if renamed:
                    refresh_child(self, partition_device(self, self.entry_id, number))
            elif msg.collection == 0xD9:  # User (DSC Panel page, Users tab)
                self.user_labels[number] = label_str
        if changed and self.has_panel_config:
            self._schedule_label_cache_save()
