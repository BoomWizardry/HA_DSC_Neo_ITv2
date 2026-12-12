"""Auto-arm and late-to-open times ([*][6] user functions, master code).

Layouts found with the read-only probe (2026-12-12, round 3; design doc
Section 14): the requests take [partition start][partition count]
(CompactInt each, one byte here) after the command sequence; the panel
answers in the user functions menu only (installer mode: code 16):

* Auto-arm time (0x0739 -> 0x4739) and late-to-open time (0x0733 ->
  0x4733): [start][count] then 14 bytes per partition = 7 days x (hour,
  minute), binary; 99:99 = not set. ⚠️ Day order assumed Sunday first
  (keypad order); unverified while every day reads 99:99.
* Late to open (0x0732 -> 0x4732), no body: one byte; ⚠️ assumed one bit
  per partition (enabled), read 00.

The answers use pseudo addresses (negative first number, never sent as a
section read), like the Users tab.
"""
from __future__ import annotations

from typing import Any

from .catalog_types import PARTITION_BITS, Setting
from .dsc_itv2 import messages as m

DAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")

_AUTO_ARM = -10
_LATE_OPEN_TIME = -11
_LATE_OPEN = -12

SCHEDULE_AREA = "user_schedules"

SCHEDULE_SETTINGS: tuple[Setting, ...] = (
    Setting("late_open_enabled", "Late to open on", SCHEDULE_AREA,
            lambda _p: (_LATE_OPEN, 0), "bits", bits=PARTITION_BITS,
            source="[*][6] Late to Open",
            help="Partitions that report when not disarmed by the late-to-open time."),
    *(
        Setting(f"auto_arm_{n}", f"Auto-arm {day}", SCHEDULE_AREA,
                (lambda p: (_AUTO_ARM, p)), "hhmm", size=2, offset=2 + 2 * (n - 1),
                source="[*][6] Auto-Arm Time", help="99:99 = no auto-arm that day.")
        for n, day in enumerate(DAYS, start=1)
    ),
    *(
        Setting(f"late_open_{n}", f"Late to open {day}", SCHEDULE_AREA,
                (lambda p: (_LATE_OPEN_TIME, p)), "hhmm", size=2, offset=2 + 2 * (n - 1),
                source="[*][6] Late to Open Time", help="99:99 = no check that day.")
        for n, day in enumerate(DAYS, start=1)
    ),
)


def schedule_requests(partitions: list[int]) -> list[tuple[tuple[tuple[int, ...], int], Any, type]]:
    """(pseudo read, request, reply type) for the given partitions."""
    out: list[tuple[tuple[tuple[int, ...], int], Any, type]] = [
        (((_LATE_OPEN, 0), 1),
         m.ConfigurationReadLateToOpen(command_sequence=0, raw_body=b""), m.ResponseLateToOpen),
    ]
    for p in partitions:
        body = bytes([p, 1])
        out.append((((_AUTO_ARM, p), 1),
                    m.ConfigurationReadAutoArmTime(command_sequence=0, raw_body=body),
                    m.ResponseAutoArmTime))
        out.append((((_LATE_OPEN_TIME, p), 1),
                    m.ConfigurationReadLateToOpenTime(command_sequence=0, raw_body=body),
                    m.ResponseLateToOpenTime))
    return out


def schedule_answers(
    planned: list[tuple[tuple[tuple[int, ...], int], Any, type]], replies: list[Any],
) -> tuple[dict[tuple[tuple[int, ...], int], bytes], list[int]]:
    """Raw reply bodies by pseudo read, and the panel's refusal codes."""
    answers: dict[tuple[tuple[int, ...], int], bytes] = {}
    refused: list[int] = []
    for (read, _request, _reply), reply in zip(planned, replies, strict=False):
        if isinstance(reply, int):
            refused.append(reply)
        elif reply is not None and isinstance(getattr(reply, "raw_body", None), bytes):
            answers[read] = reply.raw_body
    return answers, refused
