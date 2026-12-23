"""Bounded development trace for a single sidebar area read."""

from __future__ import annotations

import time
from typing import Any

from .dsc_itv2.messages import CommandError, CommandResponse, SectionReadResponse

TRACE_AREAS = frozenset({"zones", "wireless", "wireless_system"})
MAX_EVENTS = 1024
ID_TEST_ZONES = (1, 9, 10, 11, 12, 14, 15)


def _width(address: tuple[int, ...]) -> int:
    """Only allow known setting widths. Exclude labels and enrollment records."""
    if len(address) == 2:
        section, item = address
        if section in (1, 2) and 1 <= item <= 128:
            return section
        if section == 861 and 101 <= item <= 228:
            return 1
        if section == 804 and item in (801, 802, 810):
            return 1
    if len(address) == 3 and address[0] == 804:
        if 1 <= address[1] <= 128:
            return {1: 2, 2: 1, 3: 1, 16: 1}.get(address[2], 0)
        if address[1] == 841 and address[2] in (1, 2, 3):
            return 1
    return 0


def _prefix_checks(data: bytes) -> list[str]:
    """Compare possible zone 9 encodings with DLS prefix 320. Export no ID bytes."""
    hits = []
    if data.startswith(b"320"):
        hits.append("ascii")
    for order in ("big", "little"):
        buf = data if order == "big" else data[::-1]
        if buf.hex().startswith(("320", "0320")):
            hits.append(f"bcd-{order}")
        if len(buf) in (3, 4) and int.from_bytes(buf, "big") // 10000 == 320:
            hits.append(f"decimal-{order}")
        if len(buf) >= 2 and int.from_bytes(buf[:2], "big") == 320:
            hits.append(f"prefix16-{order}")
    return hits


class SectionTrace:
    """Store only selected scalars. Never retain message or session objects."""

    def __init__(self, *, compare_ids: bool = False) -> None:
        self.compare_ids = compare_ids
        self.start = time.monotonic()
        self.events: list[dict[str, Any]] = []
        self.dropped = 0

    def add(self, kind: str, **fields: Any) -> None:
        if len(self.events) >= MAX_EVENTS:
            self.dropped += 1
            return
        self.events.append({
            "ms": round((time.monotonic() - self.start) * 1000),
            "kind": kind, **fields,
        })

    def section(self, reply: SectionReadResponse, matched: bool) -> None:
        address = tuple(reply.section_address or ())
        data = reply.section_data or b""
        fields: dict[str, Any] = {}
        if matched and address == (804, 0, 9):
            fields["prefix_320_candidates"] = _prefix_checks(bytes(data))
        if (
            self.compare_ids and matched and len(data) == 8
            and len(address) == 3 and address[:2] == (804, 0)
            and address[2] in ID_TEST_ZONES
        ):
            fields["identity_hex"] = data.hex(" ")
        if matched and data and len(data) == _width(address):
            fields["raw"] = data.hex(" ")
        self.add(
            "reply", address=address, matched=matched, length=len(data),
            module=reply.module, index=reply.index, count=reply.count, **fields,
        )

    def other(self, command: int, msg: object, size: int | None) -> None:
        fields = {}
        if isinstance(msg, CommandResponse):
            fields["response_code"] = msg.response_code
        elif isinstance(msg, CommandError):
            fields["nack_code"] = msg.nack_code
            fields["nack_command"] = msg.nack_command
        self.add("incoming", command=int(command), body_length=size, **fields)

    def export(self) -> dict[str, Any]:
        return {"events": self.events, "dropped": self.dropped}
