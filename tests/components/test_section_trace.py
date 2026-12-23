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


@pytest.mark.parametrize("zone", [1, 9, 13, 40, 128])
def test_identity_fields_require_comparison(zone):
    payload = bytes.fromhex("40 01 34 f2 00 00 00 01")
    reply = SectionReadResponse((804, 0, zone), payload)
    normal = SectionTrace()
    normal.section(reply, True)
    comparison = SectionTrace(compare_ids=True)
    comparison.section(reply, True)
    row = comparison.events[0]
    assert row["device_prefix"] == "320"
    assert row["enrollment"] == "enrolled"
    assert not {"identity_hex", "suffix_candidate", "raw"}.intersection(row)
    for key in ("identity_hex", "device_prefix", "suffix_candidate", "raw"):
        assert key not in normal.events[0]


def test_identity_comparison_scope():
    trace = SectionTrace(compare_ids=True)
    for zone in (1, 9, 10, 11, 12, 14, 15):
        trace.section(SectionReadResponse((804, 0, zone), bytes(8)), True)
        assert trace.events[-1]["device_prefix"] == "000"
        assert trace.events[-1]["enrollment"] == "none"
    for address, size, matched in (
        ((804, 0, 9), 8, False), ((804, 0, 9), 7, True),
        ((804, 0, 129), 8, True), ((804, 0, 0), 8, True), ((6, 1), 8, True),
    ):
        trace.section(SectionReadResponse(address, bytes(size)), matched)
        assert "device_prefix" not in trace.events[-1]


@pytest.mark.parametrize("section,width", [(4, 1), (5, 1), (11, 2)])
def test_camera_trace_only_matched_expected_width(section, width):
    trace = SectionTrace()
    for matched, size in ((True, width), (False, width), (True, width + 1)):
        trace.section(SectionReadResponse((804, 10, section), bytes(size)), matched)
        assert ("raw" in trace.events[-1]) == (matched and size == width)
