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


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (b"320-1234", ["ascii"]),
        (bytes.fromhex("03 20 12 34"), ["bcd-big"]),
        ((3_201_234).to_bytes(4, "little"), ["decimal-little"]),
        (b"", []),
        (b"\x08\x24", []),
    ],
)
def test_zone_nine_check_never_exports_id(payload, expected):
    trace = SectionTrace()
    for matched in (True, False):
        trace.section(SectionReadResponse((804, 0, 9), payload), matched)
    assert trace.events[0]["prefix_320_candidates"] == expected
    assert "prefix_320_candidates" not in trace.events[1]
    assert all("raw" not in event for event in trace.events)


def test_identity_comparison_scope():
    trace = SectionTrace(compare_ids=True)
    for zone in (1, 9, 10, 11, 12, 14, 15):
        trace.section(SectionReadResponse((804, 0, zone), bytes(8)), True)
        assert trace.events[-1]["identity_hex"] == bytes(8).hex(" ")
    for address, size, matched in (
        ((804, 0, 9), 8, False), ((804, 0, 9), 7, True),
        ((804, 0, 13), 8, True), ((6, 1), 8, True),
    ):
        trace.section(SectionReadResponse(address, bytes(size)), matched)
        assert "identity_hex" not in trace.events[-1]
