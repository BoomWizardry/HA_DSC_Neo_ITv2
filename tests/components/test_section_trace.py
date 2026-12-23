"""Section trace boundaries and privacy."""

import json

import pytest

from custom_components.dsc_neo_itv2.dsc_itv2.messages import (
    CommandError,
    CommandResponse,
    DefaultMessage,
    SectionReadResponse,
)
from custom_components.dsc_neo_itv2.section_trace import MAX_EVENTS, SectionTrace


@pytest.mark.parametrize(
    ("address", "data", "matched", "expected"),
    [
        ((804, 10, 1), b"\x08\x24", True, "08 24"),
        ((804, 12, 2), b"\x00", True, "00"),
        ((804, 12, 2), b"", True, None),
        ((804, 12, 2), b"abcd", True, None),
        ((804, 10, 1), b"ab", False, None),
        ((0, 806), b"label", True, None),
        ((804, 0, 10), b"id", True, None),
        ((6, 1), b"code", True, None),
    ],
)
def test_trace_payload_selection(address, data, matched, expected):
    trace = SectionTrace()
    trace.section(SectionReadResponse(address, data), matched)
    row = trace.events[0]
    assert row["length"] == len(data)
    assert row["matched"] is matched
    assert row.get("raw") == expected


def test_trace_other_messages_are_metadata_only():
    trace = SectionTrace()
    trace.other(123, DefaultMessage(data=b"private"), 7)
    trace.other(1, CommandResponse(0, 16), 2)
    trace.other(2, CommandError(10, 3), 3)
    text = json.dumps(trace.export())
    assert "private" not in text and b"private".hex(" ") not in text
    assert trace.events[1]["response_code"] == 16
    assert trace.events[2]["nack_code"] == 3


def test_trace_limit():
    trace = SectionTrace()
    for _ in range(MAX_EVENTS + 1):
        trace.add("request")
    assert len(trace.events) == MAX_EVENTS
    assert trace.dropped == 1
