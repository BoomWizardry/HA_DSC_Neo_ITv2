"""Read-only probe for the user menus whose reply layouts are unknown.

The library has only placeholders (opaque bodies) for the event buffer,
auto-arm and late-to-open schedules, trouble detail, alarm memory, door
chime and bus status: the ITv2 layouts are not public. The probe sends
read and status requests only, in three ways (no session, the user
functions menu with the master code, installer programming), and records
each raw reply or refusal so the layouts can be decoded from real data
(design doc Section 14).

Safety: every request's command is checked against
``ALLOWED_PROBE_COMMANDS`` (reads, logging reads and status requests);
nothing that writes, controls or deletes can be sent. A test checks it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .dsc_itv2 import messages as m
from .dsc_itv2.commands import Command
from .dsc_itv2.enums import ITv2NackCode, ProgrammingMode

# Reads and status requests only. CommandRequest (0x0800) is allowed only
# for the ModuleStatus requests listed in ALLOWED_STATUS_REQUESTS.
ALLOWED_PROBE_COMMANDS: frozenset[int] = frozenset({
    Command.Logging_Get_Event_Buffer_information,
    Command.Logging_Event_Buffer_Read_by_Event_Number,
    Command.Logging_Single_Event_Buffer_Read,
    Command.Configuration_Read_Time_and_Date,
    Command.Configuration_Read_Late_To_Open,
    Command.Configuration_Read_Late_To_Open_Time,
    Command.Configuration_Read_Late_To_Open_Time_Single_Day,
    Command.Configuration_Read_Auto_Arm_Time,
    Command.Configuration_Read_Auto_Arm_Time_Read_Single_Day,
    Command.ModuleStatus_Command_Request,
    Command.Configuration_Installers_Section_Read,
})
ALLOWED_STATUS_REQUESTS: frozenset[int] = frozenset({
    Command.ModuleStatus_Global_Status,
    Command.ModuleStatus_Alarm_Memory_Information,
    Command.ModuleStatus_Bus_Status,
    Command.ModuleStatus_Trouble_Detail,
    Command.ModuleStatus_Door_Chime_Status,
    Command.ModuleStatus_System_Trouble_Status_New,
    Command.ModuleStatus_Zone_Alarm_Status,
    Command.ModuleStatus_Miscellaneous_NonZone_Alarm_Status,
    Command.ModuleStatus_Diagnostic_Status,
})

# Where a step runs: no programming session, or a read-only session.
NO_SESSION = "none"
USER_FUNCTIONS = "user_functions"     # [*][6], master code
INSTALLER = "installer"               # [*][8], installer code


@dataclass(frozen=True)
class ProbeStep:
    key: str
    title: str
    where: str
    request: Any
    reply: type


def _status(key: str, title: str, cls: type, body: bytes = b"") -> ProbeStep:
    return ProbeStep(key, title, NO_SESSION,
                     m.CommandRequestMessage(command_sequence=0, request=cls(raw_body=body)),
                     cls)


def _read(key: str, title: str, where: str, cls: type, reply: type,
          body: bytes = b"") -> ProbeStep:
    return ProbeStep(key, title, where, cls(command_sequence=0, raw_body=body), reply)


_P1 = b"\x01"          # partition 1 (CompactInt)
_P1_DAY1 = b"\x01\x01"  # partition 1, day 1


# Round 2 (2026-12-12): round 1 showed the panel rejects these requests
# with Command_Error "invalid command length" (code 1): it knows them, the
# guessed bodies were the wrong size. So each is tried with a range of
# body lengths; a length the panel accepts answers or is refused for
# another reason. 0x01 bytes = partition 1 / item 1 / count 1.
_BODIES: tuple[bytes, ...] = (
    b"\x01", b"\x01\x01", b"\x01\x01\x01", b"\x01\x01\x01\x01", b"\x01" * 5, b"\x01" * 6,
    b"\x00\x01", b"\x00\x01\x01", b"\x00\x01\x00\x01", b"\x00\x00\x00\x01\x01",
)
_STATUS_BODIES: tuple[bytes, ...] = (
    b"\x01\x01", b"\x01\x08", b"\x01\x01\x01", b"\x00\x01", b"\x01\x00\x01",
    b"\x01\x01\x01\x01", b"\x01\x00\x08\x01",
)


def _sweep(key: str, title: str, where: str, cls: type, reply: type,
           bodies: tuple[bytes, ...] = _BODIES) -> list[ProbeStep]:
    return [_read(f"{key}_{b.hex()}", f"{title} [{b.hex(' ')}]", where, cls, reply, b)
            for b in bodies]


def _status_sweep(key: str, title: str, cls: type) -> list[ProbeStep]:
    return [_status(f"{key}_{b.hex()}", f"{title} [{b.hex(' ')}]", cls, b)
            for b in _STATUS_BODIES]


def probe_steps() -> list[ProbeStep]:
    """The probe plan (round 2): body-length sweeps per unknown request."""
    steps: list[ProbeStep] = [
        # Controls: answered in round 1.
        _status("door_chime", "Door chime", m.ModuleStatusDoorChimeStatus),
        _read("late_open_uf", "Late to open", USER_FUNCTIONS,
              m.ConfigurationReadLateToOpen, m.ResponseLateToOpen),
        # Status requests without a session ([*][2], [*][3]).
        *_status_sweep("alarm_memory", "Alarm memory", m.ModuleStatusAlarmMemoryInformation),
        *_status_sweep("trouble_detail", "Trouble detail", m.ModuleStatusTroubleDetail),
        *_status_sweep("zone_alarms", "Zone alarm status", m.ModuleStatusZoneAlarmStatus),
        *_status_sweep("misc_alarms", "Other alarm status", m.ModuleStatusMiscNonZoneAlarmStatus),
        *_status_sweep("diagnostic", "Diagnostic status", m.ModuleStatusDiagnosticStatus),
        # Event buffer ([*][6] + master code shows it at the keypad).
        *_sweep("event_info", "Event buffer information", NO_SESSION,
                m.LoggingGetEventBufferInformation, m.ResponseGetEventBufferInformation),
        *_sweep("event_info_uf", "Event buffer information", USER_FUNCTIONS,
                m.LoggingGetEventBufferInformation, m.ResponseGetEventBufferInformation),
        *_sweep("event_read_uf", "Events by number", USER_FUNCTIONS,
                m.LoggingEventBufferReadByEventNumber, m.ResponseEventBufferReadByEventNumber),
        # Schedules in the user functions menu.
        *_sweep("auto_arm_uf", "Auto-arm times", USER_FUNCTIONS,
                m.ConfigurationReadAutoArmTime, m.ResponseAutoArmTime),
        *_sweep("late_open_time_uf", "Late to open times", USER_FUNCTIONS,
                m.ConfigurationReadLateToOpenTime, m.ResponseLateToOpenTime),
    ]
    return steps


def status_detail_requests(partitions: list[int]) -> list[tuple[Any, type]]:
    """Door chime and alarm memory per partition (shapes from probe round 3)."""
    out: list[tuple[Any, type]] = [(
        m.CommandRequestMessage(command_sequence=0,
                                request=m.ModuleStatusDoorChimeStatus(raw_body=b"")),
        m.ModuleStatusDoorChimeStatus)]
    for p in partitions:
        out.append((m.CommandRequestMessage(
            command_sequence=0,
            request=m.ModuleStatusAlarmMemoryInformation(raw_body=bytes([p, 1]))),
            m.ModuleStatusAlarmMemoryInformation))
    return out


def is_allowed(request: Any) -> bool:
    """Only reads and the listed status requests may be sent."""
    command = int(request.COMMAND)
    if command not in ALLOWED_PROBE_COMMANDS:
        return False
    if command == Command.ModuleStatus_Command_Request:
        return int(request.request.COMMAND) in ALLOWED_STATUS_REQUESTS
    if command == Command.Configuration_Installers_Section_Read:
        from .maintenance_catalog import FORBIDDEN_SECTIONS

        address = tuple(request.section_address)
        return not any(address[: len(f)] == f for f in FORBIDDEN_SECTIONS)
    return True


MODES = {USER_FUNCTIONS: ProgrammingMode.UserFunctionProgramming,
         INSTALLER: ProgrammingMode.InstallersProgramming}


def reply_record(step: ProbeStep, reply: Any) -> dict[str, Any]:
    """One result row: raw reply bytes, a refusal code, or no answer."""
    row: dict[str, Any] = {"key": step.key, "title": step.title, "where": step.where,
                           "request": m.encode_message(step.request)[1].hex(" ")}
    if reply is None:
        row["result"] = "no answer"
    elif isinstance(reply, str):
        row["result"] = reply
    elif isinstance(reply, tuple) and reply[:1] == ("nack",):
        try:
            name = ITv2NackCode(reply[1]).name
        except ValueError:
            name = "unknown"
        row["result"] = f"rejected (code {reply[1]}: {name})"
        row["code"] = reply[1]
    elif isinstance(reply, int):
        row["result"] = f"refused (code {reply})"
        row["code"] = reply
    else:
        body = getattr(reply, "raw_body", None)
        if not isinstance(body, bytes):
            body = m.encode_message(reply)[1]
        row["result"] = "answered"
        row["reply"] = body.hex(" ")
        row["bytes"] = len(body)
    return row
