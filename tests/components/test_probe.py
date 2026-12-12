"""Read-only probe: only reads and status requests can be sent."""

from __future__ import annotations

import pytest

from custom_components.dsc_neo_itv2 import probe
from custom_components.dsc_neo_itv2.dsc_itv2 import messages as m
from custom_components.dsc_neo_itv2.dsc_itv2.commands import Command


def test_every_probe_step_is_allowed_and_encodes():
    steps = probe.probe_steps()
    assert len({s.key for s in steps}) == len(steps)
    for step in steps:
        assert probe.is_allowed(step.request), step.key
        m.encode_message(step.request)   # must be sendable


def test_no_allowed_command_writes_controls_or_deletes():
    names = {int(c): c.name for c in Command}
    for command in probe.ALLOWED_PROBE_COMMANDS | probe.ALLOWED_STATUS_REQUESTS:
        name = names[command]
        assert not any(word in name for word in ("Write", "Control", "Delete", "Upgrade")), name


@pytest.mark.parametrize("request_msg", [
    m.ConfigurationWriteTimeAndDate(command_sequence=0, date_time=__import__(
        "datetime").datetime(2026, 1, 1)),
    m.SectionWrite(command_sequence=0, section_address=(1, 1), section_data=b"\x00"),
    m.CommandRequestMessage(command_sequence=0, request=m.ModuleZoneStatus(
        zone_start=1, zone_count=1, status_size_in_bytes=1, zone_status_bytes=b"")),
])
def test_writes_and_unlisted_requests_are_refused(request_msg):
    assert not probe.is_allowed(request_msg)


def test_reply_rows():
    step = probe.probe_steps()[0]
    assert probe.reply_record(step, None)["result"] == "no answer"
    assert probe.reply_record(step, 1) == {**probe.reply_record(step, 1), "code": 1,
                                          "result": "refused (code 1)"}
    row = probe.reply_record(step, m.ModuleStatusAlarmMemoryInformation(raw_body=b"\x01\x02"))
    assert (row["result"], row["reply"], row["bytes"]) == ("answered", "01 02", 2)
    assert probe.reply_record(step, "session failed: no_answer")["result"] == (
        "session failed: no_answer")


def test_section_reads_are_allowed_except_forbidden_sections():
    assert probe.is_allowed(m.SectionRead(command_sequence=0, section_address=(900, 0)))
    assert not probe.is_allowed(m.SectionRead(command_sequence=0, section_address=(6, 2)))
    assert not probe.is_allowed(m.SectionRead(command_sequence=0, section_address=(0, 999)))


def test_a_rejection_shows_the_reason():
    step = probe.probe_steps()[0]
    row = probe.reply_record(step, ("nack", 1))
    assert (row["result"], row["code"]) == ("rejected (code 1: InvalidCommandLength)", 1)
