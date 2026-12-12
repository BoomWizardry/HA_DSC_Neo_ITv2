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
from .dsc_itv2.enums import ProgrammingMode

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


def probe_steps() -> list[ProbeStep]:
    """The fixed probe plan: a few request shapes per unknown menu."""
    steps: list[ProbeStep] = [
        # --- Status requests, no session ([*][2], [*][3], [*][4]) ---
        _status("alarm_memory", "Alarm memory", m.ModuleStatusAlarmMemoryInformation),
        _status("alarm_memory_p1", "Alarm memory, partition 1",
                m.ModuleStatusAlarmMemoryInformation, _P1),
        _status("trouble_detail", "Trouble detail", m.ModuleStatusTroubleDetail),
        _status("door_chime", "Door chime", m.ModuleStatusDoorChimeStatus),
        _status("door_chime_p1", "Door chime, partition 1", m.ModuleStatusDoorChimeStatus, _P1),
        _status("bus_status", "Bus status (modules)", m.ModuleStatusBusStatus),
        _status("diagnostic", "Diagnostic status", m.ModuleStatusDiagnosticStatus),
        _status("zone_alarms", "Zone alarm status", m.ModuleStatusZoneAlarmStatus),
        _status("misc_alarms", "Other alarm status", m.ModuleStatusMiscNonZoneAlarmStatus),
        _read("event_info", "Event buffer information", NO_SESSION,
              m.LoggingGetEventBufferInformation, m.ResponseGetEventBufferInformation),
    ]
    for where in (USER_FUNCTIONS, INSTALLER):
        tag = "uf" if where == USER_FUNCTIONS else "inst"
        steps += [
            _read(f"event_info_{tag}", "Event buffer information", where,
                  m.LoggingGetEventBufferInformation, m.ResponseGetEventBufferInformation),
            _read(f"event_1_{tag}", "Event 1 (start 1, count 1)", where,
                  m.LoggingEventBufferReadByEventNumber,
                  m.ResponseEventBufferReadByEventNumber, b"\x01\x01"),
            _read(f"event_single_{tag}", "Single event 1", where,
                  m.LoggingSingleEventBufferRead, m.ResponseSingleEventBufferRead, b"\x01"),
            _read(f"auto_arm_{tag}", "Auto-arm times", where,
                  m.ConfigurationReadAutoArmTime, m.ResponseAutoArmTime),
            _read(f"auto_arm_p1_{tag}", "Auto-arm times, partition 1", where,
                  m.ConfigurationReadAutoArmTime, m.ResponseAutoArmTime, _P1),
            _read(f"auto_arm_day_{tag}", "Auto-arm time, partition 1 day 1", where,
                  m.ConfigurationReadAutoArmTimeReadSingleDay,
                  m.ResponseAutoArmTimeReadSingleDay, _P1_DAY1),
            _read(f"late_open_{tag}", "Late to open", where,
                  m.ConfigurationReadLateToOpen, m.ResponseLateToOpen),
            _read(f"late_open_p1_{tag}", "Late to open, partition 1", where,
                  m.ConfigurationReadLateToOpen, m.ResponseLateToOpen, _P1),
            _read(f"late_open_time_p1_{tag}", "Late to open times, partition 1", where,
                  m.ConfigurationReadLateToOpenTime, m.ResponseLateToOpenTime, _P1),
            _read(f"late_open_day_{tag}", "Late to open time, partition 1 day 1", where,
                  m.ConfigurationReadLateToOpenTimeSingleDay,
                  m.ResponseLateToOpenTimeSingleDay, _P1_DAY1),
        ]
    # [900] system information answered nothing in the first catalog read
    # (2026-12-12): try other address shapes in installer programming.
    for key, title, address, count, module in (
        ("sysinfo_0_count4", "[900][000], count 4", (900, 0), 4, None),
        ("sysinfo_900", "[900] without subsection", (900,), 1, None),
        ("sysinfo_0_module0", "[900][000] with module 0", (900, 0), 1, 0),
        ("sysinfo_461", "[900][461] HSM2HOST", (900, 461), 1, None),
        ("sysinfo_460", "[900][460] alternate communicator", (900, 460), 1, None),
    ):
        steps.append(ProbeStep(key, title, INSTALLER,
                               m.SectionRead(command_sequence=0, section_address=address,
                                             count=count, module=module),
                               m.SectionReadResponse))
    return steps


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
