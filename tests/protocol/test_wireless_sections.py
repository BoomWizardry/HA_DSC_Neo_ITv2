"""Synthetic section bodies, independent of the encoder. No panel I/O."""

from dsc_itv2 import Command, messages
import pytest


def _decode(body: bytes) -> messages.SectionReadResponse:
    result = messages.decode_message(int(Command.Response_Installers_Section_Read), body)
    assert isinstance(result, messages.SectionReadResponse)
    return result


@pytest.mark.parametrize("data", [b"", b"\x00", b"\x02", b"\x0a", b"\x08\x24"])
def test_wireless_section_payload_boundary(data: bytes) -> None:
    """An empty reply, zero, a zone-like byte and option pairs stay distinct."""
    header = bytes.fromhex("20 03 24 00 0a 00 01")
    reply = _decode(header + data)
    assert reply.section_address == (804, 10, 1)
    assert (reply.module, reply.index, reply.count) == (None, 0, 1)
    assert reply.section_data == data


def test_wireless_section_optional_fields() -> None:
    """Module, index and count have separate positions before the payload."""
    reply = _decode(bytes.fromhex("27 05 03 24 00 0c 00 02 04 02 00 01"))
    assert reply.section_address == (804, 12, 2)
    assert (reply.module, reply.index, reply.count) == (5, 4, 2)
    assert reply.section_data == bytes.fromhex("00 01")


def test_wireless_section_truncated_header() -> None:
    """Never use a partial address or optional field as a setting."""
    header = bytes.fromhex("27 05 03 24 00 0c 00 02 04 02")
    for length in range(len(header)):
        with pytest.raises(ValueError):
            _decode(header[:length])


def test_identity_address_preserves_zero_subsection() -> None:
    request = messages.SectionRead(command_sequence=0, section_address=(804, 0, 9), count=1)
    header = bytes.fromhex("20 03 24 00 00 00 09")
    assert messages.encode_section_read(request) == b"\x00" + header
    assert _decode(header + b"abcd").section_address == (804, 0, 9)
